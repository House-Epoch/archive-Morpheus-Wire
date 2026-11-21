import type { FastifyRequest } from 'fastify';
import type postgres from 'postgres';
import { createHash } from 'node:crypto';
import { z } from 'zod';
import { resolvePermission,type Role } from '@morpheus-wire/domain';

export class DomainError extends Error {
 constructor(public status:number,public code:string){super(code);}
}
export type MutationResult={targetId:string;result:object};
export type ApiContext={
 db:postgres.Sql;
 actor:(request:FastifyRequest)=>string;
 account:(userId:string)=>Promise<{id:string;display_name:string;status:string}>;
 mutate:(userId:string,requestId:string,type:string,key:unknown,input:object,run:(tx:postgres.TransactionSql,accountId:string)=>Promise<MutationResult>,authorize?:(tx:postgres.TransactionSql,accountId:string)=>Promise<void>)=>Promise<unknown>;
};

/** Call inside the transaction that dispatches or publishes work so current account,
 * role and required policy state are checked at the same boundary as domain intent. */
export async function assertExecutionAuthority(sql:postgres.Sql|postgres.TransactionSql,accountId:string,operationType:string):Promise<void> {
 const [account]=await sql`select id,user_id,status from public.accounts where id=${accountId}`;
 if(!account||account.status!=='active')throw new DomainError(403,'account_unavailable');
 const rows=await sql`select role from public.account_roles where account_id=${accountId}`;
 const decision=resolvePermission({actor:{user_id:account.user_id,account_id:accountId,roles:['member',...rows.map(row=>row.role as Role)]},operation_type:operationType,scope_account_id:accountId});
 if(!decision.allowed)throw new DomainError(403,'operation_permission_denied');
 const mayProceedWithoutReacceptance=/^(account\.|legal\.|consent\.|notification\.|mcp\.revoke$|operation\.cancel$|operation\.reconciliation\.|project\.delete\.)/.test(operationType);
 if(mayProceedWithoutReacceptance)return;
 const [missing]=await sql`select d.id from (select distinct on(kind) * from public.legal_documents where status='published' and effective_at<=now() order by kind,effective_at desc,created_at desc,id desc) d where d.required and not exists(select 1 from public.legal_acceptances a where a.account_id=${accountId} and a.document_id=d.id and a.content_hash=d.content_hash) limit 1`;
 if(missing)throw new DomainError(403,'required_legal_acceptance');
}

export function createMutationService(db:postgres.Sql):ApiContext['mutate'] {
 return async(userId,requestId,type,key,input,run,authorize)=>{
  const idempotencyKey=z.string().min(8).max(200).parse(key);
  return db.begin(async tx=>{
   const [account]=await tx`select id from public.accounts where user_id=${userId} and status='active' for update`;
   if(!account)throw new DomainError(403,'account_unavailable');
   await assertExecutionAuthority(tx,account.id,type);
   await authorize?.(tx,account.id);
   const hash=createHash('sha256').update(JSON.stringify(input)).digest('hex');
   const [prior]=await tx`select request_hash,result from public.operations where account_id=${account.id} and operation_type=${type} and idempotency_key=${idempotencyKey}`;
   if(prior){if(prior.request_hash!==hash)throw new DomainError(409,'idempotency_conflict');return prior.result;}
   const output=await run(tx,account.id);
   const scopeInput=input as {project_id?:unknown;id?:unknown};
   const candidate=z.string().uuid().safeParse(scopeInput.project_id??scopeInput.id);
   const [project]=candidate.success?await tx`select id from public.projects where account_id=${account.id} and id=${candidate.data}`:[];
   const [operation]=await tx`insert into public.operations(account_id,project_id,operation_type,idempotency_key,request_hash,status,request_id,input_snapshot,result)
    values(${account.id},${project?.id??null},${type},${idempotencyKey},${hash},'succeeded',${requestId},${tx.json(input as postgres.JSONValue)},${tx.json(output.result as postgres.JSONValue)}) returning id`;
   await tx`insert into mw2_private.audit_events(account_id,actor_user_id,request_id,operation_id,action,target_id)
    values(${account.id},${userId},${requestId},${operation!.id},${type},${output.targetId})`;
   return output.result;
  });
 };
}
