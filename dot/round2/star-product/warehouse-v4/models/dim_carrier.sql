-- One row per carrier certificate, conformed across both universes.
SELECT carrier_key, carrier_code, dot_id, iata_code, carrier_name, carrier_short_name
FROM star.analytics.dim_carrier
