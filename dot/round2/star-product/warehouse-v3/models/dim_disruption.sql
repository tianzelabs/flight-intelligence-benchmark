-- Junk dimension: cancellation code / reason and disruption flags.
SELECT disruption_key, cancellation_code, cancellation_reason,
       cancelled_flag, diverted_flag, disruption_type
FROM star.analytics.dim_disruption
