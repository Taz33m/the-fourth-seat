import json
import subprocess
import time
from types import SimpleNamespace

import pytest

from split_vote import methods, model
from split_vote.methods import board, one, settle, six
from split_vote.model import Answer, CallFailed, UsageLimit, ask
from split_vote.packet import Packet

from .helpers import outcome

PACKET = Packet(
    "ACME-2026-05-06-3", "Acme Inc.", "2026-05-06", "Advisory Vote on Pay", "For", False,
    "Shares should be locked in for five to ten years.", ["Shares vest over three years."], [],
)
GOOD = "Shares vest over three years."
BAD = "Shares vest over nine years."


@pytest.fixture
def fake_ask(monkeypatch):
    """Records every call; answers 'with' and a real quote unless told otherwise."""
    fake = SimpleNamespace(calls=[], votes={}, quotes={}, fail=set())

    def _ask(system, user, model, tag):
        fake.calls.append(SimpleNamespace(system=system, user=user, model=model, tag=tag))
        if any(tag.startswith(f) for f in fake.fail):
            raise CallFailed(tag)
        return Answer(fake.votes.get(tag, "with"), 80, fake.quotes.get(tag, GOOD), f"argument from {tag}")

    monkeypatch.setattr(methods, "ask", _ask)
    return fake


@pytest.mark.parametrize("final,invalid,decision", [
    (["with"] * 3, False, "ai_votes"),
    (["with", "against", "with"], False, "person"),
    (["against"] * 3, False, "person"),
    (["with"] * 3, True, "person"),
])
def test_who_decides(final, invalid, decision):
    assert outcome(final=final, invalid=invalid).decision == decision


def test_board_uses_six_calls_and_first_round_is_blind(fake_ask):
    board(PACKET, "m")
    assert len(fake_ask.calls) == 6
    first = [c for c in fake_ask.calls if c.tag.startswith("board-1")]
    second = [c for c in fake_ask.calls if c.tag.startswith("board-2")]
    assert len(first) == len(second) == 3
    assert all("argument from" not in c.user for c in first)
    assert all(c.user.count("argument from board-1") == 3 for c in second)


def test_second_round_can_change_the_result(fake_ask):
    fake_ask.votes = {"board-1-rulebook": "against"}
    o = board(PACKET, "m")
    assert o.first == ["against", "with", "with"] and o.final == ["with"] * 3


def test_every_method_sees_the_same_packet(fake_ask):
    board(PACKET, "m")
    six(PACKET, "m")
    assert len(fake_ask.calls) == 12
    assert {c.system for c in fake_ask.calls} == {PACKET.text()}


def test_six_asks_the_identical_question_and_one_reuses_the_first(fake_ask):
    fake_ask.votes = {"solo-1": "against"}
    o = six(PACKET, "m")
    assert len({c.user for c in fake_ask.calls}) == 1
    assert o.final == ["against"] + ["with"] * 5 and o.decision == "person"
    single = one(o)
    assert single.final == ["against"] and single.method == "one" and len(fake_ask.calls) == 6


def test_saving_mode_finishes_the_first_call_before_the_rest(monkeypatch):
    running, overlapped = set(), []

    def slow(system, user, model, tag):
        running.add(tag)
        time.sleep(0.02)
        overlapped.append((tag, "solo-1" in running and tag != "solo-1"))
        if tag == "solo-1":
            running.discard(tag)
        return Answer("with", 80, GOOD, "a")

    monkeypatch.setattr(methods, "ask", slow)
    six(PACKET, "m", saving=True)
    assert overlapped[0][0] == "solo-1" and not any(late for _, late in overlapped)


def test_failed_seat_goes_to_a_person(fake_ask):
    fake_ask.fail = {"board-1-precedent"}
    o = board(PACKET, "m")
    assert o.invalid and o.decision == "person"


def test_bad_quote_gets_one_retry_then_goes_to_a_person(fake_ask):
    fake_ask.quotes = {"solo-2": BAD}
    o = six(PACKET, "m")
    assert not o.invalid and [c.tag for c in fake_ask.calls].count("solo-2-requote") == 1
    fake_ask.quotes = {"board-2-company": BAD, "board-2-company-requote": BAD}
    assert board(PACKET, "m").invalid


@pytest.mark.parametrize("tag", ["board-1-rulebook", "board-2-company", "solo-4"])
@pytest.mark.parametrize("how", ["misquote", "failed call"])
def test_one_bad_answer_in_six_calls_counts_the_same_for_board_and_six(fake_ask, tag, how):
    if how == "misquote":
        fake_ask.quotes = {tag: BAD, f"{tag}-requote": BAD}
    else:
        fake_ask.fail = {tag}
    b, s = board(PACKET, "m"), six(PACKET, "m")
    hit, clean = (b, s) if tag.startswith("board") else (s, b)
    assert hit.invalid and hit.decision == "person" and not clean.invalid
    assert (hit.failures, clean.failures) == (int(how == "failed call"), 0)
    assert len(b.trusted) == len(s.trusted) == 6


def test_reading_advice_is_shared_and_seats_only_get_a_role(fake_ask):
    # otherwise the board could win on better instructions instead of on arguing
    board(PACKET, "m")
    six(PACKET, "m")
    for hint in ("we will not support", "first line", "deliberately mix", "own history", "counts, dates and percentages"):
        assert all(hint in c.user for c in fake_ask.calls)
        assert not any(hint in methods._prompt(p) for p in ("rulebook", "precedent", "company", "solo"))


def test_one_is_judged_on_its_own_quote_only(fake_ask):
    fake_ask.quotes = {"solo-2": BAD, "solo-2-requote": BAD}
    assert one(six(PACKET, "m")).invalid is False


def test_settle_only_asks_about_splits(fake_ask, monkeypatch):
    monkeypatch.setattr(methods, "ask_text", lambda system, user, model, tag: "Is three years long enough?")
    assert settle(PACKET, outcome(["with"] * 3), "m") == ""
    assert settle(PACKET, outcome(["with", "against", "with"]), "m") == "Is three years long enough?"


# --- the model call itself ---


def reply(**extra):
    body = {"is_error": False, "structured_output": {"argument": "a", "quote": GOOD, "vote": "with", "confidence": 70},
            "total_cost_usd": 0.01, "modelUsage": {"m": {}}}
    return SimpleNamespace(returncode=0, stdout=json.dumps(body | extra), stderr="")


@pytest.fixture
def fake_cli(monkeypatch, tmp_path):
    fake = SimpleNamespace(count=0, replies=[], commands=[])

    def run(cmd, **kw):
        fake.count += 1
        fake.commands.append((cmd, kw))
        return fake.replies.pop(0) if fake.replies else reply()

    monkeypatch.setattr(model, "CALLS", tmp_path / "calls")
    monkeypatch.setattr(model, "WAIT", 0)
    monkeypatch.setattr(subprocess, "run", run)
    return fake


def test_finished_calls_are_not_repeated(fake_cli):
    a = ask("s", "u", "m", "t")
    assert ask("s", "u", "m", "t") == a and fake_cli.count == 1
    ask("s", "u", "m", "other tag")
    assert fake_cli.count == 2


def test_calls_have_no_tools_and_run_outside_the_repo(fake_cli):
    ask("s", "u", "m", "t")
    cmd, kw = fake_cli.commands[0]
    assert cmd[cmd.index("--tools") + 1] == "" and "--restricted" in cmd
    assert "split-vote" not in str(kw["cwd"])


def test_malformed_answers_are_retried_then_fail(fake_cli):
    broken = SimpleNamespace(returncode=0, stdout="not json", stderr="")
    fake_cli.replies = [broken, reply()]
    assert ask("s", "u", "m", "t").vote == "with"
    fake_cli.replies = [broken] * 3
    with pytest.raises(CallFailed):
        ask("s", "u2", "m", "t")
    assert fake_cli.count == 5
    assert ask("s", "u2", "m", "t").vote == "with"  # a failure is never saved


def test_usage_limit_stops_the_run(fake_cli):
    fake_cli.replies = [reply(is_error=True, result="You've hit your weekly limit", structured_output=None)]
    with pytest.raises(UsageLimit):
        ask("s", "u", "m", "t")
    assert fake_cli.count == 1


def test_wrong_model_is_rejected(fake_cli):
    fake_cli.replies = [reply(modelUsage={"other": {}})] * 3
    with pytest.raises(CallFailed):
        ask("s", "u", "m", "t")


def test_ai_votes_alone_only_if_no_seat_ever_objected():
    assert outcome(["with"] * 3).decision == "ai_votes"
    assert outcome(["with"] * 3, first=["with", "against", "with"]).decision == "person"
    assert outcome(["against"] * 3).decision == "person"


def test_a_half_written_answer_never_reaches_the_disk(fake_cli, monkeypatch, tmp_path):
    def cut_off(self, text):
        raise KeyboardInterrupt

    monkeypatch.setattr("pathlib.Path.replace", cut_off)
    with pytest.raises(KeyboardInterrupt):
        ask("s", "u", "m", "t")
    monkeypatch.undo()
    assert list((tmp_path / "calls").glob("*.json")) == []


def test_calls_load_no_outside_servers(fake_cli):
    ask("s", "u", "m", "t")
    assert "--strict-mcp-config" in fake_cli.commands[0][0]
