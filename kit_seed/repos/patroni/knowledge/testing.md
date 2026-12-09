# knowledge.testing

- Run one file: `pytest tests/test_ha.py -p no:cacheprovider -q`. One test: add `-k name`.
- Whole unit suite: `pytest tests patroni --doctest-modules -p no:cacheprovider -q`. Docstring examples in
  `patroni/` are doctested too, so a changed docstring can break a test.
- Lint: `flake8 patroni tests setup.py`.
- Tests mock PostgreSQL and the DCS: look for `MockPostgresql`, `MockPatroni`, `get_cluster_*` helpers at the
  top of `tests/test_ha.py`, and `tests/__init__.py` (`BaseTestPostgresql`, `MockCursor`, `MockConnect`).
  Reuse them instead of building new fakes.
- Many tests use `@patch` decorators stacked; the bottom decorator is the first argument.
- A timing-looking failure (`sleep`, `Thread`) in `test_ha.py` or `test_postgresql.py` is often a missing
  patch of `time.sleep`; add the patch rather than a real delay.
- `features/*.feature` (behave) need Docker, PostgreSQL and a DCS. They are not part of the unit run.
