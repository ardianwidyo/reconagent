# Demo runbook

For the operator of the public demo, from deployment until the end of judging (8 January 2027).
Commands run from the repository root with a filled-in `.env`.

## Check the demo

```bash
uv run recon health        # exit 1 and a FAIL line name the broken component
gh run list --workflow keepalive.yml --limit 10
```

| Failing check | Do this |
| --- | --- |
| `config` | Add the named variables (Space settings, GitHub secrets or `.env`) |
| `postgres` | Open the Neon console; the project may be suspended or the password rotated |
| `stg_pos_transactions`, `fact_sales_daily` | Reload the data (below) |
| `demo_lock` | `uv run recon demo unlock` |
| Space not healthy | Restart it from the Space page, or redeploy (below) |

## Reload data (BigQuery sandbox tables expire after 60 days)

```bash
uv run recon data generate --seed 42 --force
uv run recon demo reset
```

If a table is gone rather than empty, run `uv run recon db init` first.

## The demo is stuck or in a bad state

- **Reset demo** on the page, or `uv run recon demo reset`, reloads clean data.
- Reset refuses while another operation holds the lock. Wait for the time it names, or use
  `uv run recon demo unlock` when you know that worker is gone. Never unlock a running execution.
- A run left in `running`, `approved` or `executing` is closed automatically after the run time
  limit plus the lock lifetime.

## Gemini quota is exhausted

Runs end as `failed` with a quota message. Visitors can still use **Putar ulang run tersimpan**,
which calls no service. The free-tier quota resets daily; do not run `make bench` against the
same key while judges are active.

## Redeploy the Space

GitHub → Actions → `deploy-space` → Run workflow. It needs the `HF_TOKEN` secret and the
`HF_SPACE_ID` variable. Application secrets (`RECON_*`) are set in the Space settings, not in
GitHub. The keepalive workflow additionally needs the `DEMO_URL` variable and its own copy of
the secrets listed in `.github/workflows/keepalive.yml`.
Those are read-only: never give that job the writer credentials or the model key.

## Demo limits

| Limit | Default | Variable |
|---|---|---|
| Runs per hour | 6 | `RECON_DEMO_RUNS_PER_HOUR` |
| Runs per 24 hours | 30 | `RECON_DEMO_RUNS_PER_DAY` |
| Inject plus reset per hour | 12 | `RECON_DEMO_LOADS_PER_HOUR` |

The load limit is stored in `recon.demo_event`. Run `recon db init` once before the first
deploy so that table and the reader grant on `recon.demo_lock` exist. The command line
(`recon data load`) is not limited, so it is the way to restore data during a lockout.

## Rotate the GitHub token

1. Create a fine-grained token for this repository only, with **Issues: read and write**.
2. Replace `RECON_GITHUB_TOKEN` in the Space settings and in `.env`.
3. Revoke the old token. Check with `uv run recon run report <run_id>` on a finished run.

## Running the benchmark

`make bench` overwrites the source and warehouse data with its own scenarios, and it does not
take the demo lock. Run it before the demo is public, or when nobody is using it, then reload:

```bash
make bench
uv run recon data generate --seed 42 --force
uv run recon demo reset
```

`--resume` skips every scenario already in `bench/results.json`, including ones that failed
because a quota ran out. Check `failed_or_errored` before publishing the numbers.

## Flow time (SC-001)

| Date | Full flow without login (target < 3 minutes) |
| --- | --- |
| | |
