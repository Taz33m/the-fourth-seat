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
