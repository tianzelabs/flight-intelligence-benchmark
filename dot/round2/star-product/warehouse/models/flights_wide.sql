{{ config(materialized='view') }}
select f.source_row as source_row, f.flight_date as flight_date, f.carrier_id as carrier_id,
       c.carrier_code as carrier_code, c.carrier_name as carrier_name,
       f.origin_id as origin_id, f.dest_id as dest_id,
       o.airport_code as origin, d.airport_code as destination, o.state as origin_state, d.state as destination_state,
       f.cancelled, f.diverted, f.on_time, f.delayed, f.arrival_delay, f.dep_del15, f.departure_delay,
       f.distance_miles, f.carrier_delay, f.weather_delay, f.nas_delay, f.security_delay, f.late_aircraft_delay,
       f.scheduled_departure, f.scheduled_arrival, f.departure_block, f.arrival_block, f.flight_number, f.cancellation_code
from {{ ref('fct_flights') }} f
inner join {{ ref('dim_carriers') }} c on f.carrier_id = c.carrier_id
inner join {{ ref('dim_airports') }} o on f.origin_id = o.airport_id
inner join {{ ref('dim_airports') }} d on f.dest_id = d.airport_id
