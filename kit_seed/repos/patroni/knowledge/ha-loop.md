# knowledge.ha-loop

Every `loop_wait` seconds `Ha.run_cycle` calls `_run_cycle`, which refreshes cluster state from the DCS and
decides one action, returning a human-readable string (tests assert on these strings).
- Healthy cluster (a leader key exists): `process_healthy_cluster`. The leader refreshes its key (ttl); a
  replica follows the leader and may need `follow()` / rewind / reinit.
- Unhealthy cluster (no leader key): `process_unhealthy_cluster` runs the election. A member that is allowed
  to run for leader (`nofailover` tag false, lag within `maximum_lag_on_failover`, timeline check if enabled,
  and sync-replication constraints) creates the leader key; others wait and follow.
- `is_failover_possible` filters candidates; `demote(mode)` stops or restarts the old primary (modes such as
  `graceful`, `immediate`, `immediate-nolock`, `offline`); promotion happens when the new leader key is held.
- Manual failover/switchover is stored as a `Failover` object in the DCS and handled in the same cycle.
- `Failsafe` mode keeps the primary running if the DCS is unreachable but every member answers the API.
- Pause mode (`global_config.is_paused`) stops automatic actions.
- Synchronous mode: `patroni/postgresql/sync.py` maintains `synchronous_standby_names`; the sync state is in
  the DCS (`SyncState`); with `synchronous_mode_strict` the primary blocks writes rather than go async.
Docs: `docs/replication_modes.rst`, `docs/pause.rst`, `docs/dcs_failsafe_mode.rst`.
