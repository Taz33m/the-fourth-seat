import json

from split_vote import page
from split_vote.model import Answer
from split_vote.score import Case

from .helpers import outcome


def report(headline="too close to call", board=0.52, six=0.50, diff=(0.02, -0.06, 0.10)):
    return {
        "headline": headline,
        "board_minus_six": diff,
        "catch_at_10": {"board": board, "six": six, "one": 0.41, "checklist": 0.30},
        "curve": {k: [i / 30 for i in range(31)] for k in ("board", "six", "one", "checklist")},
        "sent_to_a_person": {"board": 0.083, "six": 0.06, "one": 0.04},
        "caught_with_no_cap": {"board": 0.55, "six": 0.5, "one": 0.4},
        "unreliable": {"board": 3, "six": 2, "one": 0},
        "failed_calls": 0,
        "board_minus_one": (-0.02, -0.08, 0.03),
        "board_minus_checklist": (0.20, 0.06, 0.28),
        "title_only_at_10": 0.68,
        "caught_by_type": {"pay": [22, 40], "shareholder": [72, 75], "director": [19, 34], "other": [1, 1]},
        "counts": {"cases": 500, "dissents": 150, "agreements": 350, "real_dissents": 311, "real_resolutions": 7486},
        "lookup": {"at_10": 0.81, "board_minus_lookup": (0.026, -0.02, 0.09), "curve": [i / 30 for i in range(31)]},
        "memory": {"dissents_called_against": "4 of 150", "agreements_called_against": "2 of 350", "beats_always_agree": False},
    }


EXAMPLE = {
    "company": "Acme <Corp>", "date": "2026-05-06", "number": "4", "title": "Report on <b>Lobbying</b>",
    "rec": "Against", "nbim": "For", "question": "Is the disclosure enough?",
    "seats": [{"name": s, "vote": v, "sure": 60, "quote": "a & b", "argument": "why"}
              for s, v in (("Rulebook", "For"), ("Precedent", "For"), ("Company", "Against"))],
}  # fmt: skip


def test_the_answer_says_a_tie_is_a_tie():
    title, detail = page.answer(report())
    assert "too close to call" in title.lower()
    assert "52%" in detail and "50%" in detail and "6 points behind to 10 ahead" in detail


def test_the_answer_says_when_the_board_loses():
    title, _ = page.answer(report("six", 0.40, 0.55, (-0.15, -0.22, -0.05)))
    assert "simpler" in title.lower() and "too close" not in title.lower()


def test_the_answer_says_when_the_board_wins():
    title, _ = page.answer(report("board", 0.60, 0.45, (0.15, 0.05, 0.22)))
    assert "debate" in title.lower() and "too close" not in title.lower()


def test_the_answer_says_when_asking_once_does_as_well():
    assert "asking once" in page.answer(report())[1].lower()
    clear = report() | {"board_minus_one": (0.2, 0.1, 0.3)}
    assert "cannot tell" not in page.answer(clear)[1]


def test_page_says_where_the_board_misses_and_what_titles_alone_find():
    html = page.render(report(), EXAMPLE, [])
    assert "22 of 40" in html and "19 of 34" in html and "72 of 75" in html
    assert "68%" in html and "reciting" not in html
    assert html.count("a check added after the test") == 1 and html.count("counted after the test") == 1


def test_page_admits_where_the_checklist_is_ahead():
    r = report()
    r["curve"] = r["curve"] | {"checklist": [0, 0.1, 0.2, 0.3, 0.4, 0.4] + [0.4] * 25, "board": [0, 0, 0, 0.1, 0.2, 0.5] + [0.8] * 25}
    assert "4% or less" in page.render(r, EXAMPLE, [])
    r["curve"]["checklist"] = [0.0] * 31
    assert "checklist does better" not in page.render(r, EXAMPLE, [])


def test_extras_count_what_the_board_caught_and_rank_by_title_alone():
    cases = [Case("a", "m1", True, 1.0, "pay"), Case("b", "m2", True, 1.0, "pay"), Case("c", "m3", False, 8.0, "director")]
    boards = {"a": outcome(["with", "against", "with"]), "b": outcome(["with"] * 3), "c": outcome(["with"] * 3)}
    recalled = {"a": Answer("against", 90, "", ""), "b": Answer("with", 90, "", ""), "c": Answer("with", 90, "", "")}
    got = page.extras(cases, {"board": boards}, recalled)
    assert got["caught_by_type"]["pay"] == [1, 2]
    assert 0.5 <= got["title_only_at_10"] < 0.6


def test_page_text_cannot_become_markup():
    html = page.render(report(), EXAMPLE, [])
    assert "<b>Lobbying</b>" not in html and "Report on &lt;b&gt;Lobbying" in html
    assert "{{" not in html


def test_page_says_who_made_it():
    html = page.render(report(), EXAMPLE, [])
    assert "Independent student project. Not affiliated with or endorsed by NBIM." in html


def test_locked_predictions_are_listed_by_meeting_day_with_what_a_person_gets(tmp_path):
    def put(name, day, results):
        entry = {"company": name, "ticker": name, "meeting_date": day, "predicted_at": "2026-12-31T01:00:00+00:00",
                 "items": [{"result": r} for r in results]}  # fmt: skip
        (tmp_path / f"{name}-{day}.json").write_text(json.dumps({"fingerprint": "f" * 64, "salt": "s", "entry": entry}))

    put("B", "2027-01-20", ["with", "split", "against"])
    put("A[3]", "2027-01-13", ["with", "with"])
    (tmp_path / "meetings.json").write_text("[]")
    rows = page.locked(tmp_path)
    assert [(r["company"], r["items"], r["person"]) for r in rows] == [("A", 2, 0), ("B", 3, 2)]
    html = page.render(report(), EXAMPLE, rows)
    assert "Jan 13, 2027" in html and "f" * 12 in html


def test_readme_result_is_filled_from_the_same_numbers():
    text = "# Split Vote\n<!-- result -->\nold 99%\n<!-- /result -->\nrest"
    new = page.fill_readme(text, report())
    assert "99%" not in new and "52%" in new and new.endswith("rest") and new.startswith("# Split Vote")


def test_readme_table_ranks_every_method_and_shows_how_sure_we_are():
    text = page.fill_readme("<!-- result -->\n<!-- /result -->", report())
    rows = [r.split(" | ") for r in text.splitlines() if r.startswith("| ") and "%" in r and "10%" not in r.split(" | ")[0]]
    assert [r[1].strip("* ") for r in rows] == ["81%", "52%", "50%", "41%", "30%"]
    assert rows[0][0] == "| How NBIM voted before, no AI (added after the test)" and rows[0][2] == "2 points behind to 9 ahead |"
    assert text.index("<details>") < text.index("| Who picks") < text.index("</details>") < text.index("A tougher rival")
    assert rows[1][0] == "| **The board**" and rows[2][2] == "6 points behind to 10 ahead |" and rows[4][2] == "6 to 28 points ahead |"


def test_the_answer_admits_how_close_a_plain_lookup_comes():
    said = page.fill_readme("<!-- result -->\n<!-- /result -->", report())
    assert "81%" in said and "added after the test" in said
    assert "not clearly better" in said and "2 points behind to 9 ahead" in said
    assert "81%" not in page.answer(report())[1]  # its own paragraph, on the page and in the README
    won = report() | {"lookup": {"at_10": 0.5, "board_minus_lookup": (0.3, 0.2, 0.4), "curve": [0.0] * 31}}
    assert "clearly better" in page.rival(won) and "not clearly" not in page.rival(won)
    assert "Past votes, no AI" in page.render(report(), EXAMPLE, [])


def _seen(tmp_path, body):
    entry = {"company": "Rock", "ticker": "R", "meeting_date": "2027-02-11", "predicted_at": "2026-12-31T01:00:00+00:00",
             "items": [{"result": "with"}, {"result": "split"}]}  # fmt: skip
    (tmp_path / "R-2027-02-11.json").write_text(json.dumps({"fingerprint": "f" * 64, "salt": "s", "entry": entry}))
    (tmp_path / "R-2027-02-11.revealed").write_text(json.dumps({"status": "revealed"} | body))
    return page.locked(tmp_path)[0]["outcome"]


def test_an_objection_we_never_predicted_still_counts_against_us(tmp_path):
    ours = [{"number": "1", "ours": "with", "nbim": "with"}, {"number": "2", "ours": "split", "nbim": "against"}]
    extra = [{"title": "Elect Director A", "nbim": "against"}, {"title": "Elect Director B", "nbim": "with"}]
    assert _seen(tmp_path, {"items": ours, "not_on_our_ballot": extra}) == "objected to 2, 1 of them flagged (2 votes not covered)"
    assert _seen(tmp_path, {"items": ours[:1], "not_on_our_ballot": extra[1:]}) == "no objections (1 vote not covered)"
    assert _seen(tmp_path, {"items": ours[:1], "not_on_our_ballot": []}) == "no objections"
    lost = [{"number": "1", "ours": "with", "nbim": "not matched"}]
    assert _seen(tmp_path, {"items": ours[:1] + lost, "not_on_our_ballot": []}) == "no objections (1 vote not covered)"


def test_predictions_say_when_nbims_votes_were_last_checked(tmp_path):
    assert page.checked(tmp_path) == ""
    (tmp_path / "checked.json").write_text('{"at": "2027-01-15T12:00:00+00:00"}')
    assert page.checked(tmp_path) == "NBIM’s votes last checked on Jan 15, 2027."
