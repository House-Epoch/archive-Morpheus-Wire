-- ═══════════════════════════════════════════════════════════════════════════
-- MORPHEUS SCRIPTS - WEBHOOKS TABLE
-- Version: 1.0.0
-- Description: Webhook subscriptions for event notifications
-- ═══════════════════════════════════════════════════════════════════════════

-- Webhooks table
CREATE TABLE IF NOT EXISTS morpheus_webhooks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    events TEXT[] NOT NULL,
    secret TEXT,
    description TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    last_triggered TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE morpheus_webhooks IS 'Webhook subscriptions for event notifications';

-- Indexes
CREATE INDEX IF NOT EXISTS idx_webhooks_user_id ON morpheus_webhooks(user_id);
CREATE INDEX IF NOT EXISTS idx_webhooks_active ON morpheus_webhooks(user_id) WHERE active = TRUE;

-- RLS
ALTER TABLE morpheus_webhooks ENABLE ROW LEVEL SECURITY;

CREATE POLICY webhooks_select_own ON morpheus_webhooks
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY webhooks_insert_own ON morpheus_webhooks
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY webhooks_update_own ON morpheus_webhooks
    FOR UPDATE USING (auth.uid() = user_id);

CREATE POLICY webhooks_delete_own ON morpheus_webhooks
    FOR DELETE USING (auth.uid() = user_id);

-- Atomic counter bumps for dispatch bookkeeping. These avoid the
-- read-modify-write race that concurrent dispatchers would hit if we
-- incremented the counts from the application layer.
CREATE OR REPLACE FUNCTION morpheus_webhook_record_success(webhook_id UUID)
RETURNS VOID
LANGUAGE SQL
AS $$
    UPDATE morpheus_webhooks
    SET success_count = success_count + 1,
        last_triggered = NOW()
    WHERE id = webhook_id;
$$;

CREATE OR REPLACE FUNCTION morpheus_webhook_record_failure(webhook_id UUID)
RETURNS VOID
LANGUAGE SQL
AS $$
    UPDATE morpheus_webhooks
    SET failure_count = failure_count + 1
    WHERE id = webhook_id;
$$;
