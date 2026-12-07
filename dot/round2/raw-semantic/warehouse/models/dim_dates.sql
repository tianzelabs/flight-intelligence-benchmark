{{ config(order_by='date_day') }}
select date_day, toStartOfMonth(date_day) as month_start, toDayOfWeek(date_day) as iso_weekday
from (
    select addDays(toDate('2023-01-01'), number) as date_day from numbers(731)
)
