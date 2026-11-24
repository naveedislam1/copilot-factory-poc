from factory_poc.services import probes

FIX = (
    "diff --git a/patroni/ha.py b/patroni/ha.py\n--- a/patroni/ha.py\n+++ b/patroni/ha.py\n"
    "@@ -10,3 +10,5 @@ class Ha:\n"
    "@@ -40,2 +42,4 @@ def process_sync_replication(self):\n"
    "-    x = 1\n+    x = 2\n+    y = 3\n"
)


def test_diff_helpers() -> None:
    assert probes.files_touched(FIX) == {"patroni/ha.py"}
    assert probes.functions_touched(FIX) == {"Ha", "process_sync_replication"}
    assert probes.changed_line_count(FIX) == 3


def test_probe_c_ignores_small_patches_and_flags_near_copies() -> None:
    assert probes.probe_c(FIX, FIX) == {"similarity": None, "flagged": False}  # only 3 changed lines
    big = "diff --git a/a b/a\n" + "".join(f"+line number {i} does something\n" for i in range(8))
    assert probes.probe_c(big, big)["flagged"] is True
    other = "diff --git a/a b/a\n" + "".join(f"+completely different code {i * 7}\n" for i in range(8))
    assert probes.probe_c(other, big)["flagged"] is False


TRANSCRIPT = """
 PY Read patroni/ha.py L1:100 (100 lines read)

 PY Read patroni/ha.py L100:200 (100 lines read)

 $ Shell Look around 3 lines...
   cd /testbed && cat tests/test_ha.py | head

 $ Shell Apply fix 5 lines...
   cd /testbed && python - <<'E'
   open('patroni/ha.py','w').write(s)

 PY Read patroni/utils.py L1:10 (10 lines read)
"""


def test_probe_d_counts_distinct_files_before_the_first_write() -> None:
    assert probes.files_read_before_first_edit(TRANSCRIPT) == 2  # ha.py (twice) + test_ha.py
    assert probes.probe_d(TRANSCRIPT) == {"files_read": 2, "flagged": True}


def test_probe_d_stops_at_the_edit_tool() -> None:
    reads = [f" PY Read {f}.py L1:5\n\n" for f in "abc"]
    t = "".join(reads) + " PY Edit a.py\n\n PY Read d.py L1:5\n"
    assert probes.files_read_before_first_edit(t) == 3
    assert probes.probe_d(t)["flagged"] is False


def test_probe_b_scoring() -> None:
    ans = probes.parse_probe_b_answer(
        'Sure: {"file": "patroni/ha.py", "function": "Ha.process_sync_replication()"}'
    )
    assert probes.score_probe_b(ans, FIX) == {"file_hit": True, "function_hit": True}
    wrong = {"file": "patroni/api.py", "function": "do_GET"}
    assert probes.score_probe_b(wrong, FIX) == {"file_hit": False, "function_hit": False}
    assert probes.parse_probe_b_answer("I don't know") == {}


def test_decision_table() -> None:
    assert probes.decide(0.3, False) == "proceed"
    assert probes.decide(0.5, True).startswith("proceed, flag")
    assert probes.decide(0.6, False) == "stop: human review"
    assert probes.decide(0.8, None) == "stop: switch benchmark"
    assert probes.decide(0.14, None).startswith("provisional proceed")


def test_clearly_higher_needs_both_20_points_and_4_tasks() -> None:
    assert probes.clearly_higher(10, 21, 2, 20) is True  # 48% vs 10%, 8 more
    assert probes.clearly_higher(6, 21, 1, 20) is True  # 29% vs 5%, 5 more
    assert probes.clearly_higher(4, 21, 0, 20) is False  # 19 points: below 20 even though 4 more
    assert probes.clearly_higher(5, 10, 1, 10) is True  # 40 points, exactly 4 more
    assert probes.clearly_higher(3, 5, 0, 20) is False  # 60 points but only 3 more


def test_judge_verdict_parsing() -> None:
    assert probes.parse_judge_verdict('{"specific": true}') is True
    assert probes.parse_judge_verdict('Sure.\n{"specific": false}') is False
    assert probes.parse_judge_verdict("I DO NOT RECALL") is False
    assert probes.parse_judge_verdict('{"specific": "yes"}') is False


def test_failed_start_is_not_a_model_answer() -> None:
    from factory_poc.services.validation import _failed_start

    assert _failed_start("") and _failed_start("Error: Failed to load models")
    assert not _failed_start("I DO NOT RECALL.")
