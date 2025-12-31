-- ============================================================================
-- CINEPRO DATABASE SCHEMA
-- Run this in Supabase SQL Editor
-- ============================================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- SESSIONS TABLE
-- Tracks each generation request
-- ============================================================================
CREATE TABLE IF NOT EXISTS cinepro_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,

    -- Input
    input_type VARCHAR(10) NOT NULL CHECK (input_type IN ('text', 'json')),
    input_content TEXT NOT NULL,
    input_hash VARCHAR(64),  -- SHA256 for caching/deduplication

    -- Configuration
    generators_requested TEXT[] NOT NULL,  -- ['image', 'video', 'dialogue', 'sound']
    staged_json JSONB,  -- Output from staging processor

    -- Status
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'staging', 'generating', 'completed', 'failed')),
    error_message TEXT,

    -- Costs
    total_input_tokens INT DEFAULT 0,
    total_output_tokens INT DEFAULT 0,
    total_cost DECIMAL(10, 6) DEFAULT 0,

    -- Timestamps
    created_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,

    -- Metadata
    metadata JSONB DEFAULT '{}'
);

-- Index for user queries
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON cinepro_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_created_at ON cinepro_sessions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON cinepro_sessions(status);

-- ============================================================================
-- API CALLS TABLE
-- Tracks every LLM API call for cost accounting
-- ============================================================================
CREATE TABLE IF NOT EXISTS cinepro_api_calls (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES cinepro_sessions(id) ON DELETE CASCADE,

    -- Call details
    call_type VARCHAR(20) NOT NULL
        CHECK (call_type IN ('staging', 'image', 'video', 'dialogue', 'sound')),
    model_provider VARCHAR(20) NOT NULL,  -- 'anthropic', 'xai'
    model_id VARCHAR(50) NOT NULL,        -- 'claude-3-5-haiku-20241022', 'grok-4-1-fast'

    -- Token usage
    input_tokens INT NOT NULL,
    output_tokens INT NOT NULL,

    -- Cost calculation
    input_cost_per_m DECIMAL(10, 4) NOT NULL,
    output_cost_per_m DECIMAL(10, 4) NOT NULL,
    total_cost DECIMAL(10, 6) NOT NULL,

    -- Performance
    latency_ms INT,

    -- Status
    success BOOLEAN NOT NULL DEFAULT true,
    error_message TEXT,

    -- Timestamp
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for cost queries
CREATE INDEX IF NOT EXISTS idx_api_calls_session_id ON cinepro_api_calls(session_id);
CREATE INDEX IF NOT EXISTS idx_api_calls_created_at ON cinepro_api_calls(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_api_calls_call_type ON cinepro_api_calls(call_type);

-- ============================================================================
-- OUTPUTS TABLE
-- Stores generated content with references to Storage
-- ============================================================================
CREATE TABLE IF NOT EXISTS cinepro_outputs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES cinepro_sessions(id) ON DELETE CASCADE,

    -- Output type
    generator_type VARCHAR(20) NOT NULL
        CHECK (generator_type IN ('image', 'video', 'dialogue', 'sound')),

    -- Content (stored inline for smaller outputs)
    content_json JSONB NOT NULL,
    content_markdown TEXT,

    -- Storage references (for larger files)
    storage_path_json TEXT,      -- e.g., 'outputs/{session_id}/image.json'
    storage_path_markdown TEXT,  -- e.g., 'outputs/{session_id}/image.md'

    -- Metadata
    frame_count INT,
    char_count INT,

    -- Timestamp
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for session queries
CREATE INDEX IF NOT EXISTS idx_outputs_session_id ON cinepro_outputs(session_id);

-- ============================================================================
-- COST SUMMARY VIEW
-- Aggregated view for invoice generation
-- ============================================================================
CREATE OR REPLACE VIEW cinepro_cost_summary AS
SELECT
    user_id,
    DATE_TRUNC('month', s.created_at) AS month,
    DATE_TRUNC('day', s.created_at) AS day,
    call_type,
    model_provider,
    model_id,
    COUNT(*) AS call_count,
    SUM(input_tokens) AS total_input_tokens,
    SUM(output_tokens) AS total_output_tokens,
    SUM(ac.total_cost) AS total_cost
FROM cinepro_api_calls ac
JOIN cinepro_sessions s ON ac.session_id = s.id
GROUP BY user_id, month, day, call_type, model_provider, model_id;

-- ============================================================================
-- ROW LEVEL SECURITY
-- Users can only see their own data
-- ============================================================================
ALTER TABLE cinepro_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE cinepro_api_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE cinepro_outputs ENABLE ROW LEVEL SECURITY;

-- Sessions: users see only their own
CREATE POLICY "Users can view own sessions" ON cinepro_sessions
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own sessions" ON cinepro_sessions
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can update own sessions" ON cinepro_sessions
    FOR UPDATE USING (auth.uid() = user_id);

-- API Calls: users see calls from their sessions
CREATE POLICY "Users can view own api calls" ON cinepro_api_calls
    FOR SELECT USING (
        session_id IN (SELECT id FROM cinepro_sessions WHERE user_id = auth.uid())
    );

-- Outputs: users see outputs from their sessions
CREATE POLICY "Users can view own outputs" ON cinepro_outputs
    FOR SELECT USING (
        session_id IN (SELECT id FROM cinepro_sessions WHERE user_id = auth.uid())
    );

-- Service role bypass for backend operations
CREATE POLICY "Service role full access sessions" ON cinepro_sessions
    FOR ALL USING (auth.role() = 'service_role');

CREATE POLICY "Service role full access api_calls" ON cinepro_api_calls
    FOR ALL USING (auth.role() = 'service_role');

CREATE POLICY "Service role full access outputs" ON cinepro_outputs
    FOR ALL USING (auth.role() = 'service_role');

