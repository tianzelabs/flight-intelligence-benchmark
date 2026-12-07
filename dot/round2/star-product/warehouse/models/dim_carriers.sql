{{ config(order_by='carrier_id') }}
select f.carrier_id, any(f.carrier_code) as carrier_code, any(c.carrier_name) as carrier_name
from {{ source('bts', 'flights') }} f
left join {{ source('bts', 'carriers') }} c on f.carrier_code = c.carrier_code
group by f.carrier_id
