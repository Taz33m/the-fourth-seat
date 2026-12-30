import json
import subprocess
from datetime import date

import pytest

from split_vote import run
from split_vote.nbim import Meeting, Resolution
from split_vote.run import NotFrozen, check_frozen, eligible, evaluate, headline, sample

from .helpers import answers, outcome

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
    (tmp_path / "votes.jsonl").write_text("one\n")
    (tmp_path / "proxies").mkdir()
    (tmp_path / "proxies" / "T1-2026-05-06.txt").write_text("the proxy statement")
    monkeypatch.setattr(run, "VOTES", tmp_path / "votes.jsonl")
    monkeypatch.setattr(run, "PROXIES", tmp_path / "proxies")
    proxies = {"T1-2026-05-06": run.sha256(tmp_path / "proxies" / "T1-2026-05-06.txt")}
    note = {"votes_sha256": run.sha256(run.VOTES), "proxies_sha256": proxies}
    (tmp_path / "data/results/sample.json").write_text(json.dumps(note))
    (tmp_path / ".gitignore").write_text("votes.jsonl\nproxies/\n")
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


def test_freeze_covers_the_evidence_that_is_too_big_for_git(repo):
    path, git = repo
    git("tag", "freeze-v1")
    for file, words in ((path / "votes.jsonl", "voting record"), (path / "proxies/T1-2026-05-06.txt", "T1-2026-05-06")):
        before = file.read_text()
        file.write_text("changed")
        with pytest.raises(NotFrozen, match=words):
            check_frozen()
        file.unlink()
        with pytest.raises(NotFrozen, match=words):
            check_frozen()
        file.write_text(before)
        check_frozen()


@pytest.mark.parametrize("name", ["split_vote/run.py", "split_vote/nbim.py", "split_vote/score.py"])
def test_scoring_and_case_rules_are_frozen_too(repo, name):
    path, git = repo
    git("tag", "freeze-v1")
    (path / name).write_text("changed")
    with pytest.raises(NotFrozen):
        check_frozen()


def test_freeze_needs_every_piece_in_the_tag(repo):
    path, git = repo
    git("rm", "-q", "--cached", "data/results/sample.json")
    git("commit", "-qm", "forgot the sample")
    git("tag", "freeze-v1")
    with pytest.raises(NotFrozen, match="sample.json"):
        check_frozen()


def test_freeze_needs_the_fingerprints(repo):
    path, git = repo
    (path / "data/results/sample.json").write_text("{}")
    git("commit", "-qam", "no fingerprints")
    git("tag", "freeze-v1")
    with pytest.raises(NotFrozen, match="fingerprint"):
        check_frozen()


def test_report_is_refused_once_the_scoring_has_changed(repo, capsys):
    assert run.main(["report"]) == 1 and "Not frozen" in capsys.readouterr().out


def test_the_same_ballot_listed_twice_counts_once():
    # Newmont, 2026-05-12: two meeting ids, one ballot
    a = (Meeting("1", "Newmont", "NEM", date(2026, 5, 12), "Annual", "United States"), [res("1", "Elect Director A")])
    b = (Meeting("2", "Newmont", "NEM", date(2026, 5, 12), "Annual", "United States"), [res("1", "Elect Director A")])
    assert eligible([a, b], *SPRING) == [a]


def test_a_run_with_failed_calls_is_not_saved_as_a_result(tmp_path, monkeypatch, capsys):
    cs = sample(votes(), *SPRING, dissents=2, agreements=4)
    bad = {c.case_id: outcome(["with"] * 3, case_id=c.case_id) for c in cs}
    bad[cs[0].case_id].failures = 2
    good = {c.case_id: outcome(["with"] * 6, case_id=c.case_id, method="six") for c in cs}
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "load", lambda: [])
    monkeypatch.setattr(run, "run_cases", lambda cases, rows: {"board": bad, "six": good, "one": good})
    with pytest.raises(run.CallFailed, match="2 calls failed"):
        run._run_and_save("full", cs)
    assert not (tmp_path / "full.json").exists()
    run._run_and_save("full", cs, accept_failures=True)
    assert json.loads((tmp_path / "full.json").read_text())["failed_calls"] == 2


def test_memory_check_compares_with_always_agree():
    cs = sample(votes(), *SPRING, dissents=60, agreements=200)

    def says(rule):
        return {c.case_id: answers([rule(c)])[0] for c in cs}

    guess = run.memory_report(cs, says(lambda c: "against" if c.category == "shareholder" or c.dissent else "with"))
    assert guess["dissents_called_against"] == "60 of 60" and guess["agreements_called_against"] == "60 of 200"
    assert guess["beats_always_agree"] is False  # 90 real objections found, 90 real agreements lost
    assert run.memory_report(cs, says(lambda c: "against" if c.dissent else "with"))["beats_always_agree"] is True
    assert run.memory_report(cs, says(lambda c: "with"))["beats_always_agree"] is False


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
