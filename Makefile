CLI = python3 scripts/skills_cli.py

.PHONY: check lint attribution eval audit index test ruff

check: lint attribution eval test ruff

lint:
	$(CLI) lint

attribution:
	$(CLI) attribution --check

eval:
	$(CLI) eval

audit:
	$(CLI) audit

index:
	$(CLI) index

test:
	uv run --group dev pytest -q

ruff:
	uv run --group dev ruff check
