from datetime import date
from pathlib import Path

import pytest

from split_vote import nbim
from split_vote.nbim import Resolution, parse_meeting, parse_search

FIX = Path(__file__).parent / "fixtures"


def read(name):
    return (FIX / name).read_text()


def res(title="Elect Director A", rec="For", vote="For", by_shareholder=False):
    return Resolution("1", "1", title, by_shareholder, rec, vote, "", [])


def test_exact_us_ticker_only():
    ms = parse_search(read("search_cost.html"), "COST")
    assert ms and all(m.ticker == "COST" and m.country == "United States" for m in ms)
    latest = max(ms, key=lambda m: m.date)
    assert (latest.id, latest.company, latest.date) == ("2027685", "Costco Wholesale Corporation", date(2026, 1, 15))


def test_meeting_votes_and_reason():
    rs = {r.number: r for r in parse_meeting(read("meeting_ry.html"), "1600651")}
    t = rs["1.9"]
    assert t.title == "Elect Director Maryann Turcke"
    assert (t.rec, t.vote, t.dissent) == ("For", "Withhold", True)
    assert t.reason.startswith("Board members should devote sufficient time")
    assert t.reason.endswith("attending all meetings.")
    assert t.guidelines == ["Time commitment of board members"]
    assert rs["1.1"].dissent is False and rs["3"].category == "pay"
    assert rs["4"].by_shareholder and rs["4"].category == "shareholder"
    assert not rs["3"].by_shareholder
    assert len(rs) == 23


@pytest.mark.parametrize("rec,vote", [("None", "None"), ("None", "Against"), ("Against", "Do not vote"), ("For", "Refer")])
def test_items_without_a_real_vote_on_both_sides_are_not_dissents(rec, vote):
    r = res(rec=rec, vote=vote)
    assert r.votable is False and r.dissent is False


def test_nbims_own_spelling_is_understood():
    # as printed on nbim.no: "One year", "Do not vote"
    assert res("Advisory Vote on Say on Pay Frequency", "One year", "One year").votable
    assert res("Advisory Vote on Say on Pay Frequency", "Three years", "One year").dissent
    assert not res(rec="For", vote="Do not vote").votable


@pytest.mark.parametrize("title,category", [
    ("Elect Director Jane Roe", "director"),
    ("Advisory Vote to Ratify Named Executive Officers' Compensation", "pay"),
    ("Advisory Vote on Say on Pay Frequency", "pay"),
    ("Approve Omnibus Stock Plan", "pay"),
    ("Ratify Ernst & Young LLP as Auditors", "other"),
    ("Amend Certificate of Incorporation to Limit the Liability of Directors", "other"),
])
def test_category(title, category):
    assert res(title).category == category


def test_collect_falls_back_to_name_and_resumes(tmp_path, monkeypatch):
    asked = []

    def fake_get(url, headers=None):
        asked.append(url)
        if "st=Name" in url:
            return read("search_cost.html")
        if "st=Ticker" in url:
            return "<html></html>"
        return read("meeting_ry.html")

    monkeypatch.setattr(nbim, "get", fake_get)
    out = tmp_path / "votes.jsonl"
    nbim.collect([("COST", "Costco")], since=date(2026, 1, 1), path=out)
    meetings = nbim.load(out)
    assert [m.id for m, _ in meetings] == ["2027685"]
    assert len(meetings[0][1]) == 23
    n = len(asked)
    nbim.collect([("COST", "Costco")], since=date(2026, 1, 1), path=out)
    assert len(asked) == n and len(nbim.load(out)) == 1
