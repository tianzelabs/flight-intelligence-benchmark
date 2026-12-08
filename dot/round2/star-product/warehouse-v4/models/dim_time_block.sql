-- One row per DOT local scheduled block (0600-0659, ..., 2300-2359, 0001-0559).
SELECT block_key, block_label, report_label, start_minute, end_minute,
       start_time, end_time, block_hour, is_overnight
FROM star.analytics.dim_time_block
