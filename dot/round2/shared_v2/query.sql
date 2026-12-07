-- DuckDB owns schema discovery, network call, SQL execution, and tracing.
SET VARIABLE dot_trace = (SELECT uuid());
INSERT INTO dot_runs
    (trace_id, batch_id, session_id, question_id, question, profile, model, parameters, status, started_at)
VALUES
    (getvariable('dot_trace'), getvariable('dot_batch'), getvariable('dot_session'),
     getvariable('dot_question_id'), getvariable('dot_question'), getvariable('dot_profile'),
     (SELECT model FROM dot_profiles WHERE profile=getvariable('dot_profile')),
     (SELECT parameters FROM dot_profiles WHERE profile=getvariable('dot_profile')), 'started', current_timestamp);

SET VARIABLE dot_context = (SELECT context FROM dot_model_context);
SET VARIABLE dot_base_url = (SELECT base_url FROM dot_profiles WHERE profile=getvariable('dot_profile'));
SET VARIABLE dot_secret_name = (SELECT secret_name FROM dot_profiles WHERE profile=getvariable('dot_profile'));
SET VARIABLE dot_previous_trace = (
    SELECT trace_id FROM dot_runs
    WHERE session_id=getvariable('dot_session') AND batch_id=getvariable('dot_batch')
      AND profile=getvariable('dot_profile') AND status='ok' 
    ORDER BY started_at DESC LIMIT 1
);
SET VARIABLE dot_previous = (
    SELECT coalesce((
        SELECT 'Previous question: ' || question || chr(10) || 'Previous result: ' || left(results::VARCHAR, 3000)
        FROM dot_runs
        WHERE trace_id=getvariable('dot_previous_trace')
    ), '')
);
SET VARIABLE dot_response = (
    SELECT ai_provider_call(
        json_merge_patch(parameters, json_object(
            'model', model, 'stream', false,
            'messages', json_array(
                json_object('role', 'system', 'content',
                    'Write exactly one read-only DuckDB SELECT. Output only executable SQL with no prose. '
                    || 'Use the supplied logical schema and fully qualified table names. '
                    || 'Provide the requested columns in the requested order. '
                    || 'Use clear, unique aliases. Do not query system catalogs or outside files. '
                    || 'A reference such as that carrier or its flights needs a named carrier in the question '
                    || 'or the provided previous context. Do not broaden an unresolved reference to all carriers. '
                    || 'If an essential reference is unresolved, return a single string literal SELECT '
                    || 'with alias clarification and no FROM clause. '
                    || chr(10) || getvariable('dot_context')),
                json_object('role', 'user', 'content',
                    getvariable('dot_previous') || chr(10) || 'CURRENT QUESTION' || chr(10) || getvariable('dot_question'))
            )
        ))::VARCHAR,
        provider := 'openai', api := 'chat', secret := getvariable('dot_secret_name'), base_url := getvariable('dot_base_url'),
        fail_on_error := false
    ) FROM dot_profiles WHERE profile = getvariable('dot_profile')
);
SET VARIABLE dot_candidate = (
    SELECT nullif(trim(regexp_replace(
        regexp_replace(json_extract_string(getvariable('dot_response'), '$.choices[0].message.content'),
            '^\s*```(?:sql|duckdb)?\s*','', 'i'),
        '\s*```\s*$','')), '')
);
SET VARIABLE dot_guard = (
    SELECT CASE
        WHEN getvariable('dot_response') IS NULL THEN coalesce(
          (SELECT error FROM ai_usage() WHERE error IS NOT NULL ORDER BY event_id DESC LIMIT 1),
          'Model endpoint did not return a completion. Verify the selected model profile.')
        WHEN getvariable('dot_candidate') IS NULL THEN 'Completion contained no SQL.'
        WHEN json_extract_string(getvariable('dot_response'), '$.choices[0].finish_reason') = 'length'
            THEN 'The model reached its token limit.'
        ELSE dot_validate_sql(getvariable('dot_candidate'))
    END
);
UPDATE dot_runs SET candidate_sql=getvariable('dot_candidate'), model_response=getvariable('dot_response')::JSON,
    previous_trace_id=getvariable('dot_previous_trace'),
    status=if(getvariable('dot_guard') IS NULL, 'validated', 'rejected'), error=getvariable('dot_guard')
WHERE trace_id=getvariable('dot_trace');
SET VARIABLE dot_safe_query = (
    SELECT CASE WHEN getvariable('dot_guard') IS NULL THEN regexp_replace(getvariable('dot_candidate'), ';\s*$', '')
    ELSE 'SELECT error AS message FROM dot_runs WHERE trace_id=getvariable(''dot_trace'')' END
);
CREATE OR REPLACE TEMP TABLE dot_latest_answer AS
    SELECT * FROM query(getvariable('dot_safe_query')) LIMIT 1001;
UPDATE dot_runs SET
    results=(SELECT to_json(list(row_value)) FROM (SELECT * FROM dot_latest_answer LIMIT 1000) row_value),
    result_count=(SELECT count(*) FROM dot_latest_answer),
    status=CASE WHEN getvariable('dot_guard') IS NOT NULL THEN 'rejected'
                WHEN (SELECT count(*) FROM dot_latest_answer)>1000 THEN 'truncated' ELSE 'ok' END,
    finished_at=current_timestamp
WHERE trace_id=getvariable('dot_trace');
SELECT * FROM dot_latest_answer LIMIT 1000;
