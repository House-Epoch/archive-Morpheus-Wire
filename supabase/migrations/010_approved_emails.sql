-- =============================================================================
-- Approved Emails Whitelist
-- Only users whose email is in this table can access the platform.
-- Managed by admins via the admin dashboard.
-- =============================================================================

CREATE TABLE approved_emails (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    added_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    note TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_approved_emails_email ON approved_emails(email);

ALTER TABLE approved_emails ENABLE ROW LEVEL SECURITY;
-- No user-facing policies: only service role (admin client) can access
