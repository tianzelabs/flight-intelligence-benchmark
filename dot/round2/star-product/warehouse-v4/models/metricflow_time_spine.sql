{{ config(materialized='view') }}
-- MetricFlow time spine. Covers the frozen 24-month window plus a margin.
SELECT CAST(day AS DATE) AS date_day
FROM (
    SELECT unnest(generate_series(DATE '2020-01-01', DATE '2026-12-31', INTERVAL 1 DAY)) AS day
)
