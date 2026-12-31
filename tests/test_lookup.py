"""The no-AI rival added after the test: how often has NBIM opposed this before?"""

from datetime import date

from split_vote.lookup import CUT, scores
from split_vote.nbim import Meeting, Resolution
from split_vote.score import Case


def meeting(mid, ticker, day):
    return Meeting(mid, ticker, ticker, day, "Annual", "United States")


def vote(mid, number, title, opposed, by_shareholder=False):
    return Resolution(mid, number, title, by_shareholder, "For", "Against" if opposed else "For", "", [])


OLD, NOW = date(2025, 5, 1), date(2026, 5, 1)


def test_a_director_nbim_opposed_before_ranks_above_one_it_backed():
    rows = [
        (meeting("1", "A", OLD), [vote("1", "1a", "Elect Director Jane Roe", True), vote("1", "1b", "Elect Director Al Poe", False)]),
        (meeting("2", "A", NOW), [vote("2", "1a", "Elect Director Jane Roe", False), vote("2", "1b", "Elect Director Al Poe", True)]),
    ]
    got = scores([Case(f"A-{NOW}-1a", "2", False, 1, "director"), Case(f"A-{NOW}-1b", "2", True, 1, "director")], rows)
    assert got[f"A-{NOW}-1a"] > got[f"A-{NOW}-1b"]


def test_similar_proposals_elsewhere_count_when_the_company_has_no_history():
    rows = [
        (meeting("1", "B", OLD), [vote("1", "4", "Report on Lobbying Payments", True, True), vote("1", "5", "Report on Charitable Gifts", False, True)]),
        (meeting("2", "A", NOW), [vote("2", "4", "Report on Lobbying Payments", False, True), vote("2", "5", "Report on Charitable Gifts", True, True)]),
    ]
    got = scores([Case(f"A-{NOW}-4", "2", False, 1, "shareholder"), Case(f"A-{NOW}-5", "2", True, 1, "shareholder")], rows)
    assert got[f"A-{NOW}-4"] > got[f"A-{NOW}-5"]


def test_nothing_from_the_test_window_is_used():
    before = [(meeting("1", "A", OLD), [vote("1", "1a", "Elect Director Jane Roe", False)])]
    target = [(meeting("2", "A", NOW), [vote("2", "1a", "Elect Director Jane Roe", True)])]
    inside = [(meeting("3", "A", date(2026, 4, 10)), [vote("3", "1a", "Elect Director Jane Roe", True)])]
    case = [Case(f"A-{NOW}-1a", "2", True, 1, "director")]
    assert CUT == date(2026, 4, 1)
    assert scores(case, before + target) == scores(case, before + target + inside)
