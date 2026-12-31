"""The public room replays one saved debate. Nothing the seats say there may be made up."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
TALK = json.loads((ROOT / "room/src/talk.json").read_text())
SEAT = {"rule": 0, "prec": 1, "comp": 2}


def test_every_bubble_is_a_word_for_word_piece_of_the_argument():
    for turn in TALK["turns"]:
        at = 0
        for line in turn["say"]:
            words = line.strip("…")
            assert words in turn["full"][at:], (turn["who"], line)
            at = turn["full"].index(words, at) + len(words)


def test_the_last_round_and_the_real_vote_match_the_saved_meeting():
    saved = json.loads((ROOT / "data/demo/LLY.json").read_text())
    board = next(o for o in saved["outcomes"] if o["case_id"] == "LLY-2026-05-04-7")
    for turn in TALK["turns"]:
        if turn["round"] == 2:
            assert turn["full"] == board["answers"][SEAT[turn["who"]]]["argument"]
        votes = board["first"] if turn["round"] == 1 else board["final"]
        assert turn["vote"] == {"with": "Against", "against": "For"}[votes[SEAT[turn["who"]]]]  # Lilly's board said Against
    item = next(r for r in saved["resolutions"] if r["number"] == "7")
    assert TALK["fund"] == item["vote"] and TALK["board"] == item["rec"]
