-- =============================================================================
-- Admin Dashboard Tables
-- Admin users whitelist, request logging, and cost tracking
-- =============================================================================

-- Admin users whitelist
CREATE TABLE admin_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',  -- 'super_admin' | 'admin'
    added_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(user_id)
);

CREATE INDEX idx_admin_users_user_id ON admin_users(user_id);
CREATE INDEX idx_admin_users_email ON admin_users(email);

ALTER TABLE admin_users ENABLE ROW LEVEL SECURITY;
-- No user-facing policies: only service role (admin client) can access


-- Request logs for API monitoring
CREATE TABLE request_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    status_code INT NOT NULL,
    duration_ms INT NOT NULL,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    user_email TEXT DEFAULT '',
    ip_address TEXT DEFAULT '',
    user_agent TEXT DEFAULT '',
    error_detail TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_request_logs_created_at ON request_logs(created_at DESC);
CREATE INDEX idx_request_logs_user_id ON request_logs(user_id);
CREATE INDEX idx_request_logs_path ON request_logs(path);
CREATE INDEX idx_request_logs_status_code ON request_logs(status_code);

ALTER TABLE request_logs ENABLE ROW LEVEL SECURITY;
-- No user-facing policies: only service role can access


-- Cost tracking per pipeline run
CREATE TABLE cost_tracking (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_run_id UUID REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    pipeline_type TEXT NOT NULL,

    -- LLM usage
    llm_provider TEXT DEFAULT '',
    llm_model TEXT DEFAULT '',
    llm_calls INT DEFAULT 0,
    llm_tokens_in INT DEFAULT 0,
    llm_tokens_out INT DEFAULT 0,
    llm_estimated_cost_usd DECIMAL(10,6) DEFAULT 0,

    -- Image generation usage
    image_provider TEXT DEFAULT '',
    image_model TEXT DEFAULT '',
    image_generations INT DEFAULT 0,
    image_estimated_cost_usd DECIMAL(10,6) DEFAULT 0,

    -- Totals
    total_estimated_cost_usd DECIMAL(10,6) DEFAULT 0,

    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_cost_tracking_pipeline_run ON cost_tracking(pipeline_run_id);
CREATE INDEX idx_cost_tracking_project ON cost_tracking(project_id);
CREATE INDEX idx_cost_tracking_user ON cost_tracking(user_id);
CREATE INDEX idx_cost_tracking_created_at ON cost_tracking(created_at DESC);

ALTER TABLE cost_tracking ENABLE ROW LEVEL SECURITY;
-- No user-facing policies: only service role can access


-- Auto-cleanup old request logs (keep 30 days)
-- This can be run manually or via a scheduled job:
-- DELETE FROM request_logs WHERE created_at < now() - interval '30 days';
