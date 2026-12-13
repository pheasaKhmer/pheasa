.PHONY: check lint typecheck format test validate bench

check: lint typecheck test validate bench

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run pyright

format:
	uv run ruff format .
	uv run ruff check --fix .

test:
	uv run pytest

validate:
	uv run python scripts/check_attribution.py
	uv run python scripts/validate_manifest.py
	uv run python scripts/validate_items.py
	uv run python scripts/validate_golden.py
	uv run python scripts/render_landscape.py --check
	uv run python scripts/lock_tasks.py --check
	uv run python scripts/export_rust_fixtures.py --check

bench:
	uv run python scripts/bench_throughput.py --check
