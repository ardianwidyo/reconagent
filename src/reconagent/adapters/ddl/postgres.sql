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
