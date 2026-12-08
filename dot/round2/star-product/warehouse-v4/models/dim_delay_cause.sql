-- One row per attributed delay cause (CARRIER, WEATHER, NAS, SECURITY, LATE_AIRCRAFT).
SELECT cause_key, cause_code, cause, cause_description, report_table, sort_order
FROM star.analytics.dim_delay_cause
