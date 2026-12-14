-- Run by the database owner. Roles recon_writer / recon_reader must already exist.
CREATE SCHEMA IF NOT EXISTS pos;
CREATE SCHEMA IF NOT EXISTS truth;

CREATE TABLE IF NOT EXISTS pos.outlet (
    outlet_code text PRIMARY KEY,
    legacy_code text UNIQUE,
    name text NOT NULL,
    region text NOT NULL
);

CREATE TABLE IF NOT EXISTS pos.product (
    product_code text PRIMARY KEY,
    name text NOT NULL,
    price_per_liter numeric(12,2) NOT NULL CHECK (price_per_liter > 0)
);

CREATE TABLE IF NOT EXISTS pos.pos_transactions (
    transaction_id text PRIMARY KEY,
    outlet_code text NOT NULL REFERENCES pos.outlet (outlet_code),
    pos_outlet_code text NOT NULL,
    product_code text NOT NULL REFERENCES pos.product (product_code),
    txn_ts timestamptz NOT NULL,
    liters numeric(12,3) NOT NULL CHECK (liters BETWEEN 5 AND 60),
    price_per_liter numeric(12,2) NOT NULL,
    amount numeric(16,2) NOT NULL
);
CREATE INDEX IF NOT EXISTS pos_transactions_outlet_ts
    ON pos.pos_transactions (outlet_code, txn_ts);

CREATE TABLE IF NOT EXISTS pos.generation_meta (
    seed integer NOT NULL,
    start_date date NOT NULL,
    days integer NOT NULL,
    row_count integer NOT NULL,
    checksum text NOT NULL,
    generated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS truth.scenario (
    scenario_id text PRIMARY KEY,
    label text NOT NULL,
    seed integer NOT NULL,
    anomaly_seed integer NOT NULL,
    source_checksum text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS truth.scenario_anomaly (
    scenario_id text NOT NULL REFERENCES truth.scenario (scenario_id) ON DELETE CASCADE,
    anomaly_type text NOT NULL CHECK (anomaly_type IN (
        'duplicate', 'timezone_shift', 'late_arrival',
        'failed_batch', 'outlet_mapping', 'rounding')),
    affected_outlets text[] NOT NULL,
    affected_dates date[] NOT NULL,
    expected_liters_delta numeric(18,3) NOT NULL,
    expected_amount_delta numeric(18,2) NOT NULL,
    details jsonb NOT NULL,
    PRIMARY KEY (scenario_id, anomaly_type)
);

GRANT USAGE ON SCHEMA pos TO recon_writer, recon_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA pos TO recon_reader;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA pos TO recon_writer;
-- Ground truth is hidden from the reader role used by Profiler and Diff.
GRANT USAGE ON SCHEMA truth TO recon_writer;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA truth TO recon_writer;

-- Defence in depth for the read role (the application guard is not the only barrier).
ALTER ROLE recon_reader SET default_transaction_read_only = on;
ALTER ROLE recon_reader SET statement_timeout = '60s';
DO $$ BEGIN
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END $$;

-- Phase 2 orchestrator run state (written only by parameterized orchestrator code, never LLM SQL).
CREATE SCHEMA IF NOT EXISTS recon;

CREATE TABLE IF NOT EXISTS recon.runs (
    run_id text PRIMARY KEY,
    start_date date NOT NULL,
    end_date date NOT NULL,
    scenario_id text,
    status text NOT NULL CHECK (status IN (
        'running', 'clean', 'awaiting_approval',
        'needs_manual_investigation', 'budget_exceeded', 'failed'
    )),
    verifier_retries integer NOT NULL DEFAULT 0,
    budget_config jsonb NOT NULL,
    budget_usage jsonb NOT NULL,
    trace_id text,
    trace_url text,
    state_snapshot jsonb NOT NULL,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS recon.steps (
    run_id text NOT NULL REFERENCES recon.runs (run_id) ON DELETE CASCADE,
    step_name text NOT NULL CHECK (step_name IN (
        'profiler_diff', 'root_cause', 'fix_proposer', 'verifier'
    )),
    attempt integer NOT NULL CHECK (attempt >= 1),
    status text NOT NULL CHECK (status IN (
        'pending', 'running', 'completed', 'failed', 'retrying'
    )),
    model_used text,
    fallback_used boolean NOT NULL DEFAULT false,
    llm_calls integer NOT NULL DEFAULT 0,
    total_tokens integer NOT NULL DEFAULT 0,
    duration_ms integer NOT NULL DEFAULT 0,
    error_message text,
    output_json jsonb,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (run_id, step_name, attempt)
);

CREATE TABLE IF NOT EXISTS recon.findings (
    run_id text PRIMARY KEY REFERENCES recon.runs (run_id) ON DELETE CASCADE,
    primary_cause text NOT NULL,
    confidence numeric(4,3) NOT NULL,
    finding_json jsonb NOT NULL,
    fix_proposal_json jsonb,
    verdict_json jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Phase 3: demo UI, approval and execution (re-runnable on an existing Phase 2 database).
ALTER TABLE recon.runs ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'cli';
ALTER TABLE recon.runs DROP CONSTRAINT IF EXISTS runs_origin_check;
ALTER TABLE recon.runs ADD CONSTRAINT runs_origin_check CHECK (origin IN ('cli', 'demo', 'bench'));
ALTER TABLE recon.runs DROP CONSTRAINT IF EXISTS runs_status_check;
ALTER TABLE recon.runs ADD CONSTRAINT runs_status_check CHECK (status IN (
    'running', 'clean', 'awaiting_approval', 'needs_manual_investigation', 'budget_exceeded',
    'failed', 'rejected', 'approved', 'executing', 'resolved', 'unresolved', 'execution_failed'
));
ALTER TABLE recon.steps DROP CONSTRAINT IF EXISTS steps_step_name_check;
ALTER TABLE recon.steps ADD CONSTRAINT steps_step_name_check CHECK (step_name IN (
    'profiler_diff', 'root_cause', 'fix_proposer', 'verifier',
    'approval', 'executor', 'rereconcile', 'reporter'
));
CREATE INDEX IF NOT EXISTS runs_origin_created ON recon.runs (origin, created_at);

-- One row: the demo allows one state-changing operation at a time.
CREATE TABLE IF NOT EXISTS recon.demo_lock (
    id smallint PRIMARY KEY CHECK (id = 1),
    holder text,
    operation text CHECK (operation IN ('inject', 'run', 'execute', 'reset')),
    run_id text,
    acquired_at timestamptz,
    expires_at timestamptz
);
INSERT INTO recon.demo_lock (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Accepted data loads, so inject and reset can be rate limited across restarts.
CREATE TABLE IF NOT EXISTS recon.demo_event (
    operation text NOT NULL CHECK (operation IN ('inject', 'reset')),
    at timestamptz NOT NULL
);

GRANT USAGE ON SCHEMA recon TO recon_writer, recon_reader;
GRANT SELECT ON recon.demo_lock TO recon_reader;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA recon TO recon_writer;
