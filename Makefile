test:
	uv run pytest

lint:
	uv run ruff check .

gate:
	uv run recon gate --seeds 42,43,44,45,46 --out bench/gate-results.json
