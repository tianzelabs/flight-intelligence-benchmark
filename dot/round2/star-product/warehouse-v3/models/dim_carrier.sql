-- One row per operating carrier, conformed across both universes.
SELECT carrier_key, carrier_code, carrier_name
FROM star.analytics.dim_carrier
