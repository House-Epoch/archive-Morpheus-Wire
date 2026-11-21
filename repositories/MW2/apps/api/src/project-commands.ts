import { createHash } from 'node:crypto';
import type postgres from 'postgres';
import { ProductionCreateSchema,SourceCreateSchema } from '@morpheus-wire/contracts';
import { DomainError,type MutationResult } from './core.js';

async function activeProject(tx:postgres.TransactionSql,accountId:string,projectId:string,expectedRevision?:string) {
  const [project]=await tx`select id,revision_id from public.projects where id=${projectId} and account_id=${accountId} and status='active' for update`;
  if(!project)throw new DomainError(404,'project_not_found');
  if(expectedRevision&&project.revision_id!==expectedRevision)throw new DomainError(409,'revision_conflict');
  return project;
}
export async function createSourceCommand(tx:postgres.TransactionSql,accountId:string,projectId:string,raw:unknown,expectedRevision?:string):Promise<MutationResult> {
  const input=SourceCreateSchema.parse(raw);
  await activeProject(tx,accountId,projectId,expectedRevision);
  const hash=createHash('sha256').update(input.authored_text).digest('hex');
  const [source]=await tx`insert into public.sources(account_id,project_id,title,authored_text,content_hash,origin) values(${accountId},${projectId},${input.title},${input.authored_text},${hash},${input.origin}) returning *`;
  return {targetId:source!.id,result:{source}};
}
export async function createProductionCommand(tx:postgres.TransactionSql,accountId:string,projectId:string,raw:unknown,expectedRevision?:string):Promise<MutationResult> {
  const input=ProductionCreateSchema.parse(raw);
  await activeProject(tx,accountId,projectId,expectedRevision);
  const [production]=await tx`insert into public.productions(account_id,project_id,name,output_mode) values(${accountId},${projectId},${input.name},${input.output_mode}) returning *`;
  return {targetId:production!.id,result:{production}};
}
