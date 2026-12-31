import json

from split_vote import page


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
        "counts": {"cases": 500, "dissents": 150, "agreements": 350, "real_dissents": 311, "real_resolutions": 7486},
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
    put("A", "2027-01-13", ["with", "with"])
    (tmp_path / "meetings.json").write_text("[]")
    rows = page.locked(tmp_path)
    assert [(r["company"], r["items"], r["person"]) for r in rows] == [("A", 2, 0), ("B", 3, 2)]
    html = page.render(report(), EXAMPLE, rows)
    assert "Jan 13, 2027" in html and "f" * 12 in html


def test_readme_result_is_filled_from_the_same_numbers():
    text = "# Split Vote\n<!-- result -->\nold 99%\n<!-- /result -->\nrest"
    new = page.fill_readme(text, report())
    assert "99%" not in new and "52%" in new and new.endswith("rest") and new.startswith("# Split Vote")
