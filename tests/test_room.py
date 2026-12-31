import http.client
import json
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path

import pytest

from split_vote import methods, room
from split_vote.model import Answer
from split_vote.nbim import Meeting, Resolution
from split_vote.packet import Packet

MEETING = Meeting("9", "Acme Inc.", "ACME", date(2026, 5, 6), "Annual", "United States")
ROE = Resolution("9", "1a", "Elect Director Jane Roe", False, "For", "For", "", [])
LOBBY = Resolution("9", "7", "Report on Lobbying", True, "Against", "For", "Gaps remain.", [])
GAP = "Acme does not report what it spends in 25 of 48 states."
PACKET = Packet(
    "ACME-2026-05-06-7", "Acme Inc.", "2026-05-06", "Report on Lobbying", "Against", True,
    "We will consider supporting a well-founded shareholder proposal.",
    ["A page about pay.", f"The shareholder says more is needed. {GAP} The board disagrees."],
    ["2024-05-06, Acme Inc.: Report on Lobbying. Board said Against, NBIM voted For."],
)  # fmt: skip


def answer(vote="with", quote=GAP, argument="It leaves out 25 of 48 states."):
    return Answer(vote, 60, quote, argument)


@pytest.fixture
def asked(monkeypatch):
    """Every question put to the AI, answered from a small script instead."""
    seen = []

    def ask(system, user, model, tag):
        seen.append((system, user, model, tag))
        return answer("against" if "precedent" in tag else "with")

    monkeypatch.setattr(methods, "ask", ask)
    return seen


def plain_lines(system, user, model, tag, schema):
    if tag == "check":
        return {"lines": json.loads(user[user.rindex("["):])}
    return {"lines": ["A short line."] * 6} if "lines" in schema["properties"] else {
        "argument": "The documents give no date.", "quote": GAP, "vote": "against", "confidence": 70, "say": "No. There is no date."
    }  # fmt: skip


@pytest.fixture
def meeting(asked, monkeypatch):
    monkeypatch.setattr(room, "ask_json", plain_lines)
    r = room.Room(MEETING, [ROE, LOBBY], lambda res: PACKET)
    r.hold()
    return r


def kinds(r):
    return [e["type"] for e in r.events]


def test_the_room_asks_exactly_what_the_tested_board_asks(asked):
    methods.board(PACKET, "m")
    tested = sorted(asked)
    asked.clear()
    room.debate(PACKET, "m")
    assert sorted(asked) == tested


def test_easy_items_are_ticked_off_and_the_split_one_is_opened(meeting):
    items = [e for e in meeting.events if e["type"] == "item"]
    assert {e["number"] for e in items} == {"1a", "7"}
    opened = next(e for e in meeting.events if e["type"] == "open")
    assert opened["number"] in {"1a", "7"} and opened["board"] in {"For", "Against"}
    turns = [e for e in meeting.events if e["type"] == "turn"]
    assert [(t["round"], t["who"]) for t in turns] == [(n, w) for n in (1, 2) for w in ("rule", "prec", "comp")]
    assert kinds(meeting)[-1] == "yours"


def test_votes_are_spoken_as_for_or_against_the_resolution(asked, monkeypatch):
    monkeypatch.setattr(room, "ask_json", plain_lines)
    r = room.Room(MEETING, [LOBBY], lambda res: PACKET)
    r.hold()
    votes = {e["who"]: e["vote"] for e in r.events if e["type"] == "turn" and e["round"] == 2}
    assert votes == {"rule": "Against", "prec": "For", "comp": "Against"}  # the company's board said Against


def test_shareholder_proposals_are_asked_first_and_words_are_ready_early(asked, monkeypatch):
    order = []
    monkeypatch.setattr(room, "ask_json", plain_lines)
    many = [Resolution("9", f"1{c}", f"Elect Director {c}", False, "For", "For", "", []) for c in "abcdefgh"] + [LOBBY]
    r = room.Room(MEETING, many, lambda res: order.append(res.number) or PACKET)
    r.hold()
    assert order[0] == "7"


def test_an_argument_that_was_settled_beats_one_that_never_happened(monkeypatch):
    # Two live NVIDIA runs opened item 4, where all three agreed from the start, over item 7, where they had argued.
    calm = Resolution("9", "4", "Adopt Simple Majority Vote", True, "Against", "For", "", [])
    packets = {r.number: Packet(r.number, *[*PACKET.__dict__.values()][1:]) for r in (calm, LOBBY)}

    def ask(system, user, model, tag):
        return answer("with" if tag == "board-1-company" and "7" == now(system) else "against")

    now = lambda system: "7" if "SEVEN" in system else "4"  # noqa: E731
    packets["7"].passages = [*PACKET.passages, "SEVEN"]
    monkeypatch.setattr(methods, "ask", ask)
    monkeypatch.setattr(room, "ask_json", plain_lines)
    r = room.Room(MEETING, [calm, LOBBY], lambda res: packets[res.number])
    r.hold()
    assert next(e for e in r.events if e["type"] == "open")["number"] == "7"


def test_when_nobody_objects_there_is_nothing_to_open(monkeypatch):
    monkeypatch.setattr(methods, "ask", lambda *a: answer("with"))
    r = room.Room(MEETING, [ROE], lambda res: PACKET)
    r.hold()
    assert "open" not in kinds(r) and kinds(r)[-1] == "agreed"


def test_a_remark_reaches_all_three_seats_and_first_votes_stay_on_record(meeting, monkeypatch):
    heard = []
    monkeypatch.setattr(room, "ask_json", lambda s, u, m, tag, schema: heard.append(u) or plain_lines(s, u, m, tag, schema))
    before = [e for e in meeting.events if e["type"] == "turn"]
    meeting.say("Is there a date?")
    assert len(heard) == 4 and all("Is there a date?" in u for u in heard[:3])  # and one check of what they will say
    after = [e for e in meeting.events if e["type"] == "turn"]
    assert after[: len(before)] == before and [t["round"] for t in after[len(before) :]] == [3, 3, 3]
    assert next(e for e in meeting.events if e["type"] == "you")["text"] == "Is there a date?"


def test_a_made_up_quote_gets_one_more_try_and_is_then_left_out(meeting, monkeypatch):
    tries = []

    def liar(s, u, m, tag, schema):
        tries.append(tag)
        return plain_lines(s, u, m, tag, schema) | {"quote": "Acme promised a report by next spring."}

    monkeypatch.setattr(room, "ask_json", liar)
    meeting.say("Is there a date?")
    assert len([t for t in tries if t != "check"]) == 6
    assert all(t["source"] is None for t in meeting.events if t["type"] == "turn" and t["round"] == 3)


def test_the_page_shown_is_the_real_text_around_the_quote():
    s = room.source(GAP.lower(), PACKET)
    assert s["quote"] == GAP and s["before"].endswith("more is needed. ") and s["after"].startswith(" The board")
    assert s["name"] == "Acme Inc. proxy statement"
    assert room.source("NBIM voted For.", PACKET)["name"] == "NBIM's past votes"
    rule = "We will consider supporting a well-founded shareholder proposal."
    both = Packet(*[*PACKET.__dict__.values()][:-1], [f"2024-05-06, Acme Inc.: Report. NBIM voted For. Reason: {rule}"])
    assert room.source(rule, both)["name"] == "NBIM's voting guidelines"  # past votes repeat the rule as their reason
    assert room.source("words nobody wrote here", PACKET) is None


def test_quote_marks_inside_an_argument_are_checked_too():
    # Found in the saved NVIDIA debate: the AI put a shareholder's words in NVIDIA's mouth, inside quote marks.
    said = 'Acme admits "our reports leave out 25 states." The rule asks for a "well-founded shareholder proposal".'
    assert room.unproven(said, PACKET) == ["our reports leave out 25 states."]
    cut = 'Its rule on "a well-founded shareholder proposal... from a serious owner of shares" is clear.'
    assert room.unproven('It "does not report what it spends... 48 states."', PACKET) == []  # shortened, but really there
    assert room.unproven(cut, PACKET) == ["from a serious owner of shares"]


def test_a_seat_with_nothing_new_to_say_only_nods(meeting, monkeypatch):
    tell = plain_lines
    lines = {"rulebook": "No date is given anywhere in the documents.", "precedent": "No date is given in the documents.", "company": "They are still working on it."}
    monkeypatch.setattr(room, "ask_json", lambda s, u, m, tag, schema: tell(s, u, m, tag, schema) | {"say": lines.get(tag[4:], "")})
    meeting.say("Is there a date?")
    said = [t["say"] for t in meeting.events if t["type"] == "turn" and t["round"] == 3]
    assert len(said) == 3 and said.count("") == 1


def test_every_line_is_checked_against_the_documents_before_it_is_spoken(asked, monkeypatch):
    # A live run had Rulebook say "NVIDIA itself says it skips these emissions". The shareholder said that, not NVIDIA.
    def ai(s, u, m, tag, schema):
        if tag == "check":
            assert GAP in s and "Acme itself says" in u
            return {"lines": ["The shareholder says 25 states are missing."] * 6}
        return {"lines": ["Acme itself says 25 states are missing."] * 6}

    monkeypatch.setattr(room, "ask_json", ai)
    r = room.Room(MEETING, [LOBBY], lambda res: PACKET)
    r.hold()
    assert {e["say"] for e in r.events if e["type"] == "turn"} == {"The shareholder says 25 states are missing."}


def test_whoever_changes_their_mind_answers_first(meeting, monkeypatch):
    was = {e["who"]: e["vote"] for e in meeting.events if e["type"] == "turn" and e["round"] == 2}
    meeting.say("Is there a date?")  # everyone now sides against the company's board
    after = [e for e in meeting.events if e["type"] == "turn" and e["round"] == 3]
    assert was[after[0]["who"]] != after[0]["vote"]


@pytest.mark.parametrize(
    ("line", "ok"),
    [
        ("It leaves out 25 of 48 states.", True),
        ("It leaves out 26 states.", False),  # a number the argument never gave
        ("word " * 30, False),  # nobody can say that in one breath
        ('Acme says "we are done here now".', False),  # a quote that is not in the documents
        ("", False),
        ("Acme admits 25 states are missing.", False),  # the AI's reading, put in the company's mouth
        ("We voted for this in 48 states.", False),  # the seats are not NBIM
        ("Acme itself says 25 states are missing.", False),
    ],
)
def test_a_spoken_line_may_not_add_anything(line, ok):
    assert room.faithful(line, "It leaves out 25 of 48 states.", PACKET) is ok


def test_voting_shows_what_nbim_did_and_closes_the_meeting(meeting):
    number = next(e["number"] for e in meeting.events if e["type"] == "open")
    meeting.vote("For")
    end = meeting.events[-1]
    assert end["type"] == "end" and end["you"] == "For" and end["fund"] == {"1a": "For", "7": "For"}[number]
    assert meeting.closed
    meeting.vote("Against")
    assert meeting.events[-1] == end


# --- the page and the line you type in --------------------------------------------------------


@pytest.fixture
def server(meeting, tmp_path):
    (tmp_path / "index.html").write_text("the room")
    s = room.serve(meeting, tmp_path, port=0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


def send(server, method, path, body=None, **headers):
    port = server.server_address[1]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, json.dumps(body) if body else None, {"Content-Type": "application/json"} | headers)
    r = c.getresponse()
    return r.status, r.read().decode()


def test_the_page_and_everything_said_so_far_are_served(server, meeting):
    assert send(server, "GET", "/")[1] == "the room"
    status, body = send(server, "GET", "/log")
    assert status == 200 and json.loads(body) == meeting.events
    assert send(server, "GET", "/../pyproject.toml")[0] == 404


def test_other_websites_cannot_speak_in_the_room(server, meeting):
    n = len(meeting.events)
    assert send(server, "POST", "/say", {"text": "hi"}, Origin="https://evil.example")[0] == 403
    assert send(server, "POST", "/say", {"text": "hi"}, Host="evil.example")[0] == 403
    assert send(server, "POST", "/say", {"text": "hi"}, **{"Content-Type": "text/plain"})[0] == 403
    assert len(meeting.events) == n


def test_voting_through_the_page(server, meeting):
    assert send(server, "POST", "/vote", {"vote": "Maybe"})[0] == 400
    assert send(server, "POST", "/vote", {"vote": "For"})[0] == 200
    assert meeting.closed


RELAY = Path(__file__).parent.parent / ".claude" / "say.py"


def relay(tmp_path, text, port=None):
    door = tmp_path / "room.json"
    if port:
        door.write_text(json.dumps({"port": port}))
    done = subprocess.run(
        [sys.executable, RELAY, door], input=json.dumps({"prompt": text}), capture_output=True, text=True, timeout=10
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else None


def test_typing_in_claude_code_speaks_in_an_open_room(server, meeting, tmp_path):
    said = relay(tmp_path, "Is there a date?", server.server_address[1])
    assert said["decision"] == "block"
    server.quiet()
    assert any(e["type"] == "you" and e["text"] == "Is there a date?" for e in meeting.events)


def test_an_old_meeting_does_not_shut_the_door_of_a_new_one(tmp_path, monkeypatch):
    monkeypatch.setattr(room, "DOOR", tmp_path / "room.json")
    room.put_up(8790, 111)
    room.put_up(8791, 222)
    room.take_down(111)
    assert json.loads(room.DOOR.read_text()) == {"port": 8791, "pid": 222}
    room.take_down(222)
    assert not room.DOOR.exists()


def test_typing_is_left_alone_when_no_room_is_open(server, meeting, tmp_path):
    assert relay(tmp_path, "fix the tests") is None  # never opened
    assert relay(tmp_path, "fix the tests", 1) is None  # crashed and left its note behind
    assert relay(tmp_path, "/board LLY", server.server_address[1]) is None  # a command, not a remark
    meeting.vote("For")
    assert relay(tmp_path, "fix the tests", server.server_address[1]) is None  # meeting over
