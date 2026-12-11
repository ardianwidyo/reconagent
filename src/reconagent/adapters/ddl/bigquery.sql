CREATE TABLE IF NOT EXISTS `{dataset}.dim_outlet_map` (
    pos_outlet_code STRING NOT NULL,
    outlet_code STRING NOT NULL
);
CREATE TABLE IF NOT EXISTS `{dataset}.stg_pos_transactions` (
    transaction_id STRING,
    outlet_code STRING,
    pos_outlet_code STRING,
    product_code STRING,
    txn_ts TIMESTAMP,
    liters NUMERIC,
    price_per_liter NUMERIC,
    amount NUMERIC,
    batch_id STRING,
    business_date DATE,
    load_date DATE,
    scenario_id STRING
);
CREATE TABLE IF NOT EXISTS `{dataset}.load_meta` (
    scenario_id STRING,
    source_checksum STRING,
    loaded_at TIMESTAMP
);
