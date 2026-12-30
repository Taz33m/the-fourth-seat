"""Predictions locked before NBIM's vote is public, so nobody has to take our word for it."""

import csv
import hashlib
import json
import re
import secrets
import subprocess
import sys
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from .fetch import get
from .methods import Outcome, _prompt, board
from .model import MODEL, CallFailed, UsageLimit, ask_json
from .nbim import BASE, REAL_VOTES, Meeting, Resolution, load, parse_meeting, parse_search
from .packet import NoProxy, build, chunks_of, filing_text, filings, proxy_text
from .run import NotFrozen, check_frozen

ROOT = Path(__file__).parent.parent
LIVE = ROOT / "data" / "live"
DEADLINE = r"11:59|\b(by|before|until|through|prior to|later than|deadline|as of|record date|received)\b"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
TODAY = date.today
OPENING = 80_000  # characters; the notice and ballot summary come first in a proxy statement
PROPOSALS = 40_000  # characters of later passages that hold shareholder proposals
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
                    "rec": {"type": "string", "enum": [*sorted(REAL_VOTES), "None"]},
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


def meeting_day(text: str, filed: date) -> date | None:
    """The date a proxy statement most often ties to the meeting in the weeks after it was filed."""
    found = Counter()
    for hit in re.finditer(rf"({MONTHS})\s+(\d{{1,2}}),?\s+(20\d\d)", text, re.I):
        try:
            when = datetime.strptime(" ".join(hit.groups()), "%B %d %Y").date()
        except ValueError:
            continue
        if timedelta(days=10) <= when - filed <= timedelta(days=80):
            before, after = text[max(0, hit.start() - 120) : hit.start()].lower(), text[hit.end() : hit.end() + 60].split(".")[0]
            if re.search(DEADLINE, before[-60:]) or "11:59" in after:
                continue
            found[when] += 5 if re.search(r"\bheld\b|meeting (date|of|to be|on|will)|date( and|,| &) time|when\b", before) else 1
    return min(found, key=lambda d: (-found[d], -d.toordinal()), default=None)


def next_meeting_day(ticker: str) -> date | None:
    """The date on the newest proxy statement, if that meeting is still ahead."""
    today, days = TODAY(), []
    for f in filings(ticker, today + timedelta(days=1)):
        filed = date.fromisoformat(f["filingDate"])
        if f["form"] != "DEF 14A" or today - filed > timedelta(days=80):
            continue
        # Some companies put their year end or the filing date where the meeting date belongs.
        named = date.fromisoformat(f["reportDate"]) if f["reportDate"] else filed
        day = named if named > filed else meeting_day(filing_text(f), filed)
        if day and day >= today:
            days.append(day)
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


def usual_titles(history: list, before: date, n: int = 60) -> list[str]:
    """What NBIM's record usually calls things, so our titles find the right past votes."""
    seen = Counter(r.title for m, rs in history if m.date < before for r in rs if r.category != "director")
    return sorted(t for t, _ in seen.most_common(n) if not t.startswith(("Ratify ", "Elect ")))


def _ballot_pages(proxy: str) -> str:
    """The opening, plus any later passages where shareholder proposals are printed."""
    pages, room = [proxy[:OPENING]], PROPOSALS
    for chunk in chunks_of(proxy[OPENING:]):
        if re.search(r"\bresolved\b|(share|stock)holder proposal|proposal (no\. ?)?\d+", chunk, re.I) and len(chunk) <= room:
            pages.append(chunk)
            room -= len(chunk)
    return "\n\n".join(pages)


def ballot(case: str, proxy: str, titles: list[str] | None = None) -> list[Resolution]:
    """Read the ballot from the proxy statement. Every nominee named must really be in the document."""
    ask = _prompt("ballot").replace("{titles}", "\n".join(f"- {t}" for t in titles or []))
    got = ask_json(_ballot_pages(proxy), ask, MODEL, f"ballot-{case}", BALLOT)["items"]
    if not got:
        raise BadBallot("no items found")
    text = proxy.lower()
    for item in got:
        if re.fullmatch(r"\W*(share|stock)(holder|owner) proposal\W*\d*\W*", item["title"], re.I):
            raise BadBallot(f"item {item['number']} has no topic")
        name = item["title"].removeprefix("Elect Director ")
        if name != item["title"] and not all(part.lower() in text for part in (name.split()[0], name.split()[-1])):
            raise BadBallot(f"{name} is not in the proxy statement")
    return [Resolution(case, i["number"], i["title"], i["by_shareholder"], i["rec"], "", "", []) for i in got]


def _result(o: Outcome) -> str:
    return "unclear" if o.invalid else "split" if o.split or o.talked_out else o.final[0]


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
    listed = ballot(f"{ticker}-{day}", proxy, usual_titles(history, day))
    items = [r for r in listed if r.rec != "None"]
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
        "left_out": [f"{r.number} {r.title}" for r in listed if r.rec == "None"],
    }
    mark.write_text(lock(path, entry) + "\n")
    return {"ticker": ticker, "status": "locked" if stamp(mark) else "locked, but not stamped yet"}


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def _surname(title: str) -> str:
    return next((w for w in reversed(re.findall(r"[a-z'-]+", _plain(title))) if w not in {"jr", "sr", "ii", "iii", "iv"}), "")


def _key(title: str) -> set[str]:
    return set(re.findall(r"[a-z]+", _plain(title))) - {"to", "the", "of", "on", "as", "and", "a", "for", "elect", "director"}


def _match(item: dict, left: list[Resolution]) -> Resolution | None:
    """The same item on NBIM's page: the closest title, else the same number if everything else about it fits."""
    ours = _key(item["title"])

    def alike(r: Resolution) -> float:
        return len(ours & _key(r.title)) / max(1, len(ours | _key(r.title)))

    near = max(left, key=alike, default=None)
    if near is not None and alike(near) >= 0.5:
        return near
    if item["title"].startswith("Elect "):  # nicknames: "Ritch" on the ballot, "Richard E." at NBIM
        same = [r for r in left if r.category == "director" and _surname(r.title) == _surname(item["title"])]
    else:
        same = [r for r in left if (r.number, r.by_shareholder, r.rec) == (item["number"], item["by_shareholder"], item["rec"])]
    return same[0] if len(same) == 1 else None


def reveal(path: Path, name: str) -> dict:
    """Put NBIM's real votes beside a locked prediction, in a separate file."""
    entry = json.loads(path.read_text())["entry"]
    votes = _nbim_vote(entry["ticker"], name, date.fromisoformat(entry["meeting_date"]))
    if not votes:
        return {"status": "waiting: NBIM has not published this vote"}
    left, items = list(votes), []
    for item in entry["items"]:
        found = _match(item, left)
        if found:
            left.remove(found)
        nbim = ("against" if found.dissent else "with") if found else "not matched"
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
