"""The board, and the simpler methods it has to beat."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .model import Answer, CallFailed, ask, ask_text
from .packet import Packet, quote_ok

PROMPTS = Path(__file__).parent.parent / "prompts"
SEATS = ("rulebook", "precedent", "company")
REQUOTE = (
    "\n\nYour last answer quoted text that is not in the documents word for word. Answer again, "
    "and copy the quote exactly from one place in the documents above."
)


@dataclass
class Outcome:
    case_id: str
    method: str
    first: list[str]
    final: list[str]
    trusted: list[bool]  # for every call made: did an answer arrive, with a real quote?
    answers: list[Answer] = field(default_factory=list)
    question: str = ""
    failures: int = 0  # calls that never answered

    @property
    def invalid(self) -> bool:
        """Too shaky to use: a call failed or misquoted twice. The same rule for every method, over all its calls."""
        return not all(self.trusted)

    @property
    def split(self) -> bool:
        return len(set(self.final)) > 1

    @property
    def talked_out(self) -> bool:
        """Someone objected at first and then gave in. Agreement reached that way can hide a real doubt."""
        return set(self.final) == {"with"} and "against" in self.first

    @property
    def decision(self) -> Literal["ai_votes", "person"]:
        """The AI only votes alone when no seat ever objected to the company's board."""
        return "ai_votes" if not self.invalid and set(self.first + self.final) == {"with"} else "person"


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text().strip()


def _seat(packet: Packet, user: str, model: str, tag: str) -> tuple[Answer, bool]:
    """One answer and whether it can be trusted. A made-up quote gets one more chance."""
    try:
        answer = ask(packet.text(), user, model, tag)
        if not quote_ok(answer.quote, packet):
            answer = ask(packet.text(), user + REQUOTE, model, f"{tag}-requote")
        return answer, quote_ok(answer.quote, packet)
    except CallFailed as e:
        return Answer("with", 50, "", f"This seat gave no usable answer ({e})."), False


def _round(packet: Packet, users: dict[str, str], model: str, saving: bool = False) -> list[tuple[Answer, bool]]:
    """Ask everything at once. `saving` finishes one call first, so the rest can reuse its cached packet."""
    items = list(users.items())
    lead = [_seat(packet, items[0][1], model, items[0][0])] if saving else []
    with ThreadPoolExecutor(len(items)) as pool:
        return lead + list(pool.map(lambda item: _seat(packet, item[1], model, item[0]), items[len(lead) :]))


def _failures(got: list[tuple[Answer, bool]]) -> int:
    return sum(a.quote == "" for a, _ in got)


def _views(answers: list[Answer]) -> str:
    return "\n\n".join(
        f"{seat.capitalize()} seat voted {a.vote} ({a.confidence}% sure).\nArgument: {a.argument}\nQuote: \"{a.quote}\""
        for seat, a in zip(SEATS, answers)
    )


def board(packet: Packet, model: str) -> Outcome:
    """Three seats vote blind, read each other, and vote again."""
    asks = {seat: f"{_prompt('rules')}\n\n{_prompt(seat)}" for seat in SEATS}
    first = _round(packet, {f"board-1-{s}": asks[s] for s in SEATS}, model)
    views = _prompt("round2").replace("{views}", _views([a for a, _ in first]))
    final = _round(packet, {f"board-2-{s}": f"{asks[s]}\n\n{views}" for s in SEATS}, model)
    return Outcome(
        packet.case_id, "board", [a.vote for a, _ in first], [a.vote for a, _ in final],
        [ok for _, ok in first + final], [a for a, _ in final], failures=_failures(first + final),
    )  # fmt: skip


def six(packet: Packet, model: str, saving: bool = False) -> Outcome:
    """The same single AI asked six separate times: the board's budget without the board."""
    user = f"{_prompt('rules')}\n\n{_prompt('solo')}"
    got = _round(packet, {f"solo-{i}": user for i in range(1, 7)}, model, saving)
    votes = [a.vote for a, _ in got]
    return Outcome(
        packet.case_id, "six", votes, votes, [ok for _, ok in got], [a for a, _ in got], failures=_failures(got)
    )


def one(asked: Outcome) -> Outcome:
    """The first of the six answers, judged on its own."""
    return Outcome(asked.case_id, "one", asked.final[:1], asked.final[:1], asked.trusted[:1], asked.answers[:1])


def settle(packet: Packet, outcome: Outcome, model: str) -> str:
    """The question that would end a split. Shown to people, never scored."""
    if not outcome.split:
        return ""
    prompt = _prompt("settle").replace("{views}", _views(outcome.answers))
    try:
        return ask_text(packet.text(), prompt, model, "settle")
    except CallFailed:
        return ""
