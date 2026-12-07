with expected as (
    select count(*) as flights, sum(cancelled) as cancels, sum(diverted) as diversions
    from {{ source('bts', 'marketing_flights') }}
), observed as (
    select count(*) as flights, sum(cancelled) as cancels, sum(diverted) as diversions
    from {{ ref('marketing_flights_wide') }}
)
select * from expected cross join observed
where expected.flights != observed.flights or expected.cancels != observed.cancels
   or expected.diversions != observed.diversions
