import type postgres from 'postgres';
import { assertExecutionAuthority,DomainError } from './core.js';
/** Current authority and intent are checked alongside the lease, never inferred from queued work. */
export async function assertCreativeJobFence(tx:postgres.TransactionSql,job:{id:string;account_id:string;operation_id:string;lease_token:string},operationType:string){
 const [account]=await tx`select id from public.accounts where id=${job.account_id} and status='active' for update`;
 if(!account)throw new DomainError(403,'account_unavailable');
 await assertExecutionAuthority(tx,job.account_id,operationType);
 const [row]=await tx`select j.id from mw2_private.jobs j join public.operations o on o.id=j.operation_id and o.account_id=j.account_id join public.projects p on p.id=o.project_id and p.account_id=o.account_id
 where j.id=${job.id} and j.account_id=${job.account_id} and j.operation_id=${job.operation_id} and j.lease_token=${job.lease_token} and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp()
 and o.operation_type=${operationType} and o.status in ('queued','running','collecting','validating','publishing','recovering') and p.status='active' for update of j,o,p`;
 if(!row)throw new DomainError(409,'operation_lease_or_intent_lost');
}
