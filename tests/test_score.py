import pytest

from split_vote.score import Case, alarm, catch_rate, checklist_alarm, difference, review_share

from .helpers import outcome

INVALID = outcome(["with"] * 3, invalid=True)
ALL_AGAINST = outcome(["against"] * 3)
MOSTLY_AGAINST = outcome(["against", "against", "with"])
FINAL_SPLIT = outcome(["with", "with", "against"])
RESOLVED_SPLIT = outcome(["with"] * 3, first=["with", "against", "with"])
UNSURE_WITH = outcome(["with"] * 3, confidence=55)
SURE_WITH = outcome(["with"] * 3, confidence=99)


def case(dissent, weight, level, meeting="m", cid="c"):
    return Case(cid, meeting, dissent, weight, "pay", (level,))


def test_alarm_order():
    order = [INVALID, ALL_AGAINST, MOSTLY_AGAINST, FINAL_SPLIT, RESOLVED_SPLIT, UNSURE_WITH, SURE_WITH]
    assert sorted(reversed(order), key=alarm, reverse=True) == order


def test_surer_opposition_is_reviewed_sooner():
    assert alarm(outcome(["against"] * 3, confidence=95)) > alarm(outcome(["against"] * 3, confidence=55))


def test_three_seats_and_six_asks_are_ranked_on_the_same_scale():
    three = outcome(["against", "with", "with"], confidence=[70, 70, 70])
    asked_six = outcome(["against"] * 2 + ["with"] * 4, confidence=[70] * 6, method="six")
    assert alarm(three) == pytest.approx(alarm(asked_six))


def test_weighted_budget():
    # one dissent of weight 1 and three agreements of weight 33: total 100, so 10% is 10 units
    cs = [case(True, 1, 9)] + [case(False, 33, k) for k in (3, 2, 1)]
    assert catch_rate(cs, 0.10) == 1.0
    cs[0].alarm = (0,)
    assert catch_rate(cs, 0.10) == 0.0


def test_budget_can_end_inside_a_case():
    # the top agreement uses 5 of 10 units; the dissent needs 20, so a quarter of it is reviewed
    cs = [case(False, 5, 9), case(True, 20, 8), case(False, 75, 1)]
    assert catch_rate(cs, 0.10) == pytest.approx(0.25)


def test_ties_share_credit():
    assert catch_rate([case(True, 1, 1)] + [case(False, 1, 1)] * 99, 0.10) == pytest.approx(0.10)


def test_checklist_order():
    order = ["shareholder", "pay", "director", "other"]
    assert sorted(reversed(order), key=checklist_alarm, reverse=True) == order


def test_same_method_has_no_difference():
    cs = [case(i % 4 == 0, 1, i, meeting=str(i // 3), cid=str(i)) for i in range(40)]
    assert difference(cs, cs, n=50) == (0.0, 0.0, 0.0)


def test_difference_finds_a_clear_winner_and_not_a_tie():
    def method(good):
        return [
            Case(str(i), str(i), i < 30, 1, "pay", ((2,) if (i < 30) == good else (1,))) for i in range(300)
        ]

    est, low, high = difference(method(True), method(False), n=200)
    assert est == pytest.approx(1.0) and low > 0.5 and high <= 1.0


def test_difference_needs_the_same_cases_in_the_same_order():
    a, b = [case(True, 1, 1, cid="a")], [case(True, 1, 1, cid="b")]
    with pytest.raises(ValueError):
        difference(a, b, n=5)


def test_review_share_is_weighted():
    cs = [case(True, 1, 1), case(False, 3, 1)]
    assert review_share(cs, [ALL_AGAINST, SURE_WITH]) == pytest.approx(0.25)
