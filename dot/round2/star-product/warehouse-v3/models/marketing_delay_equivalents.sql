-- Marketing-grain sibling of delay_equivalents.
SELECT
    e.marketing_operation_key,
    e.date_key,
    CAST(strptime(CAST(e.date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    e.network_key,
    e.operating_carrier_key,
    e.origin_airport_key,
    e.destination_airport_key,
    e.component_key,
    e.cause_key,
    c.cause_code,
    c.cause_name,
    e.marketing_flight_number,
    e.delay_minutes,
    e.equivalent_flights
FROM star.analytics.fct_marketing_delay_equivalents e
JOIN star.analytics.dim_delay_cause c USING (cause_key)
