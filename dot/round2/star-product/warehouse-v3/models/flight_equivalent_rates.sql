-- Metric-layer bridge, not a star view: one row per operating flight carrying
-- the five allocated equivalent measures beside the scheduled denominator, so
-- MetricFlow can express "equivalent percent of scheduled operations"
-- (Q12, Q13, Q15) as a ratio metric inside one semantic model.
SELECT
    f.operation_key,
    f.date_key,
    CAST(strptime(CAST(f.date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    f.carrier_key,
    f.origin_airport_key,
    f.destination_airport_key,
    f.scheduled_flights,
    coalesce(e.carrier_equivalent_flights, 0)       AS carrier_equivalent_flights,
    coalesce(e.weather_equivalent_flights, 0)       AS weather_equivalent_flights,
    coalesce(e.nas_equivalent_flights, 0)           AS nas_equivalent_flights,
    coalesce(e.security_equivalent_flights, 0)      AS security_equivalent_flights,
    coalesce(e.late_aircraft_equivalent_flights, 0) AS late_aircraft_equivalent_flights
FROM star.analytics.fct_flight_operations f
LEFT JOIN (
    SELECT operation_key,
           sum(equivalent_flights) FILTER (WHERE cause_key = 1) AS carrier_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 2) AS weather_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 3) AS nas_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 4) AS security_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 5) AS late_aircraft_equivalent_flights
    FROM star.analytics.fct_delay_equivalents
    GROUP BY 1
) e USING (operation_key)
