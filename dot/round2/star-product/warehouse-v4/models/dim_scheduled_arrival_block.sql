-- Role-playing scheduled arrival block view.
SELECT scheduled_arrival_block_key, arrival_block, arrival_report_block,
       arrival_start_minute, arrival_end_minute, arrival_start_time,
       arrival_end_time, arrival_block_hour, arrival_is_overnight
FROM star.analytics.dim_scheduled_arrival_block
