WITH sma_10003_cte AS (
  SELECT
    DATE_TRUNC('month', flight_date) AS metric_time__month
    , carrier_key AS carrier
    , scheduled_flights AS __scheduled_flights
    , arr_on_time AS __arr_on_time_flights
  FROM "star-v4-semantic"."semantic_v4"."flight_operations" flight_operations_src_10000
)

, rss_10001_cte AS (
  SELECT
    carrier_code
    , carrier_key AS carrier
  FROM "star-v4-semantic"."semantic_v4"."dim_carrier" carrier_src_10000
)

SELECT
  COALESCE(subq_9.metric_time__month, subq_19.metric_time__month) AS metric_time__month
  , COALESCE(subq_9.carrier__carrier_code, subq_19.carrier__carrier_code) AS carrier__carrier_code
  , MAX(CAST(subq_9.arr_on_time_flights AS DOUBLE) / CAST(NULLIF(subq_9.scheduled_flights, 0) AS DOUBLE)) AS arr_on_time_rate
  , MAX(subq_19.scheduled_flights) AS scheduled_flights
FROM (
  SELECT
    metric_time__month
    , carrier__carrier_code
    , SUM(arr_on_time_flights) AS arr_on_time_flights
    , SUM(scheduled_flights) AS scheduled_flights
  FROM (
    SELECT
      sma_10003_cte.metric_time__month AS metric_time__month
      , rss_10001_cte.carrier_code AS carrier__carrier_code
      , sma_10003_cte.__scheduled_flights AS scheduled_flights
      , sma_10003_cte.__arr_on_time_flights AS arr_on_time_flights
    FROM sma_10003_cte
    LEFT OUTER JOIN
      rss_10001_cte
    ON
      sma_10003_cte.carrier = rss_10001_cte.carrier
  ) subq_5
  WHERE (
    metric_time__month >= '2024-01-01'
  ) AND (
    metric_time__month < '2024-08-01'
  )
  GROUP BY
    metric_time__month
    , carrier__carrier_code
) subq_9
FULL OUTER JOIN (
  SELECT
    metric_time__month
    , carrier__carrier_code
    , SUM(scheduled_flights) AS scheduled_flights
  FROM (
    SELECT
      sma_10003_cte.metric_time__month AS metric_time__month
      , rss_10001_cte.carrier_code AS carrier__carrier_code
      , sma_10003_cte.__scheduled_flights AS scheduled_flights
    FROM sma_10003_cte
    LEFT OUTER JOIN
      rss_10001_cte
    ON
      sma_10003_cte.carrier = rss_10001_cte.carrier
  ) subq_15
  WHERE (
    metric_time__month >= '2024-01-01'
  ) AND (
    metric_time__month < '2024-08-01'
  )
  GROUP BY
    metric_time__month
    , carrier__carrier_code
) subq_19
ON
  (
    subq_9.carrier__carrier_code = subq_19.carrier__carrier_code
  ) AND (
    subq_9.metric_time__month = subq_19.metric_time__month
  )
GROUP BY
  COALESCE(subq_9.metric_time__month, subq_19.metric_time__month)
  , COALESCE(subq_9.carrier__carrier_code, subq_19.carrier__carrier_code)
