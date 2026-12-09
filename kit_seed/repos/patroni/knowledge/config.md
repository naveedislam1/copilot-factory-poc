# knowledge.config

- Static config: YAML file(s)/environment loaded in `patroni/config.py` (`Config`). Environment variables
  override file values (see `docs/ENVIRONMENT.rst`).
- Dynamic config: stored in the DCS under the cluster config key, edited with `patronictl edit-config` or the
  REST API `PATCH /config`. Defaults live in `Config.__DEFAULT_CONFIG`; `global_config.py` exposes current
  cluster-wide values (pause, synchronous mode, ...).
- Postgres parameters set by Patroni and parameters it refuses to override: `patroni/postgresql/config.py`
  (`CaseInsensitiveDict`, `_RECOVERY_PARAMETERS`, `_CONFIG_WRITER_ID`); validation of values by version in
  `patroni/postgresql/validator.py` and `available_parameters/`.
- Config schema validation (`patroni --validate-config`): `patroni/validator.py`.
- Changing a parameter that needs restart sets `pending_restart`, visible in `patronictl list`.
Docs: `docs/yaml_configuration.rst`, `docs/dynamic_configuration.rst`, `docs/patroni_configuration.rst`.
