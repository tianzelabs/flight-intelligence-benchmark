{{ config(materialized='view') }}
select f.*, c.carrier_name,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 1) = 0) as on_time,
       toUInt8(cancelled = 0 and diverted = 0 and coalesce(arr_del15, 0) = 1) as delayed
from {{ source('bts','flights') }} f
left any join {{ source('bts','carriers') }} c on f.carrier_code = c.carrier_code
