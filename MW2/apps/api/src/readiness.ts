import type {FastifyInstance} from 'fastify';
import type postgres from 'postgres';
import {readFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';

export type SchemaManifest={version:number;migrations:{version:string;file:string;sha256:string}[];tables:{schema:string;name:string;rls:boolean}[];columns:{schema:string;table:string;name:string;type:string;nullable:boolean}[];functions:{schema:string;name:string;arguments:string}[];constraints:{schema:string;table:string;name:string;type:string}[]};
let cachedManifest:Promise<{manifest:SchemaManifest;hash:string}>|undefined;
export function loadSchemaManifest(){return cachedManifest??=readFile(new URL('../../../ops/schema-manifest.json',import.meta.url),'utf8').then(text=>({manifest:JSON.parse(text) as SchemaManifest,hash:createHash('sha256').update(text).digest('hex')}));}
const key=(row:Record<string,unknown>,fields:string[])=>fields.map(field=>String(row[field])).join('|');
export async function inspectSchema(db:postgres.Sql,manifest:SchemaManifest,requireMigrationHistory:boolean) {
 const tables=await db`select n.nspname as schema,c.relname as name,c.relrowsecurity as rls from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private') and c.relkind='r'`;
 const columns=await db`select table_schema as schema,table_name as table,column_name as name,udt_name as type,is_nullable='YES' as nullable from information_schema.columns where table_schema in('public','mw2_private')`;
 const functions=await db`select n.nspname as schema,p.proname as name,pg_get_function_identity_arguments(p.oid) as arguments from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='mw2_private'`;
 const constraints=await db`select n.nspname as schema,c.relname as table,k.conname as name,k.contype as type from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private') and k.contype<>'n'`;
 const missing:string[]=[];
 for(const[expected,actual,fields,label]of [[manifest.tables,tables,['schema','name','rls'],'table'],[manifest.columns,columns,['schema','table','name','type','nullable'],'column'],[manifest.functions,functions,['schema','name','arguments'],'function'],[manifest.constraints,constraints,['schema','table','name','type'],'constraint']] as const){const observed=new Set(actual.map(row=>key(row,[...fields])));for(const row of expected)if(!observed.has(key(row,[...fields])))missing.push(`${label}:${key(row,[...fields])}`);}
 const [history]=await db`select to_regclass('supabase_migrations.schema_migrations') is not null as present`;
 const versions=history?.present?new Set((await db`select version from supabase_migrations.schema_migrations`).map(row=>row.version)):new Set<string>();
 const missingMigrations=manifest.migrations.filter(migration=>!versions.has(migration.version)).map(migration=>migration.version);
 return {ready:missing.length===0&&(!requireMigrationHistory||missingMigrations.length===0),missing_count:missing.length,missing:missing.slice(0,30),migration_history:history?.present?'available':'unavailable',migration_history_required:requireMigrationHistory,missing_migrations:missingMigrations,expected_migrations:manifest.migrations.length,expected_tables:manifest.tables.length};
}
export type ReadinessOptions={service:'api'|'worker'|'render-worker';webRoot?:string;requireWeb?:boolean;requireMigrationHistory?:boolean;requiredWorkers?:string[];dependencies?:()=>Promise<Record<string,{ready:boolean;code:string}>>;draining?:()=>boolean};
export function resolveRequiredWorkers(options:Pick<ReadinessOptions,'service'|'requiredWorkers'>,env:NodeJS.ProcessEnv=process.env){
  if(options.requiredWorkers)return options.requiredWorkers;
  if(env.MW2_REQUIRED_WORKERS!==undefined)return env.MW2_REQUIRED_WORKERS.split(',').map(kind=>kind.trim()).filter(Boolean);
  return options.service==='api'?['worker','render-worker']:[];
}
export async function checkServiceReadiness(db:postgres.Sql,options:ReadinessOptions) {
 let build:Awaited<ReturnType<typeof loadSchemaManifest>>;try{build=await loadSchemaManifest();}catch{return {ready:false,status:'not_ready',service:options.service,reason:'schema_manifest_unavailable'};}
 try{
  const schema=await inspectSchema(db,build.manifest,options.requireMigrationHistory??process.env.NODE_ENV==='production');
  const dependencies=options.dependencies?await options.dependencies():{};
  if(options.requireWeb)dependencies.web_bundle={ready:!!options.webRoot&&existsSync(join(options.webRoot,'index.html')),code:'web_build_required'};
  const workers:Record<string,{ready:boolean;fresh_instances:number}>={};
  if(schema.ready){const rows=await db`select service_kind,count(*) filter(where seen_at>now()-interval '45 seconds' and status='ready')::int as ready_instances from mw2_private.service_heartbeats where service_kind in('worker','render-worker') group by service_kind`;for(const kind of ['worker','render-worker']){const count=Number(rows.find(row=>row.service_kind===kind)?.ready_instances??0);workers[kind]={ready:count>0,fresh_instances:count};}}
  const required=resolveRequiredWorkers(options);
  const ready=schema.ready&&Object.values(dependencies).every(dependency=>dependency.ready)&&required.every(kind=>workers[kind]?.ready)&&!options.draining?.();
  return {ready,status:ready?'ready':options.draining?.()?'draining':'not_ready',service:options.service,database:'connected',schema,schema_hash:build.hash,dependencies,workers,required_workers:required,worker_evidence:'Recent service readiness heartbeat; does not assert job completion or provider success.'};
 }catch{return {ready:false,status:'not_ready',service:options.service,database:'unavailable',reason:'database_or_schema_inspection_failed'};}
}
export function registerReadinessRoutes(app:FastifyInstance,db:postgres.Sql,options:ReadinessOptions){
 let last=0,pending:Promise<Awaited<ReturnType<typeof checkServiceReadiness>>>|undefined;
 app.get('/ready',async(_request,reply)=>{if(!pending||Date.now()-last>3000){last=Date.now();pending=checkServiceReadiness(db,options);}const result=await pending;return reply.code(result.ready?200:503).send(result);});
}
