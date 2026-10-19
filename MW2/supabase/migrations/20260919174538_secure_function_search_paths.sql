alter function mw2_private.reject_mutation() set search_path='';
alter function mw2_private.claim_job() set search_path='';
alter function mw2_private.finish_job(uuid,uuid,jsonb) set search_path='';
alter function mw2_private.reserve_credit(uuid,uuid,bigint) set search_path='';
alter function mw2_private.settle_credit(uuid,bigint,text) set search_path='';
