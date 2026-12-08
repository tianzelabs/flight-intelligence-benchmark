-- Role-playing scheduled departure block view.
SELECT scheduled_departure_block_key, departure_block, departure_report_block,
       departure_start_minute, departure_end_minute, departure_start_time,
       departure_end_time, departure_block_hour, departure_is_overnight
FROM star.analytics.dim_scheduled_departure_block
