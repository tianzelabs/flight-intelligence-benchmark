{{ config(materialized='view') }}
select source_row, flight_date, network_id, network_code, operator_id, operator_code,
       network_operator_pair, scheduled_operator, marketing_flight_number, operating_flight_number,
       origin_id, dest_id, origin, destination, origin_city, destination_city, origin_state, destination_state,
       cancelled, diverted, duplicate_flag, arr_del15, dep_del15,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 1) = 0) as on_time,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 0) = 1) as delayed,
       toUInt8(network_code != operator_code) as branded_partner,
       arrival_delay, departure_delay, distance_miles, carrier_delay, weather_delay, nas_delay, security_delay,
       late_aircraft_delay, scheduled_departure, scheduled_arrival, departure_block, arrival_block,
       cancellation_code, taxi_in, taxi_out, longest_origin_return,
       div1_airport, div2_airport, div3_airport, div4_airport, div5_airport,
       div1_longest, div2_longest, div3_longest, div4_longest, div5_longest
from {{ source('bts', 'marketing_flights') }}
