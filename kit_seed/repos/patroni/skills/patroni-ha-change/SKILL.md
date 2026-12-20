---
name: patroni-ha-change
description: What to check when you change the HA loop, leader election, failover, pause or synchronous mode in Patroni.
---
# skill.patroni-ha-change: changing the HA loop

Read `knowledge.ha-loop` first. Where it and the code disagree, trust the code.

1. Find the branch. Every cycle (`Ha.run_cycle` / `_run_cycle`) takes one path: a healthy cluster
   (`process_healthy_cluster`) or an unhealthy one (`process_unhealthy_cluster`, the election). Say in one sentence
   which path the issue is in.
2. List the other modes that can reach the same code, and decide for each whether your change must apply there too:
   pause mode, failsafe mode, synchronous mode (and `synchronous_mode_strict`), a manual failover or switchover
   (a `Failover` object in the DCS), and each `demote` mode.
3. The cycle returns a human-readable string, and the tests assert on those strings. Do not change a returned
   string unless the issue asks for it; if it does, change every test that asserts it.
4. Test through the outermost step the issue describes (usually `run_cycle` or `_run_cycle`), with the mocks at the
   top of `tests/test_ha.py` (`MockPostgresql`, `MockPatroni`, the `get_cluster_*` helpers). Reuse them.
5. A fix that is right for the leader but not for a replica (or the reverse) is half a fix: check both roles.
