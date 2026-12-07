{{ config(materialized='view') }}
select source_row, flight_date, carrier_id, origin_id, dest_id, cancelled, diverted,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 1) = 0) as on_time,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 0) = 1) as delayed,
       arrival_delay, dep_del15, departure_delay, distance_miles, carrier_delay,
       weather_delay, nas_delay, security_delay, late_aircraft_delay,
       scheduled_departure, scheduled_arrival, departure_block, arrival_block, flight_number, cancellation_code
from {{ source('bts', 'flights') }}
