test:
	uv run pytest

lint:
	uv run ruff check .

gate:
	uv run recon gate --seeds 42,43,44,45,46 --out bench/gate-results.json

gate-agents:
	uv run recon gate-agents --seeds 42,43,44,45,46 --out bench/phase2-gate-results.json

bench:
	uv run recon bench --seeds 42,43,44,45,46 --out bench/results.json --resume
