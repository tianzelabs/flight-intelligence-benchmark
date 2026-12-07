-- Grain: one row per delayed flight operation x attributed cause.
-- equivalent_flights is the report's proportional allocation: a flight's five
-- cause rows sum to 1. Zero-minute causes are absent by construction.
SELECT
    e.operation_key,
    e.date_key,
    CAST(strptime(CAST(e.date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    e.carrier_key,
    e.origin_airport_key,
    e.destination_airport_key,
    e.cause_key,
    c.cause_code,
    c.cause_name,
    e.flight_number,
    e.delay_minutes,
    e.equivalent_flights
FROM star.analytics.fct_delay_equivalents e
JOIN star.analytics.dim_delay_cause c USING (cause_key)
