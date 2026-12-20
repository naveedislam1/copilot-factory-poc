---
name: patroni-dcs-backends
description: What to check when a change touches the DCS interface or one DCS backend in Patroni.
---
# skill.patroni-dcs-backends: changing a DCS backend or its interface

Patroni stores cluster state in a shared store (the DCS). The shared interface is in `patroni/dcs/__init__.py`
(`AbstractDCS`, `Cluster`, `Member`, `Leader`, `SyncState`, `Failover`, `Status`). The backends are etcd, etcd3,
consul, zookeeper, kubernetes, raft and exhibitor, each in `patroni/dcs/`.

1. If the issue is about one backend, find the same code path in every other backend and decide for each whether it
   has the same bug. Write the decision down (this is the "Other places checked" line).
2. If you change the interface or a shared class, every backend must still satisfy it, and every
   `tests/test_<backend>.py` must still pass.
3. Run `check.siblings` after your first edit: backends share method names, so it lists the others for you.
4. Timeouts, retries and error types differ between backends. Do not assume one backend's exception type is
   raised by another; read each.
5. Test with the existing fakes in each backend's test file rather than building new ones.
