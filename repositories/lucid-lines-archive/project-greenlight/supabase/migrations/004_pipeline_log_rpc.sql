-- Atomic pipeline log append function
-- Avoids read-modify-write race condition when multiple log entries arrive concurrently
CREATE OR REPLACE FUNCTION append_pipeline_log(run_id UUID, log_entry TEXT)
RETURNS VOID AS $$
BEGIN
    UPDATE pipeline_runs
    SET logs = COALESCE(logs, '[]'::jsonb) || to_jsonb(log_entry)
    WHERE id = run_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp;
