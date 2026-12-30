"""Predictions locked before NBIM's vote is public, so nobody has to take our word for it."""

import csv
import hashlib
import json
import re
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from .fetch import get
from .methods import Outcome, _prompt, board
from .model import MODEL, CallFailed, UsageLimit, ask_json
from .nbim import BASE, REAL_VOTES, Meeting, Resolution, load, parse_meeting, parse_search
from .packet import NoProxy, build, filings, proxy_text
from .run import NotFrozen, check_frozen

ROOT = Path(__file__).parent.parent
LIVE = ROOT / "data" / "live"
TODAY = date.today
OPENING = 80_000  # characters; the notice and ballot summary come first in a proxy statement
BALLOT = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "string"},
                    "title": {"type": "string"},
                    "by_shareholder": {"type": "boolean"},
                    "rec": {"type": "string", "enum": sorted(REAL_VOTES)},
                },
                "required": ["number", "title", "by_shareholder", "rec"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class BadBallot(Exception):
    pass


# --- which meetings --------------------------------------------------------------------------


def last_winter(rows: list, companies: list[tuple[str, str, str]], limit: int = 40) -> list[dict]:
    """Companies that met between mid-January and March 2026, large ones first. They will likely do so again."""
    met = {
        m.ticker: m.date
        for m, items in rows
        if date(2026, 1, 10) <= m.date <= date(2026, 3, 31) and "Annual" in m.type and any(r.votable for r in items)
    }
    chosen = [c for c in companies if c[0] in met]
    chosen.sort(key=lambda c: (c[2] != "S&P 500", met[c[0]], c[0]))
    return [{"ticker": t, "company": n, "met_in_2026": met[t].isoformat()} for t, n, _ in chosen[:limit]]


def next_meeting_day(ticker: str) -> date | None:
    """The date on the newest proxy statement, if that meeting is still ahead."""
    today = TODAY()
    days = [
        date.fromisoformat(f["reportDate"])
        for f in filings(ticker, today + timedelta(days=1))
        if f["form"] == "DEF 14A" and f["reportDate"] >= today.isoformat()
    ]
    return min(days, default=None)


def nbim_meetings(ticker: str, name: str) -> list[tuple[Meeting, list[Resolution]]]:
    """What NBIM shows right now for this company's recent and coming meetings."""
    found = []
    for kind, query in (("Ticker", ticker), ("Name", name)):
        found = parse_search(get(f"{BASE}?st={kind}&votingquery={quote(query)}", fresh=True), ticker)
        if found:
            break
    recent = [m for m in found if m.date >= TODAY() - timedelta(days=120)]
    return [(m, parse_meeting(get(f"{BASE}meeting?m={m.id}", fresh=True), m.id)) for m in recent]


def _nbim_vote(ticker: str, name: str, day: date) -> list[Resolution]:
    for m, items in nbim_meetings(ticker, name):
        if abs((m.date - day).days) <= 7 and any(r.votable for r in items):
            return [r for r in items if r.votable]
    return []


# --- locking ---------------------------------------------------------------------------------


def _fingerprint(entry: dict, salt: str) -> str:
    return hashlib.sha256(json.dumps({"entry": entry, "salt": salt}, sort_keys=True).encode()).hexdigest()


def lock(path: Path, entry: dict) -> str:
    """Save the prediction with its fingerprint. The random salt stops anyone guessing the votes from it."""
    salt = secrets.token_hex(16)
    fingerprint = _fingerprint(entry, salt)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fingerprint": fingerprint, "salt": salt, "entry": entry}, indent=1))
    return fingerprint


def verify(path: Path) -> bool:
    body = json.loads(path.read_text())
    return _fingerprint(body["entry"], body["salt"]) == body["fingerprint"]


def stamp(path: Path) -> bool:
    """Anchor the fingerprint in Bitcoin through OpenTimestamps. Only the fingerprint leaves this computer."""
    done = subprocess.run(
        ["uvx", "--python", "3.12", "--from", "opentimestamps-client", "ots", "stamp", str(path)],
        capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    return done.returncode == 0 and path.with_name(path.name + ".ots").exists()


# --- predicting and revealing ----------------------------------------------------------------


def ballot(case: str, proxy: str) -> list[Resolution]:
    """Read the ballot from the proxy statement. Every nominee named must really be in the document."""
    got = ask_json(proxy[:OPENING], _prompt("ballot"), MODEL, f"ballot-{case}", BALLOT)["items"]
    if not got:
        raise BadBallot("no items found")
    text = proxy.lower()
    for item in got:
        name = item["title"].removeprefix("Elect Director ")
        if name != item["title"] and not all(part.lower() in text for part in (name.split()[0], name.split()[-1])):
            raise BadBallot(f"{name} is not in the proxy statement")
    return [Resolution(case, i["number"], i["title"], i["by_shareholder"], i["rec"], "", "", []) for i in got]


def _result(o: Outcome) -> str:
    return "unclear" if o.invalid else "split" if o.split else o.final[0]


def predict(ticker: str, name: str) -> dict:
    day = next_meeting_day(ticker)
    if day is None:
        return {"ticker": ticker, "status": "waiting: no proxy statement yet"}
    if day <= TODAY():
        return {"ticker": ticker, "status": "skipped: the meeting is today or past"}
    path = LIVE / f"{ticker}-{day}.json"
    mark = path.with_suffix(".sha256")
    if path.exists():
        if not mark.with_name(mark.name + ".ots").exists():
            stamp(mark)
        return {"ticker": ticker, "status": "already locked"}
    if _nbim_vote(ticker, name, day):
        return {"ticker": ticker, "status": "skipped: NBIM vote already public"}
    meeting = Meeting(f"live-{ticker}-{day}", name, ticker, day, "Annual", "United States")
    proxy, history = proxy_text(meeting), load()
    items = ballot(f"{ticker}-{day}", proxy)
    with ThreadPoolExecutor(8) as pool:
        outcomes = list(pool.map(lambda r: board(build(meeting, r, history, proxy), MODEL), items))
    if _nbim_vote(ticker, name, day):  # it may have appeared while we were working
        return {"ticker": ticker, "status": "skipped: NBIM vote already public"}
    entry = {
        "ticker": ticker,
        "company": name,
        "meeting_date": day.isoformat(),
        "predicted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": MODEL,
        "items": [
            {"number": r.number, "title": r.title, "by_shareholder": r.by_shareholder, "rec": r.rec, "result": _result(o)}
            | {"first": o.first, "final": o.final, "sure": [a.confidence for a in o.answers]}
            for r, o in zip(items, outcomes)
        ],
    }
    mark.write_text(lock(path, entry) + "\n")
    return {"ticker": ticker, "status": "locked" if stamp(mark) else "locked, but not stamped yet"}


def _key(title: str) -> set[str]:
    return set(re.findall(r"[a-z]+", title.lower())) - {"to", "the", "of", "on", "as", "and", "a", "for", "elect", "director"}


def reveal(path: Path, name: str) -> dict:
    """Put NBIM's real votes beside a locked prediction, in a separate file."""
    entry = json.loads(path.read_text())["entry"]
    votes = _nbim_vote(entry["ticker"], name, date.fromisoformat(entry["meeting_date"]))
    if not votes:
        return {"status": "waiting: NBIM has not published this vote"}
    left, items = list(votes), []
    for item in entry["items"]:
        ours = _key(item["title"])
        near = max(left, key=lambda r: len(ours & _key(r.title)) / len(ours | _key(r.title)), default=None)
        close = near is not None and len(ours & _key(near.title)) / len(ours | _key(near.title)) >= 0.5
        if close:
            left.remove(near)
        nbim = ("against" if near.dissent else "with") if close else "not matched"
        items.append({"number": item["number"], "title": item["title"], "ours": item["result"], "nbim": nbim})
    body = {"status": "revealed", "items": items, "not_on_our_ballot": [r.title for r in left]}
    path.with_suffix(".revealed").write_text(json.dumps(body, indent=1))
    return body


# --- commands --------------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    listing = LIVE / "meetings.json"
    if command == "list":
        with (ROOT / "data" / "companies.csv").open() as f:
            companies = [(r["ticker"], r["company"], r["index"]) for r in csv.DictReader(f)]
        rows = last_winter(load(), companies)
        LIVE.mkdir(parents=True, exist_ok=True)
        listing.write_text(json.dumps(rows, indent=1))
        print(f"{len(rows)} meetings listed")
    elif command == "predict":
        try:
            check_frozen()
        except NotFrozen as e:
            print(f"Not frozen: {e}")
            return 1
        for c in json.loads(listing.read_text()):
            try:
                print(predict(c["ticker"], c["company"]), flush=True)
            except UsageLimit as e:
                print(f"Stopped: {e}")
                return 1
            except (NoProxy, BadBallot, CallFailed) as e:
                print({"ticker": c["ticker"], "status": f"skipped: {e}"}, flush=True)
    elif command == "reveal":
        names = {c["ticker"]: c["company"] for c in json.loads(listing.read_text())}
        for path in sorted(LIVE.glob("*-20??-??-??.json")):
            ticker = json.loads(path.read_text())["entry"]["ticker"]
            print(path.stem, "verified" if verify(path) else "CHANGED", reveal(path, names[ticker])["status"])
    else:
        print("usage: python -m split_vote.live list | predict | reveal")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
