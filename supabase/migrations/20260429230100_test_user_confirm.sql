-- Temporary: confirm test user email for RLS fix verification
-- This migration will be reverted/cleaned up after verification.

update auth.users
set email_confirmed_at = now()
where email = 'test_rls_fix_2026@example.com';
