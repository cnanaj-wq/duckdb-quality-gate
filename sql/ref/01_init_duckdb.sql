-- Local DuckDB database: reference data, bronze and silver layers, gate results
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;

CREATE OR REPLACE TABLE ref.stores AS
SELECT * FROM read_csv('{reference}/stores.csv', header = true);

CREATE TABLE IF NOT EXISTS bronze.sales_lines (
    business_date DATE, transaction_id VARCHAR, line_no VARCHAR, store_id VARCHAR,
    sold_at VARCHAR, product_id VARCHAR, quantity VARCHAR, unit_price VARCHAR,
    line_amount VARCHAR, currency VARCHAR, payment_method VARCHAR,
    source_file VARCHAR, loaded_at TIMESTAMP);

CREATE TABLE IF NOT EXISTS bronze.store_controls (
    business_date DATE, store_id VARCHAR, row_count VARCHAR, total_amount VARCHAR,
    currency VARCHAR, source_file VARCHAR, loaded_at TIMESTAMP);

CREATE TABLE IF NOT EXISTS bronze.landed_files (
    business_date DATE, kind VARCHAR, file VARCHAR, store_id VARCHAR, listed_at TIMESTAMP);

CREATE TABLE IF NOT EXISTS silver.sales_lines (
    business_date DATE, transaction_id VARCHAR, line_no INTEGER, store_id VARCHAR,
    sold_at TIMESTAMP, product_id VARCHAR, quantity INTEGER, unit_price DECIMAL(18,2),
    line_amount DECIMAL(18,2), currency VARCHAR, payment_method VARCHAR, source_file VARCHAR);

CREATE TABLE IF NOT EXISTS silver.rejected_lines (
    business_date DATE, transaction_id VARCHAR, line_no VARCHAR, store_id VARCHAR,
    reason VARCHAR, source_file VARCHAR);

CREATE TABLE IF NOT EXISTS silver.store_controls (
    business_date DATE, store_id VARCHAR, row_count INTEGER,
    total_amount DECIMAL(18,2), currency VARCHAR);
