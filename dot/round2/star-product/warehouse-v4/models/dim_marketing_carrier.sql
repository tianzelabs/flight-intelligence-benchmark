-- Marketing-carrier role, exposed with role-prefixed columns.
SELECT marketing_carrier_key, marketing_carrier_code, marketing_carrier_name,
       marketing_carrier_legal_name
FROM star.analytics.dim_marketing_carrier
