-- Marketing-grain metric bridge: one row per marketing operation with the five
-- allocated equivalent measures beside the scheduled denominator and the
-- mainline/partner component.
SELECT
    f.marketing_operation_key,
    f.date_key,
    CAST(strptime(CAST(f.date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    f.network_key,
    f.operating_carrier_key,
    f.origin_airport_key,
    f.destination_airport_key,
    f.component_key,
    f.scheduled_flights,
    coalesce(e.carrier_equivalent_flights, 0)       AS carrier_equivalent_flights,
    coalesce(e.weather_equivalent_flights, 0)       AS weather_equivalent_flights,
    coalesce(e.nas_equivalent_flights, 0)           AS nas_equivalent_flights,
    coalesce(e.security_equivalent_flights, 0)      AS security_equivalent_flights,
    coalesce(e.late_aircraft_equivalent_flights, 0) AS late_aircraft_equivalent_flights
FROM star.analytics.fct_marketing_operations f
LEFT JOIN (
    SELECT marketing_operation_key,
           sum(equivalent_flights) FILTER (WHERE cause_key = 1) AS carrier_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 2) AS weather_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 3) AS nas_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 4) AS security_equivalent_flights,
           sum(equivalent_flights) FILTER (WHERE cause_key = 5) AS late_aircraft_equivalent_flights
    FROM star.analytics.fct_marketing_delay_equivalents
    GROUP BY 1
) e USING (marketing_operation_key)
