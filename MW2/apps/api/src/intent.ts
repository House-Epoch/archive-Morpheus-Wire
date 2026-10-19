import {createHash,randomUUID} from 'node:crypto';
import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {z} from 'zod';
import {IntentProposalSchema,SaveIntentSchema,resolveStylePrefix} from '@morpheus-wire/contracts';
import {DomainError,type ApiContext} from './core.js';
const idOf=(params:unknown)=>z.object({id:z.string().uuid()}).parse(params).id;
const digest=(value:unknown)=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
export function registerIntentRoutes(app:FastifyInstance,{db,actor,account,mutate}:ApiContext){
 async function project(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string,write=false){
  const [p]=await sql`select id from projects where id=${id} and account_id=${a} and status in ${sql(write?['active']:['active','archived'])}`;
  if(!p)throw new DomainError(404,'project_not_found');
 }
 async function impact(sql:postgres.Sql|postgres.TransactionSql,id:string,a:string){
  const scenes=await sql`select id,revision_id,production_id from staging_scenes where project_id=${id} and account_id=${a} order by id`;
  const storyboards=await sql`select id,revision_id,production_id from storyboards where project_id=${id} and account_id=${a} order by id`;
  const moments=await sql`select id,revision_id,production_id from moments where project_id=${id} and account_id=${a} order by revision_id`;
  return {scenes,storyboards,moments};
 }
 app.get('/projects/:id/intent',async req=>{
  const id=idOf(req.params),a=await account(actor(req)); await project(db,id,a.id);
  const [intent]=await db`select * from project_intents where project_id=${id} and account_id=${a.id}`;
  const history=await db`select revision_id,intent,resolved_style_prefix,created_at from project_intent_revisions where project_id=${id} and account_id=${a.id} order by created_at desc limit 100`;
  return {intent:intent??null,history};
 });
 app.post('/projects/:id/intent/proposal',async req=>{
  const id=idOf(req.params),a=await account(actor(req)),input=IntentProposalSchema.parse(req.body);await project(db,id,a.id,true);
  const [prior]=await db`select revision_id from project_intents where project_id=${id} and account_id=${a.id}`;
  if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'revision_conflict');
  const manifest=await impact(db,id,a.id);
  return {impact:manifest,impact_token:digest({project_id:id,account_id:a.id,...input,manifest}),resolved_style_prefix:resolveStylePrefix(input.intent),generation_cost_usd:0};
 });
 app.put('/projects/:id/intent',async req=>{
  const id=idOf(req.params),input=SaveIntentSchema.parse(req.body);
  return mutate(actor(req),req.id,'project.intent.update',req.headers['idempotency-key'],{id,...input},async(tx,a)=>{
   await project(tx,id,a,true);
   const [prior]=await tx`select id,revision_id from project_intents where project_id=${id} and account_id=${a} for update`;
   if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'revision_conflict');
   const manifest=await impact(tx,id,a);
   if(digest({project_id:id,account_id:a,expected_revision_id:input.expected_revision_id,intent:input.intent,manifest})!==input.impact_token)throw new DomainError(409,'style_impact_changed');
   const prefix=resolveStylePrefix(input.intent),revision=randomUUID(),payload=tx.json(input.intent);
   const [intent]=prior?await tx`update project_intents set revision_id=${revision},intent=${payload},resolved_style_prefix=${prefix},updated_at=now() where id=${prior.id} returning *`:await tx`insert into project_intents(account_id,project_id,revision_id,intent,resolved_style_prefix) values(${a},${id},${revision},${payload},${prefix}) returning *`;
   await tx`insert into project_intent_revisions(revision_id,account_id,project_id,intent_id,intent,resolved_style_prefix,impact_manifest,actor_user_id) values(${revision},${a},${id},${intent!.id},${payload},${prefix},${tx.json(manifest as unknown as postgres.JSONValue)},${actor(req)})`;
   return {targetId:intent!.id,result:{intent}};
  });
 });
}
