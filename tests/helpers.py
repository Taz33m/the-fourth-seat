from split_vote.model import Answer
from split_vote.methods import Outcome


def answers(votes, confidence=80, quote="shares vest over three years"):
    conf = confidence if isinstance(confidence, list) else [confidence] * len(votes)
    return [Answer(v, c, quote, "because") for v, c in zip(votes, conf)]


def outcome(final, first=None, invalid=False, confidence=80, method="board", case_id="ACME-2026-05-06-3", question=""):
    trusted = [not invalid] + [True] * (len(final) - 1)
    return Outcome(case_id, method, first or final, final, trusted, answers(final, confidence), question)
