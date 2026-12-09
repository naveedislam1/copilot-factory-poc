# knowledge.slots

- Code: `patroni/postgresql/slots.py`, class `SlotsHandler`; `SlotsAdvanceThread` advances logical slots on
  replicas in a background thread.
- Patroni creates one physical slot per other member (names derived from member names) on the primary, so WAL
  is kept for replicas. Extra "permanent" slots come from the `slots` section of the dynamic config.
- Logical permanent slots are copied to replicas and advanced there so they survive failover; the primary's
  `catalog_xmin` must be handled before a logical slot on a replica is made ready.
- `sync_replication_slots` is called from the HA loop; slots that are not expected are dropped unless ignored
  (`ignore_replication_slot` and the `ignore_slots` setting).
- Slot queries are version dependent (`pg_replication_slots_query`); behavior differs by PostgreSQL version.
- Tests: `tests/test_slots.py`, plus slot parts of `tests/test_ha.py`.
Docs: `docs/dynamic_configuration.rst` (slots), `docs/faq.rst`.
