"""The experiment: draw the cases, freeze everything, run every method once, report."""

import hashlib
import json
import random
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

from .fetch import FetchError
from .methods import Outcome, board, one, six
from .model import CALLS, MODEL, Answer, CallFailed, UsageLimit, ask
from .nbim import VOTES, load
from .packet import PROXIES, NoProxy, build, case_id, proxy_text
from .score import Case, alarm, catch_rate, checklist_alarm, difference, review_share

ROOT = Path(__file__).parent.parent
RESULTS = ROOT / "data" / "results"
TAG = "freeze-v1"
FROZEN = [
    "prompts", "split_vote/methods.py", "split_vote/packet.py", "split_vote/score.py", "split_vote/model.py",
    "split_vote/nbim.py", "split_vote/run.py",
    "data/guidelines.txt", "data/results/sample.json",
]  # fmt: skip
SPRING = (date(2026, 4, 1), date(2026, 6, 30))  # the test: after the model's training data ends
WINTER = (date(2026, 2, 1), date(2026, 3, 31))  # the pilot: also after it, but not in the test
MIX = {"pay": 0.3, "shareholder": 0.3, "director": 0.3, "other": 0.1}


class NotFrozen(Exception):
    pass


# --- drawing the cases -----------------------------------------------------------------------


def eligible(rows: list, start: date, end: date) -> list:
    """Ordinary annual meetings in the window. Proxy fights are left out: they have two ballots."""
    found = {}
    for m, items in rows:
        contested = any(r.vote.lower() == "do not vote" for r in items)
        if start <= m.date <= end and "Annual" in m.type and not contested:
            found.setdefault((m.ticker, m.date), (m, items))  # NBIM lists some ballots twice
    return list(found.values())


def sample(rows: list, start: date, end: date, dissents: int, agreements: int, seed: int = 2027) -> list[Case]:
    """Many dissents, some agreements, each weighted by how many real resolutions it stands for."""
    pools = defaultdict(list)
    for m, items in eligible(rows, start, end):
        for r in items:
            if r.votable:
                pools["dissent" if r.dissent else r.category].append((m, r))
    want = {k: min(len(pools[k]), round(agreements * share)) for k, share in MIX.items()}
    while sum(want.values()) < agreements and any(want[k] < len(pools[k]) for k in MIX):
        room = [k for k in MIX if want[k] < len(pools[k])]
        want[max(room, key=lambda k: MIX[k] / (want[k] + 1))] += 1
    want["dissent"] = min(len(pools["dissent"]), dissents)
    rng, cases = random.Random(seed), []
    for kind in ("dissent", *MIX):
        pool = sorted(pools[kind], key=lambda mr: case_id(*mr))
        for m, r in rng.sample(pool, want[kind]):
            cases.append(Case(case_id(m, r), m.id, r.dissent, len(pool) / want[kind], r.category))
    return cases


def with_proxies(rows: list) -> list:
    """Keep the meetings whose proxy statement we can find. Done before drawing, so the weights stay right."""

    def usable(row):
        try:
            return len(proxy_text(row[0])) > 20_000
        except (NoProxy, FetchError):
            return False

    with ThreadPoolExecutor(4) as pool:
        return [row for row, ok in zip(rows, pool.map(usable, rows)) if ok]


# --- running the methods ---------------------------------------------------------------------


def run_cases(cases: list[Case], rows: list) -> dict[str, dict[str, Outcome]]:
    """Every method on every case. Finished calls are on disk, so a stopped run carries on."""
    where = {case_id(m, r): (m, r) for m, items in rows for r in items}
    out = {"board": {}, "six": {}, "one": {}}

    def go(c: Case):
        m, r = where[c.case_id]
        packet = build(m, r, rows, proxy_text(m))
        asked = six(packet, MODEL, saving=True)
        return c.case_id, {"six": asked, "one": one(asked), "board": board(packet, MODEL)}

    with ThreadPoolExecutor(8) as pool:
        for i, (cid, got) in enumerate(pool.map(go, cases), 1):
            for name, o in got.items():
                out[name][cid] = o
            if i % 10 == 0:
                print(f"{i} of {len(cases)} cases done", flush=True)
    return out


def check_frozen() -> None:
    """The test runs only on exactly what was tagged before anyone saw a result."""
    done = subprocess.run(["git", "-C", ROOT, "diff", "--quiet", TAG, "--", *FROZEN], capture_output=True, text=True)
    if done.returncode:
        raise NotFrozen(done.stderr.strip() or f"prompts, methods or cases differ from {TAG}")
    for name in FROZEN:  # git diff says nothing about a file that was never committed
        if subprocess.run(["git", "-C", ROOT, "cat-file", "-e", f"{TAG}:{name}"], capture_output=True).returncode:
            raise NotFrozen(f"{name} is not part of {TAG}")
    note = json.loads((ROOT / "data/results/sample.json").read_text())
    if not note.get("votes_sha256") or not note.get("proxies_sha256"):
        raise NotFrozen("the sample has no fingerprint for its evidence")
    if not _same(VOTES, note["votes_sha256"]):
        raise NotFrozen("the voting record has changed since the cases were drawn")
    for name, fingerprint in note["proxies_sha256"].items():
        if not _same(PROXIES / f"{name}.txt", fingerprint):
            raise NotFrozen(f"the proxy statement for {name} has changed since the cases were drawn")


def sha256(path: Path) -> str:
    """The evidence is too big for git, so its fingerprint is frozen instead."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _same(path: Path, fingerprint: str) -> bool:
    return path.exists() and sha256(path) == fingerprint


# --- reading the result ----------------------------------------------------------------------


def headline(diff: tuple[float, float, float]) -> str:
    _, low, high = diff
    return "board" if low > 0 else "six" if high < 0 else "too close to call"


def ranked(cases: list[Case], outcomes: dict[str, Outcome] | None) -> list[Case]:
    if outcomes is None:
        return [replace(c, alarm=checklist_alarm(c.category)) for c in cases]
    return [replace(c, alarm=alarm(outcomes[c.case_id])) for c in cases]


def evaluate(cases: list[Case], results: dict[str, dict[str, Outcome]]) -> dict:
    scored = {name: ranked(cases, results[name]) for name in ("board", "six", "one")}
    scored["checklist"] = ranked(cases, None)
    main = difference(scored["board"], scored["six"])
    agreed = [c for c in cases if not c.dissent]
    return {
        "headline": headline(main),
        "board_minus_six": main,
        "board_minus_one": difference(scored["board"], scored["one"]),
        "board_minus_checklist": difference(scored["board"], scored["checklist"]),
        "catch_at_10": {k: catch_rate(v, 0.10) for k, v in scored.items()},
        "curve": {k: [catch_rate(v, b / 100) for b in range(31)] for k, v in scored.items()},
        "sent_to_a_person": {k: review_share(cases, [results[k][c.case_id] for c in cases]) for k in results},
        "caught_with_no_cap": {
            k: sum(c.weight for c in cases if c.dissent and results[k][c.case_id].decision == "person")
            / sum(c.weight for c in cases if c.dissent)
            for k in results
        },
        "unreliable": {k: sum(o.invalid for o in results[k].values()) for k in results},
        "counts": {
            "cases": len(cases),
            "dissents": len(cases) - len(agreed),
            "agreements": len(agreed),
            "real_dissents": round(sum(c.weight for c in cases if c.dissent)),
            "real_resolutions": round(sum(c.weight for c in cases)),
        },
    }


def memory(cases: list[Case], rows: list) -> dict[str, Answer]:
    """Could the model simply remember the answer? Ask with no evidence at all."""
    where = {case_id(m, r): (m, r) for m, items in rows for r in items}
    system = "You recall public facts about how Norges Bank Investment Management (NBIM) voted at company meetings."

    def go(c: Case):
        m, r = where[c.case_id]
        user = (
            f"At the {m.company} annual meeting on {m.date}, the board recommended voting {r.rec} on: {r.title}. "
            'Did NBIM vote "with" the board or "against" it? Confidence from 50 to 100. Leave the quote empty.'
        )
        return c.case_id, ask(system, user, MODEL, "memory")

    with ThreadPoolExecutor(8) as pool:
        return dict(pool.map(go, cases))


def memory_report(cases: list[Case], recalled: dict[str, Answer]) -> dict:
    """Does the model know the answers without evidence? Only if it does better than always saying "with"."""

    def called_against(dissent: bool) -> str:
        group = [c for c in cases if c.dissent == dissent]
        return f"{sum(recalled[c.case_id].vote == 'against' for c in group)} of {len(group)}"

    right = sum(c.weight for c in cases if (recalled[c.case_id].vote == "against") == c.dissent)
    return {
        "dissents_called_against": called_against(True),
        "agreements_called_against": called_against(False),
        "beats_always_agree": right > sum(c.weight for c in cases if not c.dissent) + 1e-6,
    }


# --- commands --------------------------------------------------------------------------------


def _write(name: str, body) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(body, indent=1))


def _read_cases(name: str) -> list[Case]:
    return [Case(**c | {"alarm": ()}) for c in json.loads((RESULTS / f"{name}.json").read_text())["cases"]]


def _read_outcomes(name: str) -> dict[str, dict[str, Outcome]]:
    body = json.loads((RESULTS / f"{name}.json").read_text())["outcomes"]
    return {
        method: {cid: Outcome(**o | {"answers": [Answer(**a) for a in o["answers"]]}) for cid, o in got.items()}
        for method, got in body.items()
    }


def _draw(name: str, window: tuple[date, date], dissents: int, agreements: int) -> list[Case]:
    rows = eligible(load(), *window)
    usable = with_proxies(rows)
    cases = sample(usable, *window, dissents=dissents, agreements=agreements)
    note = {"meetings_in_window": len(rows), "with_a_usable_proxy": len(usable), "window": [str(d) for d in window]}
    print(note, dict(Counter("dissent" if c.dissent else c.category for c in cases)))
    drawn = {c.meeting_id for c in cases}
    names = sorted(f"{m.ticker}-{m.date}" for m, _ in usable if m.id in drawn)
    note["votes_sha256"] = sha256(VOTES)
    note["proxies_sha256"] = {n: sha256(PROXIES / f"{n}.txt") for n in names}
    _write(name, note | {"cases": [asdict(c) for c in cases]})
    return cases


def _spent() -> float:
    return sum(json.loads(p.read_text()).get("cost", 0) for p in CALLS.glob("*.json")) if CALLS.exists() else 0.0


def _run_and_save(name: str, cases: list[Case], accept_failures: bool = False) -> None:
    before = _spent()
    results = run_cases(cases, load())
    failed = sum(o.failures for method in ("board", "six") for o in results[method].values())
    if failed and not accept_failures:
        raise CallFailed(
            f"{failed} calls failed, so nothing was saved as a result. If the same calls keep failing, "
            "add --accept-failures: those cases then count as sent to a person."
        )
    outcomes = {k: {c: asdict(o) for c, o in v.items()} for k, v in results.items()}
    _write(name, {"model": MODEL, "failed_calls": failed, "outcomes": outcomes})
    print(f"list price of new calls: ${_spent() - before:.2f}")


def main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    try:
        if command == "sample":
            _draw("sample", SPRING, dissents=150, agreements=350)
        elif command == "pilot":
            _run_and_save("pilot", _draw("pilot_sample", WINTER, dissents=10, agreements=10))
        elif command == "full":
            check_frozen()
            _run_and_save("full", _read_cases("sample"), accept_failures="--accept-failures" in argv)
        elif command == "memory":
            check_frozen()
            _write("memory", {k: asdict(a) for k, a in memory(_read_cases("sample"), load()).items()})
        elif command == "report":
            check_frozen()
            cases, results = _read_cases("sample"), _read_outcomes("full")
            report = evaluate(cases, results)
            report["failed_calls"] = json.loads((RESULTS / "full.json").read_text())["failed_calls"]
            recalled = {k: Answer(**a) for k, a in json.loads((RESULTS / "memory.json").read_text()).items()}
            report["memory"] = memory_report(cases, recalled)
            known = {c.case_id for c in cases if c.dissent and recalled[c.case_id].vote == "against"}
            if known:
                report["without_remembered_cases"] = evaluate([c for c in cases if c.case_id not in known], results)
            _write("report", report)
            print(json.dumps({k: v for k, v in report.items() if k != "curve"}, indent=1))
        else:
            print("usage: python -m split_vote.run sample | pilot | full | memory | report")
            return 2
    except NotFrozen as e:
        print(f"Not frozen: {e}")
        return 1
    except (UsageLimit, CallFailed) as e:
        print(f"Stopped: {e}\nFinished calls are saved. Run the same command again to carry on.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
