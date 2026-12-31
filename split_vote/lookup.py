"""A second rival with no AI, added after the test: how often has NBIM opposed this before?

It ranks each vote by NBIM's own past votes: the same kind of resolution, then ones with a similar title, then the
same director or the same item at this company. It is not part of the comparison that was fixed in advance.
"""

import json
import sys
from collections import defaultdict
from dataclasses import replace
from datetime import date

from .nbim import load
from .packet import _alike, _words, case_id
from .run import RESULTS, _read_cases, _read_outcomes, ranked
from .score import Case, catch_rate, difference

CUT = date(2026, 4, 1)  # nothing from the test window
PULL = 3  # how many votes the broader rate counts for when the closer history is thin
ALIKE = 0.5


def _blend(votes: list, rate: float) -> float:
    return (sum(r.dissent for r in votes) + PULL * rate) / (len(votes) + PULL)


def scores(cases: list[Case], rows: list) -> dict[str, float]:
    """How likely an objection looks from NBIM's record before the test, for each case."""
    where = {case_id(m, r): (m, r) for m, items in rows for r in items}
    past = defaultdict(list)
    for m, items in rows:
        if m.date < CUT:
            for r in items:
                if r.votable:
                    past[r.category].append((m.ticker, r))
    out = {}
    for c in cases:
        m, res = where[c.case_id]
        known, director = past[res.category], res.category == "director"
        near = [] if director else [(t, r) for t, r in known if _alike(r.title, res.title) >= ALIKE]
        if director:
            here = [r for t, r in known if t == m.ticker and _words(r.title)[-1:] == _words(res.title)[-1:]]
        else:
            here = [r for t, r in near if t == m.ticker]
        rate = sum(r.dissent for _, r in known) / max(1, len(known))
        out[c.case_id] = round(_blend(here, _blend([r for _, r in near], rate)), 6)
    return out


def compare(cases: list[Case], likely: dict[str, float], results: dict) -> dict:
    mine = [replace(c, alarm=(likely[c.case_id],)) for c in cases]
    return {
        "at_10": catch_rate(mine, 0.10),
        "curve": [catch_rate(mine, b / 100) for b in range(31)],
        "board_minus_lookup": difference(ranked(cases, results["board"]), mine),
        "one_minus_lookup": difference(ranked(cases, results["one"]), mine),
    }


def main() -> int:
    cases = _read_cases("sample")
    likely = scores(cases, load())
    body = compare(cases, likely, _read_outcomes("full")) | {"scores": likely}
    (RESULTS / "lookup.json").write_text(json.dumps(body, indent=1))
    print(json.dumps({k: v for k, v in body.items() if k not in ("scores", "curve")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
