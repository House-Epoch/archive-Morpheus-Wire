-- Cleanup test user and membership created for RLS fix verification

delete from public.screenwire_team_members
where user_id = 'f8e5f618-c5b4-48ca-a802-7fbfcfe6dfd1';

delete from auth.users
where email = 'test_rls_fix_2026@example.com';
