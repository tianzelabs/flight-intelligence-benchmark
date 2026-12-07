{{ config(materialized='view') }}
select f.*, c.carrier_name as network_name,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 1) = 0) as on_time,
       toUInt8(network_code != operator_code) as branded_partner
from {{ source('bts','marketing_flights') }} f
left any join {{ source('bts','carriers') }} c on f.network_code = c.carrier_code
