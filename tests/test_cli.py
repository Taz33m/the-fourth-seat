import json
from datetime import date

import pytest

from split_vote import cli
from split_vote.cli import main, render
from split_vote.nbim import Meeting, Resolution

from .helpers import outcome

MEETING = Meeting("9", "Acme Inc.", "ACME", date(2026, 5, 6), "Annual", "United States")


def item(number, title, vote="For", rec="For", by_shareholder=False):
    return Resolution("9", number, title, by_shareholder, rec, vote, "", [])


ROE = item("1a", "Elect Director Jane Roe")
PAY = item("4", "Advisory Vote on Pay", "Against")
WITH = outcome(["with"] * 3, case_id="ACME-2026-05-06-1a")
SPLIT = outcome(["against", "with", "with"], case_id="ACME-2026-05-06-4", question="Is three years long enough here?")


def test_ballot_shows_split_and_question():
    s = render(MEETING, [ROE, PAY], [WITH, SPLIT])
    roe, pay = (next(line for line in s.splitlines() if t in line) for t in ("Jane Roe", "Vote on Pay"))
    assert "FOR" in roe and "unanimous" in roe
    assert "SPLIT" in pay and "-> you decide" in pay
    assert "To settle: Is three years long enough here?" in s
    assert s.count('"shares vest over three years"') == 3  # only the split item is opened up


def test_items_the_board_cannot_judge_are_named_not_hidden(tmp_path, monkeypatch, capsys):
    # Starbucks 2026, item 4: the company's board gave no recommendation, so there is nothing to agree or disagree with
    neutral = item("4", "Adopt Simple Majority Vote", rec="None")
    monkeypatch.setattr(cli, "DEMO", tmp_path)
    monkeypatch.setattr(cli, "history", lambda: [(MEETING, [ROE, neutral])])
    monkeypatch.setattr(cli, "hold_meeting", lambda meeting, resolutions: [WITH] * len(resolutions))
    line = "Left out: 4 Adopt Simple Majority Vote (the company's board gave no recommendation)."
    assert main(["acme"]) == 0 and line in capsys.readouterr().out
    assert main(["acme", "--saved"]) == 0 and line in capsys.readouterr().out


def test_an_objection_that_was_talked_out_still_reaches_a_person():
    s = render(MEETING, [PAY], [outcome(["with"] * 3, first=["with", "against", "with"], case_id="ACME-2026-05-06-4")])
    line = next(x for x in s.splitlines() if "Vote on Pay" in x)
    assert "FOR" in line and "-> you confirm (Precedent first said AGAINST)" in line
    assert "The AI votes on 0. You decide 1." in s
    assert "against the company's board on 4 (sent to you)" in s


def test_all_against_asks_for_confirmation():
    s = render(MEETING, [PAY], [outcome(["against"] * 3, case_id="ACME-2026-05-06-4")])
    assert "AGAINST" in s and "-> you confirm" in s


def test_unreliable_answers_are_not_shown_as_a_vote():
    s = render(MEETING, [ROE], [outcome(["with"] * 3, invalid=True, case_id="ACME-2026-05-06-1a")])
    assert "UNCLEAR" in s and "unanimous" not in s


def test_votes_on_shareholder_proposals_read_the_right_way_round():
    sp = item("5", "Report on Lobbying", vote="For", rec="Against", by_shareholder=True)
    s = render(MEETING, [sp], [outcome(["with"] * 3, case_id="ACME-2026-05-06-5")])
    assert "AGAINST" in next(line for line in s.splitlines() if "Lobbying" in line)


def test_real_vote_is_revealed_last_and_admits_misses():
    s = render(MEETING, [ROE, PAY], [WITH, SPLIT])
    last = s.rstrip().splitlines()[-1]
    assert last == "How NBIM voted: against the company's board on 4 (sent to you); with it on the other 1."
    missed = render(MEETING, [PAY], [outcome(["with"] * 3, case_id="ACME-2026-05-06-4")]).rstrip().splitlines()[-1]
    assert missed == "How NBIM voted: against the company's board on 4 (missed)."


def test_no_reveal_before_nbim_votes():
    s = render(MEETING, [item("1a", "Elect Director Jane Roe", vote="")], [WITH])
    assert "How NBIM voted" not in s


def test_new_companies_are_kept_apart_from_the_frozen_record(tmp_path, monkeypatch):
    main_file, extra = tmp_path / "votes.jsonl", tmp_path / "extra.jsonl"
    main_file.write_text("")
    monkeypatch.setattr(cli, "VOTES", main_file)
    monkeypatch.setattr(cli, "EXTRA", extra)
    seen = []
    monkeypatch.setattr(cli, "collect", lambda companies, since, path: seen.append(path))
    assert cli.find_meeting("NEW") is None
    assert seen == [extra] and main_file.read_text() == ""


def test_unknown_ticker_is_explained(monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_meeting", lambda ticker: None)
    assert main(["ZZZZ"]) == 1
    assert "No US meeting found for ZZZZ" in capsys.readouterr().out


def test_saved_run_needs_no_network_and_opens_one_item(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "DEMO", tmp_path)
    monkeypatch.setattr(cli, "find_meeting", lambda ticker: pytest.fail("went to the network"))
    cli.save(MEETING, [ROE, PAY], [WITH, SPLIT], [])
    assert main(["acme", "--saved"]) == 0
    assert "-> you decide" in capsys.readouterr().out
    assert main(["ACME", "4", "--saved"]) == 0
    out = capsys.readouterr().out
    assert "Advisory Vote on Pay" in out and "because" in out and "Jane Roe" not in out
    assert main(["ACME", "99", "--saved"]) == 1
    assert "no item 99" in capsys.readouterr().out
    assert json.loads((tmp_path / "ACME.json").read_text())["meeting"]["ticker"] == "ACME"


def test_missing_sec_contact_is_explained(monkeypatch, capsys):
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr("split_vote.fetch.CONTACT_FILE", cli.DEMO / "nowhere")
    monkeypatch.setattr(cli, "find_meeting", lambda ticker: (MEETING, [ROE]))
    monkeypatch.setattr(cli, "history", lambda: [])
    monkeypatch.setattr("split_vote.packet.DATA", cli.DEMO / "nowhere")
    assert main(["ACME"]) == 1
    assert "SEC_CONTACT" in capsys.readouterr().out
