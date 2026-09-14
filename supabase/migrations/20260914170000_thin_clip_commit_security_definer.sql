-- Thin automatic_clear clip acceptance cancels held observer/AV commitments
-- inside morpheuswire_commit_clip_acceptance. Those tables grant service_role
-- SELECT only; writes are reserved for SECURITY DEFINER helpers
-- (see 20260907043000 / 20260907063000). Without elevating this RPC (already
-- execute-only for service_role), thin commit fails with SQLSTATE 42501 /
-- PostgREST 403 → opaque cloud_state_operation_failed after a delivered take.

ALTER FUNCTION public.morpheuswire_commit_clip_acceptance(
  uuid, uuid, uuid, text, jsonb, text, uuid, jsonb, uuid, uuid, bigint
) SECURITY DEFINER;

REVOKE ALL ON FUNCTION public.morpheuswire_commit_clip_acceptance(
  uuid, uuid, uuid, text, jsonb, text, uuid, jsonb, uuid, uuid, bigint
) FROM public, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.morpheuswire_commit_clip_acceptance(
  uuid, uuid, uuid, text, jsonb, text, uuid, jsonb, uuid, uuid, bigint
) TO service_role;
