-- Operating-carrier role, exposed with role-prefixed columns.
SELECT operating_carrier_key, operating_carrier_code, operating_carrier_name,
       operating_carrier_short_name
FROM star.analytics.dim_operating_carrier
