import json
from datetime import date

import pytest

from split_vote import live
from split_vote.live import ballot, last_winter, lock, predict, reveal, verify
from split_vote.nbim import Meeting, Resolution

from .helpers import outcome

DAY = date(2027, 1, 20)
PROXY = "Notice of annual meeting. Elect Jane Roe and John Smith. Approve executive pay. " * 20
ITEMS = [
    {"number": "1a", "title": "Elect Director Jane Roe", "by_shareholder": False, "rec": "For"},
    {"number": "2", "title": "Advisory Vote to Ratify Named Executive Officers' Compensation", "by_shareholder": False, "rec": "For"},
]


def write_locked(folder, entry):
    p = folder / "X.json"
    lock(p, entry)
    return p


def test_changed_prediction_fails_verification(tmp_path):
    p = write_locked(tmp_path, {"case": "X-4", "final": ["with", "against", "with"]})
    assert verify(p)
    p.write_text(p.read_text().replace("against", "with", 1))
    assert not verify(p)


def test_fingerprint_cannot_be_guessed_from_the_prediction(tmp_path):
    entry = {"case": "X-4", "final": ["with"] * 3}
    assert lock(tmp_path / "a.json", entry) != lock(tmp_path / "b.json", entry)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """One company with a proxy statement and no NBIM vote yet."""
    state = {"nbim": [], "proxy_day": DAY, "stamped": []}
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "TODAY", lambda: date(2027, 1, 5))
    monkeypatch.setattr(live, "nbim_meetings", lambda ticker, name: state["nbim"])
    monkeypatch.setattr(live, "next_meeting_day", lambda ticker: state["proxy_day"])
    monkeypatch.setattr(live, "proxy_text", lambda m: PROXY)
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": ITEMS})
    monkeypatch.setattr(live, "load", lambda: [])
    monkeypatch.setattr(live, "board", lambda packet, model: outcome(["with", "against", "with"], case_id=packet.case_id))
    monkeypatch.setattr(live, "stamp", lambda path: state["stamped"].append(path.read_text().strip()) or True)
    return state


def test_prediction_is_locked_and_stamped_once(world, tmp_path):
    assert predict("X", "Example")["status"] == "locked"
    p = tmp_path / "X-2027-01-20.json"
    body = json.loads(p.read_text())
    assert verify(p) and [i["result"] for i in body["entry"]["items"]] == ["split", "split"]
    assert world["stamped"] == [body["fingerprint"]]
    before = p.read_text()
    assert predict("X", "Example")["status"] == "already locked"
    assert p.read_text() == before


def test_a_missed_stamp_is_retried_later(world, monkeypatch):
    good = live.stamp
    monkeypatch.setattr(live, "stamp", lambda path: False)
    assert predict("X", "Example")["status"] == "locked, but not stamped yet"
    monkeypatch.setattr(live, "stamp", good)
    assert predict("X", "Example")["status"] == "already locked"
    assert len(world["stamped"]) == 1


def test_skips_when_nbim_already_voted(world, tmp_path):
    world["nbim"] = [(Meeting("9", "Example", "X", DAY, "Annual", "United States"), [Resolution("9", "1a", "Elect Director Jane Roe", False, "For", "For", "", [])])]
    assert predict("X", "Example")["status"] == "skipped: NBIM vote already public"
    assert not (tmp_path / "X-2027-01-20.json").exists()


def test_waits_for_the_proxy_statement(world):
    world["proxy_day"] = None
    assert predict("X", "Example")["status"] == "waiting: no proxy statement yet"


def test_never_predicts_a_meeting_that_has_happened(world):
    world["proxy_day"] = date(2027, 1, 5)
    assert predict("X", "Example")["status"] == "skipped: the meeting is today or past"


def test_ballot_rejects_people_who_are_not_in_the_document(monkeypatch):
    ghost = ITEMS + [{"number": "1b", "title": "Elect Director Mary Ghost", "by_shareholder": False, "rec": "For"}]
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": ghost})
    with pytest.raises(live.BadBallot, match="Mary Ghost"):
        ballot("X-2027-01-20", PROXY)
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": []})
    with pytest.raises(live.BadBallot):
        ballot("X-2027-01-20", PROXY)


def test_reveal_matches_titles_not_numbers_and_leaves_the_lock_alone(world, tmp_path):
    predict("X", "Example")
    p = tmp_path / "X-2027-01-20.json"
    before = p.read_text()
    assert reveal(p, "Example") == {"status": "waiting: NBIM has not published this vote"}
    world["nbim"] = [(Meeting("9", "Example", "X", DAY, "Annual", "United States"), [
        Resolution("9", "1.1", "Elect Director Jane Roe", False, "For", "For", "", []),
        Resolution("9", "2", "Advisory Vote to Ratify Named Executive Officers' Compensation", False, "For", "Against", "Too short.", []),
        Resolution("9", "3", "Ratify Auditors", False, "For", "For", "", []),
    ])]
    got = reveal(p, "Example")
    assert [(i["number"], i["nbim"]) for i in got["items"]] == [("1a", "with"), ("2", "against")]
    assert got["not_on_our_ballot"] == ["Ratify Auditors"]
    assert p.read_text() == before and verify(p)


def test_list_uses_last_winters_calendar_biggest_companies_first():
    def m(t, day, kind="Annual"):
        return (Meeting(t, t, t, day, kind, "United States"), [Resolution("m", "1", "Elect Director A", False, "For", "For", "", [])])

    rows = [m("MID", date(2026, 1, 20)), m("BIG", date(2026, 2, 10)), m("SPRING", date(2026, 5, 1)), m("SPECIAL", date(2026, 2, 1), "Special")]
    companies = [("BIG", "Big", "S&P 500"), ("MID", "Mid", "S&P MidCap 400"), ("SPRING", "S", "S&P 500"), ("SPECIAL", "S", "S&P 500")]
    assert [c["ticker"] for c in last_winter(rows, companies, limit=40)] == ["BIG", "MID"]
    assert [c["ticker"] for c in last_winter(rows, companies, limit=1)] == ["BIG"]


def test_a_talked_out_objection_is_logged_as_a_split():
    assert live._result(outcome(["with"] * 3, first=["against", "with", "with"])) == "split"
    assert live._result(outcome(["with"] * 3)) == "with"


# --- when is the meeting? ---


def dated(text, filed="2026-12-09", report="2026-08-30"):
    return [{"form": "DEF 14A", "filingDate": filed, "reportDate": report, "text": text}]


NOTICE = (
    "Filed December 9, 2026. Record date November 20, 2026. The annual meeting will be held on Thursday, January 14, 2027. "
    "Vote by January 13, 2027. Come to the meeting on January 14, 2027. Proposals for 2028 are due by August 11, 2027."
)


def test_meeting_day_is_read_from_the_document_when_the_filing_gives_the_year_end(monkeypatch):
    # Costco files 2026-08-30, its year end, as the report date
    monkeypatch.setattr(live, "TODAY", lambda: date(2026, 12, 30))
    monkeypatch.setattr(live, "filing_text", lambda row: row["text"])
    monkeypatch.setattr(live, "filings", lambda ticker, day: dated(NOTICE))
    assert live.next_meeting_day("COST") == date(2027, 1, 14)
    monkeypatch.setattr(live, "filings", lambda ticker, day: dated("", report="2027-01-26"))
    assert live.next_meeting_day("HRL") == date(2027, 1, 26)  # a real meeting date is trusted as it is
    monkeypatch.setattr(live, "filings", lambda ticker, day: dated("No date here."))
    assert live.next_meeting_day("COST") is None
    monkeypatch.setattr(live, "filings", lambda ticker, day: dated(NOTICE.replace("2027", "2026"), "2025-12-10", "2025-08-31"))
    assert live.next_meeting_day("COST") is None  # last year's document


# --- reading the ballot ---


def test_ballot_reads_proposals_printed_late_in_the_document(monkeypatch):
    seen = {}
    monkeypatch.setattr(live, "ask_json", lambda system, user, *a, **k: seen.update(system=system, user=user) or {"items": ITEMS})
    late = "Proposal 7: cumulative voting. RESOLVED: shareholders ask for cumulative voting."
    ballot("X-2027-01-20", PROXY + "\n\n".join(f"Filler {i}. " + "word " * 180 for i in range(200)) + "\n\n" + late)
    assert late in seen["system"] and len(seen["system"]) < 130_000


def test_ballot_is_offered_the_titles_nbim_uses(monkeypatch):
    seen = {}
    monkeypatch.setattr(live, "ask_json", lambda system, user, *a, **k: seen.update(user=user) or {"items": ITEMS})
    ballot("X-2027-01-20", PROXY, ["Require Independent Board Chair"])
    assert "- Require Independent Board Chair" in seen["user"]


def test_ballot_without_topics_is_refused(monkeypatch):
    bare = ITEMS + [{"number": "4", "title": "Shareholder Proposal", "by_shareholder": True, "rec": "Against"}]
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": bare})
    with pytest.raises(live.BadBallot, match="topic"):
        ballot("X-2027-01-20", PROXY)


def test_items_without_a_recommendation_are_left_out_of_the_prediction(world, tmp_path, monkeypatch):
    neutral = ITEMS + [{"number": "4", "title": "Adopt Simple Majority Vote", "by_shareholder": True, "rec": "None"}]
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": neutral})
    predict("X", "Example")
    entry = json.loads((tmp_path / "X-2027-01-20.json").read_text())["entry"]
    assert [i["number"] for i in entry["items"]] == ["1a", "2"]
    assert entry["left_out"] == ["4 Adopt Simple Majority Vote"]


def test_reveal_matches_reworded_proposals_by_number_only_if_the_rest_fits(world, tmp_path, monkeypatch):
    china = {"number": "6", "title": "Report on Risk of China Exposure", "by_shareholder": True, "rec": "Against"}
    monkeypatch.setattr(live, "ask_json", lambda *a, **k: {"items": ITEMS + [china]})
    predict("X", "Example")
    p = tmp_path / "X-2027-01-20.json"

    def nbim(rec):
        proposal = Resolution("9", "6", "Assess Operations Abroad", True, rec, "For", "", [])
        world["nbim"] = [(Meeting("9", "Example", "X", DAY, "Annual", "United States"), [proposal])]
        return reveal(p, "Example")["items"][-1]["nbim"]

    assert nbim("Against") == "against"
    assert nbim("For") == "not matched"


def test_meeting_day_is_not_the_voting_deadline():
    # Disney 2026: the deadline, the day before, is printed more often than the meeting itself
    text = "The annual meeting will be held on March 18, 2026. " + "Vote by 11:59 p.m. Eastern Time on March 17, 2026. " * 4
    assert live.meeting_day(text, date(2026, 1, 22)) == date(2026, 3, 18)


def test_directors_match_by_surname_through_nicknames_and_accents():
    def nbim(*names):
        return [Resolution("9", str(i), f"Elect Director {n}", False, "For", "For", "", []) for i, n in enumerate(names)]

    def found(name, left):
        got = live._match({"number": "x", "title": f"Elect Director {name}", "by_shareholder": False, "rec": "For"}, left)
        return got and got.title.removeprefix("Elect Director ")

    slate = nbim("Richard E. Allison, Jr.", "Andre Andonian", "Michael Smith", "Anna Smith")
    assert found("Ritch Allison", slate) == "Richard E. Allison, Jr."
    assert found("Andr\u00e9 Andonian", slate) == "Andre Andonian"
    assert found("Bob Smith", slate) is None  # two Smiths: do not guess
