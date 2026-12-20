---
name: patroni-new-setting
description: What a new or changed Patroni configuration setting needs besides the code that reads it.
---
# skill.patroni-new-setting: adding or changing a setting

Read `knowledge.config` first.

A setting is not finished until all of these are done:
1. The code that reads it, with its default (defaults live in `Config.__DEFAULT_CONFIG`).
2. Validation, so a wrong value is rejected: `patroni/validator.py` for Patroni's own keys, and
   `patroni/postgresql/validator.py` for PostgreSQL parameters.
3. Documentation in `docs/` (see `docs/yaml_configuration.rst`, `docs/dynamic_configuration.rst`).
4. A test of the path the value takes. Decide whether it is a static setting (a file or an environment variable;
   environment variables override file values) or a dynamic one (stored in the DCS, changed with
   `patronictl edit-config` or `PATCH /config`), and test that one.
5. If changing it needs a restart, check that `pending_restart` behaves as before.

Do not rename an existing key or change a default unless the issue asks for it.
