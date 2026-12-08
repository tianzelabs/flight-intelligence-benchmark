SELECT
  tarmac_type__tarmac_type_name
  , tarmac_airport__tarmac_code
  , SUM(tarmac_incidents) AS tarmac_incidents
  , SUM(longest_tarmac_minutes) AS longest_tarmac_minutes
FROM (
  SELECT
    DATE_TRUNC('day', tarmac_incident_src_10000.flight_date) AS metric_time__day
    , tarmac_type_src_10000.tarmac_type_name AS tarmac_type__tarmac_type_name
    , tarmac_airport_src_10000.tarmac_code AS tarmac_airport__tarmac_code
    , tarmac_incident_src_10000.tarmac_incidents AS tarmac_incidents
    , tarmac_incident_src_10000.longest_tarmac_minutes AS longest_tarmac_minutes
  FROM "star-v4-semantic"."semantic_v4"."tarmac_incident" tarmac_incident_src_10000
  LEFT OUTER JOIN
    "star-v4-semantic"."semantic_v4"."dim_tarmac_type" tarmac_type_src_10000
  ON
    tarmac_incident_src_10000.tarmac_type_key = tarmac_type_src_10000.tarmac_type_key
  LEFT OUTER JOIN
    "star-v4-semantic"."semantic_v4"."dim_tarmac_airport" tarmac_airport_src_10000
  ON
    tarmac_incident_src_10000.tarmac_airport_key = tarmac_airport_src_10000.tarmac_airport_key
) subq_7
WHERE (
  metric_time__day >= '2024-07-01'
) AND (
  metric_time__day < '2024-08-01'
)
GROUP BY
  tarmac_type__tarmac_type_name
  , tarmac_airport__tarmac_code
