PY=.venv/bin/python
.PHONY: lint test serve
lint:
	.venv/bin/ruff check src tests && .venv/bin/ruff format --check src tests
test:
	.venv/bin/pytest -q
serve:
	.venv/bin/poc serve
