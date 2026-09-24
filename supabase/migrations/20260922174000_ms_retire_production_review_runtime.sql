-- Forward-only retirement of the obsolete creative review queue.
-- Historical migrations remain immutable; generated media facts, receipts,
-- provider evidence and recovery fences are retained by their own tables.

drop function if exists public.morpheuswire_publish_production_review(uuid,uuid,uuid,text,text,jsonb,jsonb,uuid,uuid,bigint);
drop function if exists public.morpheuswire_decide_production_review(uuid,uuid,uuid,jsonb,text,text);

-- These historical automatic-clear continuations also depended on the
-- retired acceptance pointers. No active worker calls them after the
-- generated-media cutover; remove the callable surface forward-only.
drop function if exists public.morpheuswire_request_automatic_continuation(uuid,uuid,text,uuid,uuid,bigint);
drop function if exists public.morpheuswire_advance_pending_automatic_continuations(text,integer);
drop function if exists public.morpheuswire_advance_automatic_continuation(uuid,text);
drop function if exists public.morpheuswire_amend_automatic_policy(uuid,jsonb,text,text);
drop function if exists public.morpheuswire_commit_frame_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint);
drop function if exists public.morpheuswire_commit_clip_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint);
drop function if exists public.morpheuswire_record_machine_take_verdict(uuid,uuid,uuid,text,text,jsonb,jsonb,text,text,text,text,jsonb,text,uuid,uuid,bigint);

-- Preserve historical creative reviews for owned audit reads.
revoke insert, update, delete on public.morpheuswire_production_reviews from service_role;
grant select on public.morpheuswire_production_reviews to service_role;
