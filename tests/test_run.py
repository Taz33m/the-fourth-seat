import subprocess
from datetime import date

import pytest

from split_vote import run
from split_vote.nbim import Meeting, Resolution
from split_vote.run import NotFrozen, check_frozen, eligible, evaluate, headline, sample

from .helpers import outcome

SPRING = (date(2026, 4, 1), date(2026, 6, 30))


def meeting(i, day=date(2026, 5, 6), kind="Annual"):
    return Meeting(str(i), f"Co {i}", f"T{i}", day, kind, "United States")


def res(i, title, dissent=False, sh=False, vote=None):
    return Resolution("m", str(i), title, sh, "For", vote or ("Against" if dissent else "For"), "", [])


def votes():
    """90 meetings: 90 dissents on pay, 2,700 agreements (300 pay, 90 shareholder, 1,800 director, 510 other)."""
    rows, pay, other = [], 300, 510
    for i in range(90):
        items = [res("d", "Advisory Vote on Compensation", dissent=True), res("s", "Report on Lobbying", sh=True)]
        items += [res(f"e{j}", f"Elect Director {j}") for j in range(20)]
        n_pay = pay // 90 + (i < pay % 90)
        n_other = other // 90 + (i < other % 90)
        items += [res(f"p{j}", "Approve Omnibus Stock Plan") for j in range(n_pay)]
        items += [res(f"o{j}", "Ratify Auditors") for j in range(n_other)]
        rows.append((meeting(i), items))
    return rows


def test_weights_restore_the_real_mix():
    cs = sample(votes(), *SPRING, dissents=60, agreements=200)
    assert len(cs) == 260 and len({c.case_id for c in cs}) == 260
    assert sum(c.weight for c in cs if c.dissent) == pytest.approx(90)
    assert sum(c.weight for c in cs if c.category == "pay" and not c.dissent) == pytest.approx(300)
    assert sum(c.weight for c in cs if not c.dissent) == pytest.approx(2700)


def test_sample_is_repeatable_and_spread_out():
    a, b = (sample(votes(), *SPRING, dissents=60, agreements=200) for _ in range(2))
    assert [c.case_id for c in a] == [c.case_id for c in b]
    kinds = [c.category for c in a if not c.dissent]
    assert min(kinds.count(k) for k in ("pay", "shareholder", "director")) == 60


def test_short_groups_are_topped_up_from_the_others():
    rows = [(meeting(i), [res("e", "Elect Director A"), res("d", "Say on Pay", dissent=True)]) for i in range(50)]
    cs = sample(rows, *SPRING, dissents=10, agreements=40)
    assert sum(not c.dissent for c in cs) == 40


def test_contested_special_and_out_of_season_meetings_are_left_out():
    good = (meeting(1), [res("1", "Elect Director A")])
    contested = (meeting(2), [res("1", "Elect Director A"), res("2", "Elect Director B", vote="Do not vote")])
    special = (meeting(3, kind="Special"), [res("1", "Approve Merger")])
    late = (meeting(4, day=date(2026, 7, 1)), [res("1", "Elect Director A")])
    assert eligible([good, contested, special, late], *SPRING) == [good]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-C", tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)

    for name in run.FROZEN:
        p = tmp_path / name
        if p.suffix:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        else:
            p.mkdir(parents=True, exist_ok=True)
            (p / "company.md").write_text("x")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "x")
    monkeypatch.setattr(run, "ROOT", tmp_path)
    return tmp_path, git


def test_full_run_refuses_changed_prompts(repo):
    path, git = repo
    with pytest.raises(NotFrozen):
        check_frozen()  # no tag yet
    git("tag", "freeze-v1")
    check_frozen()
    (path / "prompts" / "company.md").write_text("changed")
    with pytest.raises(NotFrozen):
        check_frozen()
    git("commit", "-qam", "changed after the freeze")
    with pytest.raises(NotFrozen):
        check_frozen()


def test_freeze_covers_the_voting_record_too(repo, monkeypatch):
    path, git = repo
    votes_file = path / "votes.jsonl"
    votes_file.write_text("one\n")
    monkeypatch.setattr(run, "VOTES", votes_file)
    (path / "data/results/sample.json").write_text('{"votes_sha256": "%s"}' % run.votes_sha256())
    git("commit", "-qam", "sample")
    git("tag", "freeze-v1")
    check_frozen()
    votes_file.write_text("one\ntwo\n")
    with pytest.raises(NotFrozen, match="voting record"):
        check_frozen()


def test_headline_never_oversells():
    assert headline((0.2, 0.05, 0.35)) == "board"
    assert headline((-0.2, -0.35, -0.05)) == "six"
    assert headline((0.2, -0.01, 0.4)) == "too close to call"
    assert headline((0.2, 0.0, 0.4)) == "too close to call"


def test_evaluate_scores_every_method_on_the_same_cases():
    cs = sample(votes(), *SPRING, dissents=60, agreements=200)
    right = {c.case_id: outcome(["against" if c.dissent else "with"] * 3, case_id=c.case_id) for c in cs}
    blind = {c.case_id: outcome(["with"] * 6, case_id=c.case_id, method="six") for c in cs}
    out = evaluate(cs, {"board": right, "six": blind, "one": blind})
    # 90 dissents in 2,790 resolutions is 3.2%, so a perfect queue fits inside a 10% budget
    assert out["catch_at_10"]["board"] == pytest.approx(1.0)
    assert out["catch_at_10"]["six"] == pytest.approx(0.10)
    assert out["headline"] == "board"
    # the checklist reads all 90 shareholder items first, then 189 of the 390 pay items
    assert out["catch_at_10"]["checklist"] == pytest.approx(189 / 390)
    assert out["curve"]["board"][0] == 0 and len(out["curve"]["board"]) == 31
    assert out["counts"] == {"cases": 260, "dissents": 60, "agreements": 200, "real_dissents": 90, "real_resolutions": 2790}
