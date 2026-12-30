"""NBIM's public voting record: meetings, resolutions, votes and reasons."""

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

from bs4 import BeautifulSoup

from .fetch import get

BASE = "https://www.nbim.no/en/responsible-investment/voting/our-voting-records/"
VOTES = Path(__file__).parent.parent / "data" / "votes.jsonl"
REAL_VOTES = {"For", "Against", "Withhold", "Abstain", "One year", "Two years", "Three years"}
_REAL = {v.lower() for v in REAL_VOTES}  # the site is not consistent about capitals
PAY = re.compile(
    r"compensation|remuneration|say on pay|golden parachute|(stock|share|equity|incentive|bonus)\b.*\bplan", re.I
)
DIRECTOR = re.compile(r"^(re-?)?elect\b", re.I)


@dataclass
class Meeting:
    id: str
    company: str
    ticker: str
    date: date
    type: str
    country: str


@dataclass
class Resolution:
    meeting_id: str
    number: str
    title: str
    by_shareholder: bool
    rec: str
    vote: str
    reason: str
    guidelines: list[str]

    @property
    def votable(self) -> bool:
        return self.rec.lower() in _REAL and self.vote.lower() in _REAL

    @property
    def dissent(self) -> bool:
        return self.votable and self.rec.lower() != self.vote.lower()

    @property
    def category(self) -> str:
        if self.by_shareholder:
            return "shareholder"
        if PAY.search(self.title):
            return "pay"
        return "director" if DIRECTOR.match(self.title) else "other"


def _text(node) -> str:
    return " ".join(node.get_text(" ").split())


def _plain(ticker: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", ticker.upper())


def parse_search(html: str, ticker: str) -> list[Meeting]:
    """Search matches partial tickers, so keep only the exact one in the United States."""
    found = []
    for row in BeautifulSoup(html, "html.parser").find_all("tr"):
        link = row.find("a", href=re.compile(r"meeting\?m=\d+"))
        cells = [_text(c) for c in row.find_all("td")]
        if not link or len(cells) != 5:
            continue
        company, tick, day, kind, country = cells
        if _plain(tick) == _plain(ticker) and country == "United States":
            mid = re.search(r"m=(\d+)", link["href"]).group(1)
            found.append(Meeting(mid, company, tick, datetime.strptime(day, "%d/%m/%Y").date(), kind, country))
    return found


def parse_meeting(html: str, meeting_id: str) -> list[Resolution]:
    found, by_shareholder = [], False
    for row in BeautifulSoup(html, "html.parser").find_all("tr"):
        cells = row.find_all("td")
        if len(cells) == 1:
            by_shareholder = _text(cells[0]).lower().startswith("shareholder")
        if len(cells) != 4:
            continue
        reason, guidelines = "", []
        for span in cells[1].select("span.voting-rationale"):
            reason = _text(span).removeprefix("Vote rationale:").strip()
            span.extract()
        for span in cells[1].select("span.voting-position-paper"):
            name = _text(span)
            if name != "Global Voting Guidelines":
                guidelines.append(name)
            span.extract()
        number, title, rec, vote = (_text(c) for c in cells)
        found.append(Resolution(meeting_id, number, title, by_shareholder, rec, vote, reason, guidelines))
    return found


def _record(ticker: str, name: str, since: date) -> dict:
    meetings = []
    for kind, query in (("Ticker", ticker), ("Name", name)):
        meetings = parse_search(get(f"{BASE}?st={kind}&votingquery={quote(query)}"), ticker)
        if meetings:
            break
    rows = []
    for m in meetings:
        if m.date >= since:
            items = parse_meeting(get(f"{BASE}meeting?m={m.id}"), m.id)
            rows.append({"meeting": asdict(m) | {"date": m.date.isoformat()}, "resolutions": [asdict(r) for r in items]})
    return {"ticker": ticker, "company": name, "meetings": rows}


def collect(companies: list[tuple[str, str]], since: date, path: Path = VOTES) -> list[str]:
    """Save every company's votes, one line each. Finished companies are skipped on a rerun."""
    done = {json.loads(line)["ticker"] for line in path.read_text().splitlines()} if path.exists() else set()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock, failed = threading.Lock(), []

    def one(company):
        try:
            record = _record(*company, since)
        except Exception as e:  # one bad page must not lose the rest
            with lock:
                failed.append(f"{company[0]}: {e}")
            return
        with lock, path.open("a") as f:
            f.write(json.dumps(record) + "\n")

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, [c for c in companies if c[0] not in done]))
    return failed


def load(path: Path = VOTES) -> list[tuple[Meeting, list[Resolution]]]:
    out = []
    for line in path.read_text().splitlines():
        for row in json.loads(line)["meetings"]:
            m = Meeting(**row["meeting"] | {"date": date.fromisoformat(row["meeting"]["date"])})
            out.append((m, [Resolution(**r) for r in row["resolutions"]]))
    return out
