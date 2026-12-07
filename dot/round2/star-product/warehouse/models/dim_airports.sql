{{ config(order_by='airport_id') }}
select airport_id, any(airport_code) as airport_code, any(city) as city, any(state) as state
from (
    select origin_id as airport_id, origin as airport_code, origin_city as city, origin_state as state
    from {{ source('bts', 'flights') }}
    union all
    select dest_id, destination, destination_city, destination_state
    from {{ source('bts', 'flights') }}
)
group by airport_id
