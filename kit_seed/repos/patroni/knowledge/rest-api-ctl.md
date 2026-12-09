# knowledge.rest-api-ctl

- REST API: `patroni/api.py`, `RestApiHandler` with `do_GET_*`, `do_POST_*`, `do_PATCH_*`, `do_PUT_*`
  methods. Health endpoints (`/primary`, `/replica`, `/health`, `/read-only`, ...) answer with HTTP status
  codes that load balancers use; responses for `/patroni` are JSON with member state.
- `RestApiServer` handles TLS, auth and the allowed-hosts list. Tests: `tests/test_api.py`.
- patronictl: `patroni/ctl.py`, click commands (`list`, `switchover`, `failover`, `edit-config`, `reinit`,
  `restart`, `history`, ...). Output formatting helpers (`print_output`, tables) are shared; output
  format is user visible and covered by `tests/test_ctl.py`.
Docs: `docs/rest_api.rst`, `docs/patronictl.rst`.
