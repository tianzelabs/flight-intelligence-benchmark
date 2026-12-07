{{ config(order_by='network_id') }}
select network_id, any(network_code) as network_code, any(c.carrier_name) as network_name
from {{ source('bts', 'marketing_flights') }} f
left join {{ source('bts', 'carriers') }} c on f.network_code = c.carrier_code
group by network_id
