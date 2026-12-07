WITH sma_10003_cte AS (
  SELECT
    DATE_TRUNC('day', flight_date) AS metric_time__day
    , origin_airport_key AS origin_airport
    , scheduled_departure_block_key AS scheduled_departure_block
    , scheduled_flights AS __scheduled_flights
    , dep_on_time AS __dep_on_time_flights
  FROM "star-v3-semantic"."semantic_v3"."flight_operations" flight_operations_src_10000
)

, rss_10014_cte AS (
  SELECT
    origin_code
    , origin_airport_key AS origin_airport
  FROM "star-v3-semantic"."semantic_v3"."dim_origin_airport" origin_airport_src_10000
)

, rss_10016_cte AS (
  SELECT
    departure_block
    , scheduled_departure_block_key AS scheduled_departure_block
  FROM "star-v3-semantic"."semantic_v3"."dim_scheduled_departure_block" scheduled_departure_block_src_10000
)

SELECT
  COALESCE(subq_11.origin_airport__origin_code, subq_23.origin_airport__origin_code) AS origin_airport__origin_code
  , COALESCE(subq_11.scheduled_departure_block__departure_block, subq_23.scheduled_departure_block__departure_block) AS scheduled_departure_block__departure_block
  , MAX(CAST(subq_11.dep_on_time_flights AS DOUBLE) / CAST(NULLIF(subq_11.scheduled_flights, 0) AS DOUBLE)) AS dep_on_time_rate
  , MAX(subq_23.scheduled_flights) AS scheduled_flights
FROM (
  SELECT
    origin_airport__origin_code
    , scheduled_departure_block__departure_block
    , SUM(dep_on_time_flights) AS dep_on_time_flights
    , SUM(scheduled_flights) AS scheduled_flights
  FROM (
    SELECT
      sma_10003_cte.metric_time__day AS metric_time__day
      , rss_10014_cte.origin_code AS origin_airport__origin_code
      , rss_10016_cte.departure_block AS scheduled_departure_block__departure_block
      , sma_10003_cte.__scheduled_flights AS scheduled_flights
      , sma_10003_cte.__dep_on_time_flights AS dep_on_time_flights
    FROM sma_10003_cte
    LEFT OUTER JOIN
      rss_10014_cte
    ON
      sma_10003_cte.origin_airport = rss_10014_cte.origin_airport
    LEFT OUTER JOIN
      rss_10016_cte
    ON
      sma_10003_cte.scheduled_departure_block = rss_10016_cte.scheduled_departure_block
  ) subq_7
  WHERE (
    metric_time__day >= '2024-07-01'
  ) AND (
    metric_time__day < '2024-08-01'
  )
  GROUP BY
    origin_airport__origin_code
    , scheduled_departure_block__departure_block
) subq_11
FULL OUTER JOIN (
  SELECT
    origin_airport__origin_code
    , scheduled_departure_block__departure_block
    , SUM(scheduled_flights) AS scheduled_flights
  FROM (
    SELECT
      sma_10003_cte.metric_time__day AS metric_time__day
      , rss_10014_cte.origin_code AS origin_airport__origin_code
      , rss_10016_cte.departure_block AS scheduled_departure_block__departure_block
      , sma_10003_cte.__scheduled_flights AS scheduled_flights
    FROM sma_10003_cte
    LEFT OUTER JOIN
      rss_10014_cte
    ON
      sma_10003_cte.origin_airport = rss_10014_cte.origin_airport
    LEFT OUTER JOIN
      rss_10016_cte
    ON
      sma_10003_cte.scheduled_departure_block = rss_10016_cte.scheduled_departure_block
  ) subq_19
  WHERE (
    metric_time__day >= '2024-07-01'
  ) AND (
    metric_time__day < '2024-08-01'
  )
  GROUP BY
    origin_airport__origin_code
    , scheduled_departure_block__departure_block
) subq_23
ON
  (
    subq_11.origin_airport__origin_code = subq_23.origin_airport__origin_code
  ) AND (
    subq_11.scheduled_departure_block__departure_block = subq_23.scheduled_departure_block__departure_block
  )
GROUP BY
  COALESCE(subq_11.origin_airport__origin_code, subq_23.origin_airport__origin_code)
  , COALESCE(subq_11.scheduled_departure_block__departure_block, subq_23.scheduled_departure_block__departure_block)
