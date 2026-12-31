"""`board TICKER` runs a company's ballot. `board TICKER 4` opens item 4."""

import argparse
import json
import re
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path

from . import model
from .fetch import FetchError, NoContact
from .methods import SEATS, Outcome, board, settle
from .model import MODEL, Answer, CallFailed, UsageLimit
from .nbim import VOTES, Meeting, Resolution, collect, load
from .packet import NoProxy, build, proxy_text

DEMO = Path(__file__).parent.parent / "data" / "demo"  # the meetings that come with the project
RUNS = DEMO.with_name("runs")  # meetings held on this computer
EXTRA = VOTES.with_name("votes_extra.jsonl")  # companies added later, so the frozen record never changes


def _spoken(vote: str, rec: str) -> str:
    """Turn with/against the board into the vote on the resolution itself."""
    if vote == "with":
        return rec.upper()
    return {"For": "AGAINST", "Against": "FOR"}.get(rec, f"NOT {rec.upper()}")


def _verdict(o: Outcome, rec: str) -> tuple[str, str]:
    if o.invalid:
        return "UNCLEAR", "-> you decide"
    if o.split:
        return "SPLIT", "-> you decide"
    if o.final[0] == "against":
        return _spoken("against", rec), "-> you confirm"
    if o.talked_out:
        who = " and ".join(seat.capitalize() for seat, v in zip(SEATS, o.first) if v == "against")
        return _spoken("with", rec), f"-> you confirm ({who} first said {_spoken('against', rec)})"
    return _spoken("with", rec), "unanimous"


def _reveal(resolutions: list[Resolution], outcomes: list[Outcome]) -> str:
    pairs = [(r, o) for r, o in zip(resolutions, outcomes) if r.votable]
    if not pairs:
        return ""
    opposed = [f"{r.number} ({'missed' if o.decision == 'ai_votes' else 'sent to you'})" for r, o in pairs if r.dissent]
    if not opposed:
        return f"How NBIM voted: with the company's board on all {len(pairs)}."
    rest = len(pairs) - len(opposed)
    return f"How NBIM voted: against the company's board on {', '.join(opposed)}" + (
        f"; with it on the other {rest}." if rest else "."
    )


def _left_out(items: list[Resolution]) -> str:
    """Items with no clear recommendation or no real vote have nothing to agree or disagree with."""
    why = ["the company's board gave no recommendation" if r.rec == "None" else "NBIM did not vote on it" for r in items]
    return "Left out: " + "; ".join(f"{r.number} {r.title} ({w})" for r, w in zip(items, why)) + "."


def render(
    meeting: Meeting, resolutions: list[Resolution], outcomes: list[Outcome], left_out: list[Resolution] | None = None
) -> str:
    lines = [f"{meeting.company}, {meeting.type.lower()} meeting, {meeting.date}", ""]
    for r, o in zip(resolutions, outcomes):
        verdict, note = _verdict(o, r.rec)
        title = r.title if len(r.title) <= 58 else r.title[:57] + "…"
        lines.append(f"{r.number:<5} {title:<58}  {verdict:<9}{note}")
        if o.split and not o.invalid:
            for seat, a in zip(SEATS, o.answers):
                lines.append(f'        {seat.capitalize():<10} {_spoken(a.vote, r.rec):<8} "{a.quote}"')
            if o.question:
                lines.append(f"        To settle: {o.question}")
    alone = sum(o.decision == "ai_votes" for o in outcomes)
    lines += ["", f"The AI votes on {alone}. You decide {len(outcomes) - alone}."]
    lines += [_left_out(left_out)] if left_out else []
    reveal = _reveal(resolutions, outcomes)
    return "\n".join(lines + ([reveal] if reveal else [])) + "\n"


def render_item(meeting: Meeting, r: Resolution, o: Outcome) -> str:
    verdict, note = _verdict(o, r.rec)
    lines = [f"{meeting.company}, {meeting.date}", f"{r.number}  {r.title}", f"Company's board recommends: {r.rec}"]
    lines.append(f"Result: {verdict} {note}")
    for seat, before, a in zip(SEATS, o.first, o.answers):
        moved = "" if before == a.vote else f" (first voted {_spoken(before, r.rec)})"
        lines += ["", f"{seat.capitalize()} seat: {_spoken(a.vote, r.rec)}, {a.confidence}% sure{moved}"]
        lines += [f"  {a.argument}", f'  "{a.quote}"']
    if o.question:
        lines += ["", f"To settle: {o.question}"]
    return "\n".join(lines) + "\n"


def save(
    meeting: Meeting, resolutions: list[Resolution], outcomes: list[Outcome], left_out: list[Resolution], folder: Path | None = None
) -> None:
    folder = folder or RUNS
    folder.mkdir(parents=True, exist_ok=True)
    body = {
        "model": MODEL,
        "meeting": asdict(meeting) | {"date": meeting.date.isoformat()},
        "resolutions": [asdict(r) for r in resolutions],
        "outcomes": [asdict(o) for o in outcomes],
        "left_out": [asdict(r) for r in left_out],
    }
    (folder / f"{meeting.ticker}.json").write_text(json.dumps(body, indent=1))


def read_saved(ticker: str, folders: list[Path]) -> tuple[Meeting, list[Resolution], list[Outcome], list[Resolution]] | None:
    path = next((f / f"{ticker}.json" for f in folders if (f / f"{ticker}.json").exists()), None)
    if path is None:
        return None
    body = json.loads(path.read_text())
    outcomes = [Outcome(**o | {"answers": [Answer(**a) for a in o["answers"]]}) for o in body["outcomes"]]
    meeting = Meeting(**body["meeting"] | {"date": date.fromisoformat(body["meeting"]["date"])})
    left_out = [Resolution(**r) for r in body.get("left_out", [])]
    return meeting, [Resolution(**r) for r in body["resolutions"]], outcomes, left_out


def history() -> list:
    return [row for path in (VOTES, EXTRA) if path.exists() for row in load(path)]


def find_meeting(ticker: str) -> tuple[Meeting, list[Resolution]] | None:
    """The whole ballot of the company's latest annual meeting in NBIM's record, looked up online if it is not collected yet."""

    def latest():
        ours = [(m, rs) for m, rs in history() if m.ticker == ticker and "Annual" in m.type and any(r.votable for r in rs)]
        return max(ours, key=lambda row: row[0].date, default=None)

    found = latest()
    if found is None:
        failed = collect([(ticker, ticker)], since=date(2024, 4, 1), path=EXTRA)
        if failed:
            raise FetchError(f"could not read NBIM's voting record. {failed[0]}")
        found = latest()
    return found


def hold_meeting(meeting: Meeting, resolutions: list[Resolution]) -> list[Outcome]:
    """Ask everything afresh. Answers kept from the test or an earlier run are never reused here."""
    if not shutil.which("claude"):
        raise CallFailed("Claude Code is not installed. Get it at https://claude.com/claude-code")
    proxy, past = proxy_text(meeting), history()

    def one(r: Resolution) -> Outcome:
        packet = build(meeting, r, past, proxy)
        o = board(packet, MODEL)
        o.question = settle(packet, o, MODEL)
        return o

    kept = model.CALLS
    with tempfile.TemporaryDirectory(prefix="board-") as empty:
        model.CALLS = Path(empty)
        try:
            with ThreadPoolExecutor(8) as pool:
                return list(pool.map(one, resolutions))
        finally:
            model.CALLS = kept


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="board", description="Hold a three-seat board meeting on a company's ballot.")
    p.add_argument("ticker")
    p.add_argument("item", nargs="?", help="open one item, such as 4 or 1a")
    p.add_argument("--saved", action="store_true", help="replay a saved meeting instead of holding a new one")
    p.add_argument("--room", action="store_true", help="watch the meeting live in the council room, speak in it and vote")
    args = p.parse_args(argv)
    ticker = args.ticker.upper()

    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,9}", ticker):
        print(f"{args.ticker!r} is not a ticker. Try one like LLY.")
        return 1

    if args.room and not args.saved:
        from .room import open_room

        return open_room(ticker, args.item)

    note = ""
    if args.saved:
        saved = read_saved(ticker, [DEMO, RUNS])
    else:
        saved = read_saved(ticker, [RUNS, DEMO]) if args.item else None
    if args.saved and saved is None:
        have = ", ".join(sorted({p.stem for f in (DEMO, RUNS) for p in f.glob("*.json")}))
        print(f"No saved meeting for {ticker}. Saved ones: {have}.\nTo hold a new one: uv run board {ticker}")
        return 1
    if saved:
        meeting, resolutions, outcomes, left_out = saved
    else:
        try:
            found = find_meeting(ticker)
            if found is None:
                print(f"No US meeting found for {ticker}. Check the ticker, or try a larger US company.")
                return 1
            meeting, ballot = found
            resolutions = [r for r in ballot if r.votable]
            left_out = [r for r in ballot if not r.votable]
            print(f"Asking three seats about {len(resolutions)} items...", file=sys.stderr)
            outcomes = hold_meeting(meeting, resolutions)
        except (NoContact, NoProxy, FetchError, UsageLimit, CallFailed) as e:
            print(f"Stopped: {e}")
            return 1
        silent = [r.number for r, o in zip(resolutions, outcomes) if o.failures]
        if silent and len(silent) == len(outcomes):
            print("Stopped: Claude did not answer. Check that Claude Code is signed in, then try again.")
            return 1
        if silent:
            note = f"Some calls got no answer (items {', '.join(silent)}), so this meeting was not saved. Try again."
        else:
            save(meeting, resolutions, outcomes, left_out)

    if args.item:
        for r, o in zip(resolutions, outcomes):
            if r.number.lower() == args.item.lower():
                print(render_item(meeting, r, o))
                return 0
        print(f"{ticker} has no item {args.item}. Items: {', '.join(r.number for r in resolutions)}")
        return 1
    print(render(meeting, resolutions, outcomes, left_out) + (f"\n{note}\n" if note else ""))
    return 0


def main_exit() -> None:
    sys.exit(main(sys.argv[1:]))
