-- One row per airport. Origin, destination and diversion roles are separate
-- foreign entities in the fact models, so the same airport can be joined
-- through any role without ambiguity.
SELECT airport_key, airport_code, city, state
FROM star.analytics.dim_airport
