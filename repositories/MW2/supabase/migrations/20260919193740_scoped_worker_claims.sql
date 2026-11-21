create function mw2_private.claim_job(accepted_kinds text[]) returns setof mw2_private.jobs
language sql set search_path='' as $$
 update mw2_private.jobs set status='running',lease_token=gen_random_uuid(),lease_until=clock_timestamp()+interval '60 seconds',attempts=attempts+1
 where id=(select j.id from mw2_private.jobs j where j.kind=any(accepted_kinds) and j.cancelled_at is null and j.attempts<j.max_attempts
 and ((j.status='queued' and j.available_at<=clock_timestamp()) or (j.status='running' and j.lease_until<clock_timestamp()))
 order by j.available_at,j.id for update skip locked limit 1) returning *;
$$;
revoke all on function mw2_private.claim_job(text[]) from public,anon,authenticated;
