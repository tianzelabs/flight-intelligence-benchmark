{{ config(materialized='view') }}
select f.*, n.network_name
from {{ ref('fct_marketing_flights') }} f
inner join {{ ref('dim_marketing_networks') }} n on f.network_id = n.network_id
