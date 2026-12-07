-- Role-playing origin airport view. Role-prefixed columns make the role unambiguous.
SELECT origin_airport_key, origin_code, origin_city, origin_state
FROM star.analytics.dim_origin_airport
