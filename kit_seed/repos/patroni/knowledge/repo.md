# knowledge.repo: this repository (Patroni)

- Python package `patroni/`; entry points `patroni.py`, `patronictl.py`. Supports old Pythons (3.6+), so no
  walrus operators, no `match`, no new typing syntax in source; keep type comments/`typing` forms the file already uses.
- Style is flake8 (see `tox.ini`/`setup.cfg`), line length 120.
- Unit tests are plain pytest in `tests/`, with heavy use of `unittest.mock.patch`.
- Configuration keys are documented in `docs/` and validated in `patroni/validator.py`.
- Do not change public REST/patronictl output formats or log message text unless the issue asks.
- DCS backends (`patroni/dcs/*`) share the interface in `patroni/dcs/__init__.py`; changing the interface
  means touching every backend and `tests/test_<backend>.py`.
