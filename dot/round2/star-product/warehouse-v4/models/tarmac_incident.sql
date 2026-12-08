-- Grain: one row per marketed flight operation whose longest recorded domestic
-- tarmac interval exceeded 180 minutes, at the location of that interval.
SELECT
    marketing_operation_key,
    date_key,
    CAST(strptime(CAST(date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    network_key,
    operating_carrier_key,
    origin_airport_key,
    destination_airport_key,
    tarmac_airport_key,
    tarmac_type_key,
    component_key,
    marketing_flight_number,
    operating_flight_number,
    tarmac_incidents,
    longest_tarmac_minutes
FROM star.analytics.fct_tarmac_incident
