"""How many of NBIM's dissents does a method put in front of a person, for the same amount of review?"""

import random
from collections import defaultdict
from dataclasses import dataclass

from .methods import Outcome

CHECKLIST = {"shareholder": 3, "pay": 2, "director": 1, "other": 0}


@dataclass
class Case:
    case_id: str
    meeting_id: str
    dissent: bool
    weight: float  # how many real resolutions this sampled one stands for
    category: str
    alarm: tuple = ()  # higher means a person should see it sooner


def alarm(o: Outcome) -> tuple:
    """Bad answers, then unanimous opposition, then splits, then splits that were talked out, then doubt."""
    against = o.final.count("against") / len(o.final)
    if o.invalid:
        level = 4
    elif against == 1:
        level = 3
    elif against > 0:
        level = 2
    else:
        level = 1 if "against" in o.first else 0
    return level, round(against, 6), round(sum(a.lean for a in o.answers) / len(o.answers), 6)


def checklist_alarm(category: str) -> tuple:
    return (CHECKLIST[category],)


def catch_rate(cases: list[Case], budget: float) -> float:
    """The share of dissents reached when a person reviews this share of all resolutions, worst first."""
    groups = defaultdict(lambda: [0.0, 0.0])
    for c in cases:
        groups[c.alarm][0] += c.weight
        groups[c.alarm][1] += c.weight * c.dissent
    left = budget * sum(g[0] for g in groups.values())
    caught = 0.0
    for key in sorted(groups, reverse=True):
        weight, dissents = groups[key]
        part = min(1.0, left / weight)
        caught += part * dissents
        left -= part * weight
        if left <= 0:
            break
    return caught / sum(g[1] for g in groups.values())


def difference(a: list[Case], b: list[Case], budget: float = 0.10, n: int = 2000, seed: int = 0):
    """Method a minus method b, with a 95% range from redrawing whole meetings."""
    if [c.case_id for c in a] != [c.case_id for c in b]:
        raise ValueError("both methods must be scored on the same cases")
    meetings = defaultdict(list)
    for i, c in enumerate(a):
        meetings[c.meeting_id].append(i)
    names, rng, draws = sorted(meetings), random.Random(seed), []
    while len(draws) < n:
        picked = [i for m in rng.choices(names, k=len(names)) for i in meetings[m]]
        if any(a[i].dissent for i in picked):
            draws.append(catch_rate([a[i] for i in picked], budget) - catch_rate([b[i] for i in picked], budget))
    draws.sort()
    return catch_rate(a, budget) - catch_rate(b, budget), draws[int(0.025 * n)], draws[min(n - 1, int(0.975 * n))]


def review_share(cases: list[Case], outcomes: list[Outcome]) -> float:
    """How much a method sends to a person when nobody caps it."""
    sent = sum(c.weight for c, o in zip(cases, outcomes) if o.decision == "person")
    return sent / sum(c.weight for c in cases)
