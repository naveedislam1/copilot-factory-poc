"""The inner-loop driver, tested end to end with a fake `copilot` in a throw-away git repository."""
# ruff: noqa: E501

import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from factory_poc.driver import driver as d
from factory_poc.schemas.models import RunRecord
from factory_poc.services import factory_run, kitseed

FAKE_COPILOT = """#!{python}
import json, os, sys
from pathlib import Path
a = sys.argv
prompt = a[a.index("-p") + 1]
usage = a[a.index("--usage-output-file") + 1]
scenario = os.environ["FAKE_SCENARIO"]
repo, scratch = Path(os.environ["FAKE_REPO"]), Path(os.environ["FAKE_SCRATCH"])
def good_fix():
    (repo / "patroni/foo.py").write_text("def half(x):\\n    return x / 2\\n")
def add_test():
    (repo / "tests/test_foo.py").write_text(
        "from patroni.foo import half\\n\\n\\ndef test_half():\\n    assert half(4) == 2\\n\\n\\n"
        "def test_half_odd():\\n    assert half(5) == 2.5\\n")
def root_cause():
    (scratch / "root_cause.md").write_text(
        "Integer division dropped the fraction, so odd numbers fail.\\n"
        "Other places checked: no other callers of average() in this project."
    )
if prompt.startswith("PLAN TASK"):
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "plan.md").write_text("Fix half() in patroni/foo.py: use true division.\\n")
elif prompt.startswith("TEST AUTHOR TASK"):
    if scenario in ("good", "indep_fail"):
        indep = scratch / "indep"
        indep.mkdir(parents=True, exist_ok=True)
        want = "2.5" if scenario == "good" else "3"
        (indep / "test_issue_half.py").write_text(
            "from patroni.foo import half\\n\\n\\ndef test_half_fraction():\\n    assert half(5) == " + want + "\\n")
        (indep / "test_issue_passes.py").write_text(
            "from patroni.foo import half\\n\\n\\ndef test_already_fine():\\n    assert half(4) == 2\\n")
elif prompt.startswith("REVIEW TASK"):
    ok = (repo / "tests/test_foo.py").read_text().count("def test_") > 1
    why = "has a real test" if ok else "no test"
    checks = dict.fromkeys(("right_layer", "other_places", "whole_pattern", "minimal", "existing_tests", "real_behaviour"), ok)
    (scratch / "review.json").write_text(json.dumps({{"approved": ok, "checks": checks, "reasons": [why]}}))
    if scenario == "reviewer_edits":
        (repo / "patroni/foo.py").write_text("tampered")
elif prompt.startswith("REPAIR TASK"):
    if scenario == "needs_repair":
        add_test()
else:
    if scenario in ("good", "indep_fail"):
        add_test(); good_fix(); root_cause()
    elif scenario in ("needs_repair", "reviewer_edits"):
        good_fix(); root_cause()
Path(usage).write_text(json.dumps({{"totalNanoAiu": int(float(os.environ.get("FAKE_CREDITS", 10)) * 1e9),
    "tokenDetails": {{"output": {{"tokenCount": 5}}}}}}))
print("fake copilot done; loaded /kit/companion/engineering.md")
"""


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}  # fmt: skip
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True, env=env
    ).stdout.strip()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> d.Config:
    repo, out = tmp_path / "testbed", tmp_path / "out"
    (repo / "patroni").mkdir(parents=True)
    (repo / "tests").mkdir()
    out.mkdir()
    (repo / "patroni/__init__.py").write_text("")
    (repo / "patroni/foo.py").write_text("def half(x):\n    return x // 2\n")
    (repo / "tests/test_foo.py").write_text(
        "from patroni.foo import half\n\n\ndef test_half():\n    assert half(4) == 2\n"
    )
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "copilot"
    fake.write_text(FAKE_COPILOT.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    # In the real images Patroni is installed; here the kit's bare `pytest` needs the repo on the path.
    monkeypatch.setenv("PYTHONPATH", str(repo))
    monkeypatch.setenv("FAKE_REPO", str(repo))
    monkeypatch.setenv("FAKE_SCRATCH", str(out / "scratch"))
    kit = tmp_path / "kit"  # built from the seed, so the test does not depend on the live (gitignored) kit
    kitseed.build("patroni", kit)
    return d.Config(repo=repo, out=out, kit=kit, base_commit=base, model="m", kit_version="k1",
                    run_id="r", task_id="t",
                    copilot=str(fake), total_secs=900, indep_tests=True)  # fmt: skip


def run(cfg: d.Config, scenario: str, monkeypatch: pytest.MonkeyPatch, credits: float = 10) -> dict:
    monkeypatch.setenv("FAKE_SCENARIO", scenario)
    monkeypatch.setenv("FAKE_CREDITS", str(credits))
    return d.Driver(cfg, "half(5) returns 2 instead of 2.5").run()


def test_good_run_is_ready_with_no_repairs(world, monkeypatch):
    ev = run(world, "good", monkeypatch)
    assert ev["verdict"]["ready"] is True and ev["verdict"]["ready_basis"] == "proven"
    assert ev["verdict"]["tier"] == "first_pass" and "first attempt" in ev["verdict"]["reason"]
    assert ev["repair_rounds"] == 0 and ev["first_failed_gate"] is None
    assert {
        g: ev["gates"][g]["status"] for g in ("G1", "G2", "G3", "G5", "G6", "G7", "G8", "G9")
    } == dict.fromkeys(("G1", "G2", "G3", "G5", "G6", "G7", "G8", "G9"), "pass")
    # only the independent test that FAILS on the original code is kept: the one that already passes is dropped
    assert [f.name for f in d.indep_dir(world).glob("test_*.py")] == ["test_issue_half.py"]
    assert not list((world.repo / "tests").glob("test_zz_indep_*"))  # never left in the repository
    assert ev["scorers"]["repro_failed_before"] is True and ev["scorers"]["repro_passed_after"] is True
    assert ev["resolved"] is None  # the harness fills this after grading, never the driver
    assert "x / 2" in (world.out / "patch_raw.diff").read_text()
    assert ev["cost"]["calls"] == 4 and ev["cost"]["credits"] == 40  # plan, tests, implement, review
    assert ev["kit_items_loaded"] == ["companion/engineering.md"]
    assert json.loads((world.out / "usage.json").read_text())["totalNanoAiu"] == 40 * 1e9
    assert "===== implement =====" in (world.out / "transcript.txt").read_text()


def test_missing_test_fails_g1_then_repair_fixes_it(world, monkeypatch):
    ev = run(world, "needs_repair", monkeypatch)
    assert ev["first_failed_gate"] == "G1" and ev["repair_rounds"] == 1
    # the checks pass in the end, but only after a repair: unverified, not called ready
    assert ev["verdict"]["ready"] is False and ev["verdict"]["tier"] == "after_repair"
    assert "only after 1 repair round" in ev["verdict"]["reason"]
    assert ev["scorers"]["reviewer_objected"] is True
    assert [h["failed"] for h in ev["history"]][0] == ["G1", "G5"]


def test_never_fixed_stops_after_two_repairs_and_is_not_ready(world, monkeypatch):
    ev = run(world, "nothing", monkeypatch)
    assert ev["verdict"]["ready"] is False and ev["repair_rounds"] == 2
    assert "G1" in ev["verdict"]["reason"]
    assert ev["cost"]["calls"] == 1 + 1 + 1 + 3 + 2  # plan, tests, implement, 3 reviews, 2 repairs
    assert (world.out / "patch_raw.diff").read_text() == ""


def test_credit_budget_stops_further_calls(world, monkeypatch):
    world.credits_total = 100
    world.credits_tests = 0  # no test-author call: the budget arithmetic below is about implement and review
    ev = run(world, "nothing", monkeypatch, credits=40)
    assert ev["verdict"]["ready"] is False
    assert ev["cost"]["calls"] == 2  # implement and one review; a repair would get under the 30 minimum
    assert ev["cost"]["credits"] == 80


def test_reviewer_cannot_change_the_code_under_review(world, monkeypatch):
    run(world, "reviewer_edits", monkeypatch)
    assert (world.repo / "patroni/foo.py").read_text() != "tampered"


def test_unreproducible_bug_can_be_ready_but_is_labelled_reasoned(world, monkeypatch):
    world.scratch.mkdir(parents=True, exist_ok=True)
    (world.scratch / "cannot_reproduce.md").write_text("needs a running PostgreSQL")
    monkeypatch.setenv("FAKE_SCENARIO", "needs_repair")
    (world.repo / "patroni/foo.py").write_text("def half(x):\n    return x / 2\n")
    (world.repo / "tests/test_foo.py").write_text(
        (world.repo / "tests/test_foo.py").read_text() + "\n\ndef test_odd():\n    assert half(5) == 2.5\n"
    )
    (world.scratch / "root_cause.md").write_text(
        "Integer division dropped the fraction here.\nOther places checked: none other use this helper."
    )
    gates, _ = d.measure(world)
    assert gates["G1"]["status"] == "na" and gates["G1"]["basis"] == "reasoned"
    assert d.failed_gates({**gates, "G5": {"status": "pass", "detail": ""}}) == []


def test_helpers():
    assert (
        d.is_test_file("tests/test_x.py")
        and d.is_test_file("pkg/test_y.py")
        and not d.is_test_file("patroni/x.py")
    )
    merged = d.merge_usage([{"totalNanoAiu": 1, "a": {"n": 2}}, {"totalNanoAiu": 3, "a": {"n": 4}}])
    assert merged == {"totalNanoAiu": 4, "a": {"n": 6}}
    assert d.failed_gates({"G1": {"status": "fail"}, "G2": {"status": "pass"}}) == [
        "G1",
        "G3",
        "G5",
        "G6",
        "G7",
        "G8",
        "G9",
    ]


def test_root_cause_gate_needs_a_real_sentence(world):
    world.scratch.mkdir(parents=True, exist_ok=True)
    assert d.gate_root_cause(world)["status"] == "fail"
    (world.scratch / "root_cause.md").write_text("ok")
    assert d.gate_root_cause(world)["status"] == "fail"
    (world.scratch / "root_cause.md").write_text("The slot was dropped before the replica caught up.")
    assert d.gate_root_cause(world)["status"] == "pass"


def test_apply_evidence_and_ready_but_failed(tmp_path):
    ev = {"verdict": {"ready": True, "reason": "all checks passed"}, "scorers": {"repair_rounds": 0},
          "kit_items_loaded": ["companion/engineering.md"], "resolved": None}  # fmt: skip
    (tmp_path / "evidence.json").write_text(json.dumps(ev))
    rec = RunRecord(run_id="r", task_id="t", arm="copilot", model="m")
    factory_run.apply_evidence(rec, tmp_path)
    assert rec.ready is True and rec.kit_items_loaded == ["companion/engineering.md"]
    rec.resolved = False
    factory_run.record_grade(rec, tmp_path)
    assert rec.scorers["ready_but_failed"] is True
    assert json.loads((tmp_path / "evidence.json").read_text())["resolved"] is False
    empty = RunRecord(run_id="r2", task_id="t", arm="copilot", model="m")
    factory_run.apply_evidence(empty, tmp_path / "nope")
    assert empty.ready is False and "no evidence" in empty.ready_reason


def test_kit_commit_requires_a_clean_kit(tmp_path):
    from factory_poc.services import agent_runner

    k = tmp_path / "kit"
    k.mkdir()
    git(k, "init", "-q")
    (k / "INDEX.md").write_text("x")
    git(k, "add", "-A")
    git(k, "commit", "-qm", "v0")
    assert agent_runner.kit_commit(k) == git(k, "rev-parse", "HEAD")
    (k / "INDEX.md").write_text("changed")
    with pytest.raises(RuntimeError, match="uncommitted"):
        agent_runner.kit_commit(k)


def test_textwrap_unused():  # keeps the import list honest for linters
    assert textwrap.dedent(" a") == "a"


def test_driver_matches_the_frozen_hash_in_the_protocol() -> None:
    """The driver is frozen for the measured experiment: editing it needs a new protocol version."""
    import hashlib

    import yaml

    root = Path(__file__).resolve().parents[2]
    proto = yaml.safe_load((root / "experiment" / "protocol.yaml").read_text())
    frozen = proto["factory"]["driver"]
    actual = hashlib.sha256((root / frozen["path"]).read_bytes()).hexdigest()
    assert actual == frozen["sha256"], "driver.py changed: bump protocol_version and update the sha256"


def test_prompts_ask_for_investigation_and_the_reviewer_rejects_open_gaps() -> None:
    """Protocol 0.5: the implementer investigates sibling paths first; the reviewer may not approve a gap."""
    from factory_poc.driver import driver as d

    impl = " ".join(d.implement_prompt("the issue", "/testbed").split())
    assert "list every other place that produces or uses the broken value" in impl
    assert "Read all of its output" in impl and "quick fix is a warning sign" in impl
    # it must not name kit pages by path (kit_items_loaded counts only pages the agent chose to open)
    assert "knowledge/cases.md" not in impl and "companion/engineering.md" not in impl
    rev = d.review_prompt(
        "issue", "diff", {g: {"status": "pass", "detail": ""} for g in ("G1", "G2", "G3")}, "", "", "/testbed"
    )
    assert "set approved to false" in rev and "Approve only when you have no open gap" in rev
    assert "sibling paths" in d.repair_prompt("issue", ["G5"], {"G5": {"detail": "x"}}, "")


def test_sibling_gate_needs_the_other_places_line(world):
    world.scratch.mkdir(parents=True, exist_ok=True)
    (world.scratch / "root_cause.md").write_text("The slot was dropped before the replica caught up.")
    assert d.gate_siblings(world)["status"] == "fail"
    (world.scratch / "root_cause.md").write_text("The slot was dropped early.\nOther places checked: x")
    assert d.gate_siblings(world)["status"] == "fail"  # too short to say anything
    (world.scratch / "root_cause.md").write_text(
        "The slot was dropped early.\n"
        "Other places checked: slots.py cleanup uses the same filter; changed it too."
    )
    assert d.gate_siblings(world)["status"] == "pass"


def test_matched_lessons_go_into_the_prompt_and_an_empty_match_adds_nothing(world):
    (world.out / "relevant").mkdir(parents=True, exist_ok=True)
    page = world.out / "relevant" / "RELEVANT.md"
    page.write_text(
        "# Earlier lessons that match this issue\n\nRead these.\n\n- L001: Trace the loop\n  Check: callers\n"
    )
    text = d.read_lessons(world)
    assert "L001: Trace the loop" in text and "Earlier lessons that match" not in text
    assert "L001: Trace the loop" in d.implement_prompt("issue", "/repo", text)
    page.write_text(
        "# Earlier lessons that match this issue\n\nRead these.\n\nNo earlier lesson matches this issue.\n"
    )
    assert d.read_lessons(world) == "" and "Earlier lessons matched" not in d.implement_prompt(
        "issue", "/repo", ""
    )
    page.unlink()
    assert d.read_lessons(world) == ""


# ---------------------------------------------------------------- protocol 0.7 gates


def _commit_other_user(world: d.Config) -> None:
    """A second module that calls half() and a parallel class that defines its own half(), as new base code."""
    (world.repo / "patroni/bar.py").write_text(
        "from patroni.foo import half\n\n\ndef use(x):\n    return half(x)\n"
    )
    (world.repo / "patroni/baz.py").write_text(
        "class Other:\n    def half(self, x):\n        return x // 2\n"
    )
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "more code")
    world.base_commit = git(world.repo, "rev-parse", "HEAD")
    (world.repo / "patroni/foo.py").write_text("def half(x):\n    return x / 2\n")


def test_other_places_are_found_by_the_harness_and_each_must_be_named(world):
    _commit_other_user(world)
    places = d.other_places(world, d.changed_files(world))
    assert set(places) == {"patroni/bar.py", "patroni/baz.py"}
    assert places["patroni/baz.py"].startswith("defines half")  # a parallel implementation ranks first
    world.scratch.mkdir(parents=True, exist_ok=True)
    rc = world.scratch / "root_cause.md"
    rc.write_text("Integer division.\nOther places checked: nothing else uses it, I looked everywhere.")
    g = d.gate_siblings(world)
    assert g["status"] == "fail" and set(g["missing"]) == {"patroni/bar.py", "patroni/baz.py"}
    rc.write_text(  # bar.py is named, baz.py (a parallel implementation) only by name: not enough
        "Integer division.\nOther places checked: bar.py `return half(x)` only passes the value on, no change needed.\nbaz.py: fine\n"
    )
    g = d.gate_siblings(world)
    assert g["status"] == "fail" and g["thin"] == ["patroni/baz.py"] and "DEFAULT" not in g["detail"]
    assert "same change" in g["detail"]
    rc.write_text(
        "Integer division.\nOther places checked: bar.py `return half(x)` only passes the value on, no change needed.\n"
        "baz.py: `return x // 2` in Other.half() is only reached with ints from the scheduler, so the truncation is already right there.\n"
    )
    g = d.gate_siblings(world)
    assert g["status"] == "pass"
    rc.write_text(  # the same decisions without any quoted code are a claim, not evidence
        "Integer division.\nOther places checked: bar.py only calls half(), no change needed.\n"
        "baz.py: Other.half() is only reached with ints from the scheduler, so the truncation is already right there.\n"
    )
    g = d.gate_siblings(world)
    assert g["status"] == "fail" and set(g["unquoted"]) == {"patroni/bar.py", "patroni/baz.py"}
    rc.write_text(  # a quote that is not in the file does not count
        "Integer division.\nOther places checked: bar.py `return something_else(x)` no change needed.\n"
        "baz.py: `return x // 2` in Other.half() is only reached with ints from the scheduler, so already right.\n"
    )
    assert d.gate_siblings(world)["unquoted"] == ["patroni/bar.py"]


def test_original_versions_of_edited_existing_tests_must_still_pass_or_be_named(world):
    world.scratch.mkdir(parents=True, exist_ok=True)
    (world.repo / "patroni/foo.py").write_text(
        "def half(x):\n    return x / 3\n"
    )  # breaks the old expectation
    (world.repo / "tests/test_foo.py").write_text(  # ... and the agent rewrites the old test to agree
        "from patroni.foo import half\n\n\ndef test_half():\n    assert half(6) == 2\n"
    )
    g = d.gate_existing_tests(world)
    assert g["status"] == "fail" and any("test_half" in t for t in g["failing"])
    (world.scratch / "root_cause.md").write_text(
        "x\nExisting tests changed: test_half: the old expectation was wrong."
    )
    assert d.gate_existing_tests(world)["status"] == "pass"  # no issue text on disk: nothing to quote from
    (world.out / "problem_statement.txt").write_text(
        "half() truncates:  it should be true division, not floor."
    )
    g = d.gate_existing_tests(world)
    assert g["status"] == "fail" and "quote in double quotes" in g["detail"]
    (world.scratch / "root_cause.md").write_text(
        'x\nExisting tests changed: test_half: the issue says "it should be true division" for half().'
    )
    assert d.gate_existing_tests(world)["status"] == "pass"
    (world.scratch / "root_cause.md").write_text(
        'x\nExisting tests changed: test_half: the issue says "something it never said at all".'
    )
    assert d.gate_existing_tests(world)["status"] == "fail"
    (world.repo / "patroni/foo.py").write_text(
        "def half(x):\n    return x / 2\n"
    )  # fixing the source passes outright
    (world.scratch / "root_cause.md").write_text("nothing named")
    assert d.gate_existing_tests(world)["status"] == "pass"


def test_no_edited_existing_test_means_the_existing_tests_gate_passes(world):
    (world.repo / "patroni/foo.py").write_text("def half(x):\n    return x / 2\n")
    assert d.gate_existing_tests(world)["status"] == "pass"


def test_independent_tests_that_fail_after_the_fix_block_unless_rejected_with_a_reason(world, monkeypatch):
    run(world, "indep_fail", monkeypatch)  # the independent test wants half(5) == 3: kept, and still failing
    g = d.gate_independent(world)
    assert g["status"] == "fail" and "test_half_fraction" in g["detail"]
    (world.scratch / "root_cause.md").write_text(
        "x\nIndependent tests rejected: test_half_fraction: 5 / 2 is 2.5, the test is wrong."
    )
    assert d.gate_independent(world)["status"] == "pass"


def test_reviewer_approval_needs_every_checklist_answer_true(world):
    world.scratch.mkdir(parents=True, exist_ok=True)
    review = world.scratch / "review.json"
    checks = dict.fromkeys(d.CHECKLIST, True)
    review.write_text(json.dumps({"approved": True, "checks": checks, "reasons": ["fine"]}))
    assert d.gate_review(world)["status"] == "pass"
    review.write_text(
        json.dumps({"approved": True, "checks": {**checks, "right_layer": False}, "reasons": ["fine"]})
    )
    g = d.gate_review(world)
    assert g["status"] == "fail" and "right_layer" in g["detail"]
    review.write_text(json.dumps({"approved": True, "reasons": ["fine"]}))  # no checklist: not a yes
    assert d.gate_review(world)["status"] == "fail"


def test_reviewer_severities_decide_approval(world):
    world.scratch.mkdir(parents=True, exist_ok=True)
    review = world.scratch / "review.json"
    checks = dict.fromkeys(d.CHECKLIST, True)
    base = {"approved": True, "checks": checks, "reasons": ["fine"]}
    nit = {"severity": "nit", "file": "a.py", "line": 3, "problem": "name", "fix": "rename"}
    review.write_text(json.dumps({**base, "findings": [nit]}))
    assert d.gate_review(world)["status"] == "pass"  # suggestions and nits never block
    bad = {"severity": "Important", "file": "a.py", "line": 9, "problem": "caller missed", "fix": "update it"}
    review.write_text(json.dumps({**base, "findings": [nit, bad]}))
    g = d.gate_review(world)
    assert g["status"] == "fail" and not g["approved"]
    assert "caller missed" in g["detail"] and "withdrawn" in g["detail"]
    review.write_text(json.dumps({**base, "unexamined": ["security"]}))
    g = d.gate_review(world)
    assert g["status"] == "pass" and "not examined by the reviewer: security" in g["detail"]


def test_prompts_follow_the_warp_layout() -> None:
    impl = d.implement_prompt("issue", "/testbed")
    heads = [
        h
        for h in ("## Outcome", "## Skills", "## Procedure", "## Outputs", "## Honesty", "## Boundaries")
        if h in impl
    ]
    assert heads == ["## Outcome", "## Skills", "## Procedure", "## Outputs", "## Honesty", "## Boundaries"]
    assert [impl.index(h) for h in heads] == sorted(impl.index(h) for h in heads)  # in that order
    assert "/kit/skills/" not in impl  # skills are found through INDEX.md, never by a written path
    rev = " ".join(d.review_prompt("i", "d", {}, "", "", "/r").split())
    assert "someone you do not trust" in rev and "claims" in rev and "## Outputs" in rev


def test_review_prompt_asks_for_findings_and_names_the_skill() -> None:
    p = " ".join(d.review_prompt("i", "", {}, "", "", "/r").split())
    assert "code-quality/SKILL.md" in p and '"findings"' in p and "unexamined" in p


def test_new_prompts_name_the_harness_checks_and_the_checklist() -> None:
    impl = " ".join(d.implement_prompt("issue", "/testbed", "", indep=True).split())
    assert "Existing tests changed:" in impl and "ORIGINAL versions" in impl
    assert "/out/scratch/indep_valid/" in impl and "Independent tests rejected:" in impl
    assert "indep_valid" not in d.implement_prompt("issue", "/testbed")
    author = " ".join(d.tests_prompt("issue", "/testbed").split())
    assert "DEFAULTS to needing the same change" in impl and "every other item in it" in impl
    assert "do NOT modify any file under /testbed" in author and "from the issue text alone" in author
    review = " ".join(d.review_prompt("i", "d", {}, "", "", "/testbed").split())
    for item in d.CHECKLIST:
        assert item in review


def test_pytest_failures_ignore_log_lines_that_start_with_error():
    out = (
        "ERROR    patroni.postgresql.slots:slots.py:553 something logged\n"
        "ERROR tests/test_a.py - ImportError: no module\n"
        "FAILED tests/test_b.py::TestB::test_c[x-1] - AssertionError\n"
    )
    assert d.pytest_failures(out) == ["tests/test_a.py", "tests/test_b.py::TestB::test_c[x-1]"]
    assert d.short_name("tests/test_b.py::TestB::test_c[x-1]") == "test_c"
    assert d.short_name("tests/test_a.py") == "test_a.py"


def test_co_changed_files_come_from_history_and_join_the_other_places_check(world):
    """Files that changed in the same past commits as the changed file (2+ times) must be named in G7."""
    for i in range(2):
        (world.repo / "patroni/foo.py").write_text(f"def half(x):\n    return x // 2  # v{i}\n")
        (world.repo / "patroni/qux.py").write_text(f"VERSION = {i}\n")
        git(world.repo, "add", "-A")
        git(world.repo, "commit", "-qm", f"c{i}")
    world.base_commit = git(world.repo, "rev-parse", "HEAD")
    assert "patroni/qux.py" in d.co_changed(world, ["patroni/foo.py"])
    assert "patroni/__init__.py" not in d.co_changed(world, ["patroni/foo.py"])  # only one shared commit
    (world.repo / "patroni/foo.py").write_text("def half(x):\n    return x / 2\n")
    rc = world.scratch / "root_cause.md"
    rc.parent.mkdir(parents=True, exist_ok=True)
    rc.write_text("Integer division.\nOther places checked: no other callers.\n")
    g = d.gate_siblings(world)
    assert g["status"] == "fail" and "patroni/qux.py" in g["missing"] and "same commit" in g["detail"]
    rc.write_text(
        "Integer division.\nOther places checked: qux.py only holds `VERSION = 1`, a number, no change.\n"
    )
    assert d.gate_siblings(world)["status"] == "pass"


def test_plan_prompt_and_pinned_repair():
    plan = d.plan_prompt("issue text", "/testbed")
    assert plan.startswith("PLAN TASK") and "do NOT edit" in plan and "git log --full-diff" in plan
    impl = d.implement_prompt("issue", "/testbed", plan="Fix it in loader.py")
    assert "Fix it in loader.py" in impl and "Plan changed:" in impl
    rep = d.repair_prompt("issue", ["G9", "G5", "G3"], {g: {"detail": g + " detail"} for g in ("G3", "G5", "G9")}, "",
                          ["right_layer"])  # fmt: skip
    assert "KEEP it" in rep and "right_layer" in rep
    assert rep.index("1. G3") < rep.index("2. G5") < rep.index("3. G9")
    assert "earlier review already agreed on: right_layer" in d.review_prompt(
        "i", "", {}, "", "", "/r", ["right_layer"]
    )
    assert "G9" in d.BLOCKING  # G9 blocks
    again = d.repair_prompt("issue", ["G1"], {"G1": {"detail": "x"}}, "", ["right_layer"], ["G1"])
    assert "DIFFERENT place" in again and "KEEP it" not in again
    assert "DIFFERENT place" not in rep


def test_planner_is_sent_to_the_kit_and_gets_the_matched_lessons():
    plan = d.plan_prompt("issue", "/testbed")
    assert "FIRST read /kit/INDEX.md" in plan and "BEFORE you choose where the fix goes" in plan
    assert "Earlier lessons matched" not in plan
    with_lessons = d.plan_prompt("issue", "/testbed", "- L001: Trace the loop")
    assert "Earlier lessons matched to this issue" in with_lessons and "L001: Trace the loop" in with_lessons
    assert with_lessons.index("L001") < with_lessons.index("The issue:")
    assert (
        "If the issue itself\n   names a function" in plan and "choose another place only with a fact" in plan
    )
    assert (
        "copy their\n   level, message style and exception types" in plan
        and "Name no new public function" in plan
    )
    impl = d.implement_prompt("issue", "/testbed")
    assert "neighbouring code's conventions" in impl


def test_plan_is_binding_and_existing_tests_that_encode_the_bug_may_change():
    plan = d.plan_prompt("issue", "/testbed")
    assert "ENTRY POINT" in plan and "ENCODE THE BUG" in plan and "is not a trace" in plan
    impl = d.implement_prompt("issue", "/testbed", plan="Fix it in ha.py")
    assert "is NOT a\nreason to deviate" in impl and "MUST be updated" in impl and "entry point" in impl
    rev = d.review_prompt("i", "", {}, "", "", "/r", None, "Fix it in ha.py")
    assert "## Plan written before the fix\nFix it in ha.py" in rev and "Plan changed:" in rev


def test_verdict_tiers():
    assert d.verdict_tier(True, False, 0) == "held_back" and d.verdict_tier(True, True, 2) == "held_back"
    assert d.verdict_tier(False, True, 0) == "off_plan" and d.verdict_tier(False, True, 2) == "off_plan"
    assert d.verdict_tier(False, False, 1) == "after_repair"
    assert d.verdict_tier(False, False, 0) == "first_pass"
    assert d.PLAN_CHANGED_RE.search("Root cause: x.\nPlan changed: did not touch ha.py because ...")
    assert not d.PLAN_CHANGED_RE.search("We followed the plan, no plan changed here")


def test_independent_tests_are_switched_on_by_the_harness_and_can_be_turned_off(monkeypatch):
    from factory_poc.config import Settings
    from factory_poc.services import agent_runner

    on = Settings()
    assert on.factory_independent_tests and agent_runner.driver_limits(on)["DRIVER_INDEP_TESTS"] == "1"
    off = Settings(factory_independent_tests=False)
    assert agent_runner.driver_limits(off)["DRIVER_INDEP_TESTS"] == "0"
    assert agent_runner.driver_limits(on)["DRIVER_MAX_REPAIRS"] == "2"
    monkeypatch.setenv("DRIVER_BASE_COMMIT", "abc")
    for key, value in agent_runner.driver_limits(on).items():
        monkeypatch.setenv(key, value)
    assert d.Config.from_env().indep_tests is True  # the driver reads exactly what the harness sets
