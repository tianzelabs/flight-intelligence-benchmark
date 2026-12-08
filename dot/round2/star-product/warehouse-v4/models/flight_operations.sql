-- Grain: one row per scheduled flight operation (reporting universe).
-- Foreign keys and additive measures only; no descriptive text.
SELECT
    operation_key,
    date_key,
    CAST(strptime(CAST(date_key AS VARCHAR), '%Y%m%d') AS DATE) AS flight_date,
    carrier_key,
    origin_airport_key,
    destination_airport_key,
    scheduled_departure_block_key,
    scheduled_arrival_block_key,
    disruption_key,
    flight_number,
    scheduled_flights,
    arr_on_time,
    dep_on_time,
    arr_delayed_15,
    cancelled,
    diverted,
    arr_delay_minutes,
    dep_delay_minutes,
    carrier_delay_minutes,
    weather_delay_minutes,
    nas_delay_minutes,
    security_delay_minutes,
    late_aircraft_delay_minutes,
    distance_miles
FROM star.analytics.fct_flight_operations
