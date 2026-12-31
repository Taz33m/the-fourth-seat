"""The results page. Every number comes from the results files, so the page cannot disagree with them."""

import json
import re
import sys
from datetime import date
from html import escape
from pathlib import Path

from .cli import _spoken
from .methods import SEATS
from .nbim import load
from .packet import case_id
from .run import RESULTS, ROOT, _read_outcomes

PAGE = ROOT / "page"
LIVE = ROOT / "data" / "live"
SERIES = [
    ("board", "The board"),
    ("six", "One AI, asked six times"),
    ("one", "One AI, asked once"),
    ("checklist", "Checklist, no AI"),
]


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _day(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _range(low: float, high: float) -> str:
    low, high = round(100 * low), round(100 * high)
    if low >= 0:
        return f"{low} to {high} points ahead"
    if high <= 0:
        return f"{-high} to {-low} points behind"
    return f"{-low} points behind to {high} ahead"


def answer(report: dict) -> tuple[str, str]:
    """The result in one line, and the numbers behind it."""
    title = {
        "board": "The debate finds more of the votes that need a person.",
        "six": "The simpler method wins: ask one AI six times.",
        "too close to call": "Debating or just asking again: too close to call.",
    }[report["headline"]]
    catch, (_, low, high) = report["catch_at_10"], report["board_minus_six"]
    detail = (
        f"When a person reads 10% of the votes, the board puts {pct(catch['board'])} of NBIM’s objections in front of them. "
        f"The same AI asked six times manages {pct(catch['six'])}, asked once {pct(catch['one'])}, "
        f"and a checklist with no AI {pct(catch['checklist'])}. "
        f"Against six asks, the board is likely somewhere from {_range(low, high)}."
    )
    return title, detail


# --- the pieces ------------------------------------------------------------------------------


def _box(ticked: bool) -> str:
    cross = '<path d="M4 5 L17 17 M17 4 L4 18"/>' if ticked else ""
    return f'<svg class="box" viewBox="0 0 21 21" aria-hidden="true"><rect x="1" y="1" width="19" height="19"/>{cross}</svg>'


def _card(x: dict) -> str:
    rows = []
    for s in x["seats"]:
        ticks = "".join(f'<span class="tick">{_box(s["vote"].lower() == side)}</span>' for side in ("for", "against"))
        rows.append(
            f'<details class="seat"><summary><span class="who">{escape(s["name"])}</span>{ticks}'
            f'<span class="sr">voted {escape(s["vote"].lower())}</span></summary>'
            f'<p>{escape(s["argument"])}</p><blockquote>{escape(s["quote"])}</blockquote></details>'
        )
    settle = f'<p class="settle"><b>To settle it:</b> {escape(x["question"])}</p>' if x["question"] else ""
    return (
        f'<p class="co">{escape(x["company"])}, {escape(x["date"])}</p>'
        f'<h2 id="card">{escape(x["number"])}. {escape(x["title"])}</h2>'
        f'<p class="rec">The company’s board recommends voting {escape(x["rec"].lower())}.</p>'
        '<div class="heads" aria-hidden="true"><span>Seat</span><span>For</span><span>Against</span></div>'
        + "".join(rows)
        + f'<p class="verdict">The seats disagree, so a person decides.</p>{settle}'
        f'<p class="nbim">NBIM voted <b>{escape(x["nbim"].lower())}</b>.</p>'
    )


def _table(report: dict) -> str:
    head = "".join(f"<th scope=col>{escape(label)}</th>" for _, label in SERIES)
    rows = "".join(
        f"<tr><th scope=row>{b}%</th>" + "".join(f"<td>{pct(report['curve'][k][b])}</td>" for k, _ in SERIES) + "</tr>"
        for b in (0, 5, 10, 15, 20, 25, 30)
    )
    return f"<table><thead><tr><th scope=col>A person reads</th>{head}</tr></thead><tbody>{rows}</tbody></table>"


def _predictions(rows: list[dict]) -> str:
    if not rows:
        return "<p>No predictions are locked yet.</p>"
    body = "".join(
        f"<tr><th scope=row>{escape(r['company'])}</th><td class=day>{_day(r['meeting'])}</td><td class=day>{_day(r['locked'])}</td><td>{r['items']}</td>"
        f"<td>{r['person']}</td><td><code>{r['fingerprint'][:12]}</code></td><td>{escape(r['outcome'])}</td></tr>"
        for r in rows
    )
    heads = ("Company", "Meeting", "Locked", "Votes", "Sent to a person", "Fingerprint", "NBIM’s votes")
    return (
        "<table><thead><tr>" + "".join(f"<th scope=col>{h}</th>" for h in heads) + f"</tr></thead><tbody>{body}</tbody></table>"
    )


def _memory(report: dict) -> str:
    m = report["memory"]
    said = (
        f"Asked with no documents at all, it named {m['dissents_called_against']} objections, "
        f"and wrongly named {m['agreements_called_against']} agreements as objections. "
    )
    if m["beats_always_agree"]:
        return said + "That beats always agreeing, so the result was also checked without the votes it seemed to know."
    return said + "That is no better than always agreeing, so it was not reciting answers."


def locked(folder: Path = LIVE) -> list[dict]:
    """Predictions fixed before NBIM's vote was public, earliest meeting first."""
    rows = []
    for path in folder.glob("*-20??-??-??.json"):
        body = json.loads(path.read_text())
        entry, seen = body["entry"], path.with_suffix(".revealed")
        outcome = "not public yet"
        if seen.exists():
            items = [i for i in json.loads(seen.read_text())["items"] if i["nbim"] != "not matched"]
            against = [i for i in items if i["nbim"] == "against"]
            outcome = f"objected to {len(against)}, {sum(i['ours'] != 'with' for i in against)} of them flagged" if against else "no objections"
        rows.append({
            "company": entry["company"], "meeting": date.fromisoformat(entry["meeting_date"]),
            "locked": date.fromisoformat(entry["predicted_at"][:10]),
            "items": len(entry["items"]), "person": sum(i["result"] != "with" for i in entry["items"]),
            "fingerprint": body["fingerprint"], "outcome": outcome,
        })  # fmt: skip
    return sorted(rows, key=lambda r: (r["meeting"], r["company"]))


def render(report: dict, example: dict, rows: list[dict]) -> str:
    title, detail = answer(report)
    n, sent = report["counts"], report["sent_to_a_person"]
    chart = {"series": [{"key": k, "label": label, "values": report["curve"][k]} for k, label in SERIES]}
    fill = {
        "title": escape(title),
        "detail": escape(detail),
        "card": _card(example),
        "chart": json.dumps(chart).replace("<", "\\u003c"),
        "table": _table(report),
        "predictions": _predictions(rows),
        "memory": escape(_memory(report)),
        "cases": str(n["cases"]),
        "dissents": str(n["dissents"]),
        "agreements": str(n["agreements"]),
        "real": f"{n['real_resolutions']:,}",
        "real_dissents": str(n["real_dissents"]),
        "sent": pct(sent["board"]),
        "sent_six": pct(sent["six"]),
        "caught": pct(report["caught_with_no_cap"]["board"]),
        "missed": pct(1 - report["caught_with_no_cap"]["board"]),
        "caught_six": pct(report["caught_with_no_cap"]["six"]),
    }
    html = (PAGE / "template.html").read_text()
    for key, value in fill.items():
        html = html.replace("{{" + key + "}}", value)
    return html


def fill_readme(text: str, report: dict) -> str:
    title, detail = answer(report)
    block = f"<!-- result -->\n**{title}** {detail}\n<!-- /result -->"
    return re.sub(r"<!-- result -->.*?<!-- /result -->", lambda _: block, text, flags=re.S)


# --- commands --------------------------------------------------------------------------------


def pick(cid: str) -> dict:
    """Save one real split from the test, to print on the ballot card."""
    m, r = next((m, r) for m, items in load() for r in items if case_id(m, r) == cid)
    o = _read_outcomes("full")["board"][cid]
    return {
        "case_id": cid, "company": m.company, "date": f"{m.date:%B} {m.date.day}, {m.date.year}",
        "number": r.number, "title": r.title, "rec": r.rec, "nbim": r.vote, "reason": r.reason, "question": o.question,
        "seats": [{"name": s.capitalize(), "vote": _spoken(a.vote, r.rec).capitalize(), "sure": a.confidence,
                   "quote": a.quote, "argument": a.argument} for s, a in zip(SEATS, o.answers)],
    }  # fmt: skip


def main(argv: list[str]) -> int:
    chosen = RESULTS / "example.json"
    if argv[:1] == ["pick"] and len(argv) == 2:
        chosen.write_text(json.dumps(pick(argv[1]), indent=1))
    report = json.loads((RESULTS / "report.json").read_text())
    (PAGE / "index.html").write_text(render(report, json.loads(chosen.read_text()), locked()))
    readme = ROOT / "README.md"
    if readme.exists():
        readme.write_text(fill_readme(readme.read_text(), report))
    print(PAGE / "index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
