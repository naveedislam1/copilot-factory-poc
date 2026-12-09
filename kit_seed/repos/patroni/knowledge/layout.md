# knowledge.layout

- `patroni/ha.py`: the HA state machine (`Ha`), the main loop `run_cycle` / `_run_cycle`.
- `patroni/__init__.py`: the `Patroni` object that wires config, DCS, Postgres, API, watchdog together.
- `patroni/postgresql/`: PostgreSQL control. `__init__.py` (`Postgresql`: start/stop/promote/queries),
  `config.py` (writes postgresql.conf/pg_hba/recovery settings), `bootstrap.py` (initdb, replica bootstrap),
  `rewind.py` (pg_rewind), `slots.py` (replication slots), `sync.py` (synchronous replication),
  `validator.py` (Postgres parameter validation), `postmaster.py`, `connection.py`, `misc.py`, `mpp/` (Citus).
- `patroni/dcs/`: distributed config store backends: etcd, etcd3, consul, zookeeper, kubernetes, raft, exhibitor.
  `dcs/__init__.py` has `AbstractDCS`, `Cluster`, `Member`, `Leader`, `SyncState`, `Failover`, `Status`.
- `patroni/api.py`: REST API server and handlers. `patroni/ctl.py`: patronictl commands.
- `patroni/config.py`: config loading, dynamic config from DCS, `patroni/global_config.py`: cluster-wide settings view.
- `patroni/validator.py`: schema for Patroni's YAML config. `patroni/utils.py`, `collections.py`: helpers.
- `patroni/watchdog/`, `patroni/quorum.py`, `patroni/log.py`, `patroni/daemon.py`, `patroni/request.py`.
- `tests/test_*.py` mirror modules by name. `features/` holds behave scenarios (need real Postgres + DCS).
- `docs/*.rst` is the user documentation.
