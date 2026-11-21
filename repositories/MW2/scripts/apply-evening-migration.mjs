import {readFile} from 'node:fs/promises';
import postgres from 'postgres';

const envText=await readFile(new URL('../.env',import.meta.url),'utf8');
const env=Object.fromEntries(envText.split(/\r?\n/).filter(l=>l&&!l.startsWith('#')&&l.includes('=')).map(l=>{const i=l.indexOf('=');return [l.slice(0,i),l.slice(i+1)];}));
if(!env.DATABASE_URL)throw new Error('DATABASE_URL missing');
const sql=postgres(env.DATABASE_URL,{max:1,ssl:'require',prepare:false});
const version='20260920210000';
const file='20260920210000_evening_notifications_purge.sql';
try{
  const hist=await sql`select to_regclass('supabase_migrations.schema_migrations') is not null as present`;
  if(!hist[0]?.present)throw new Error('schema_migrations missing');
  const cols=await sql`select column_name from information_schema.columns where table_schema='supabase_migrations' and table_name='schema_migrations' order by ordinal_position`;
  const existing=await sql`select version from supabase_migrations.schema_migrations where version=${version}`;
  const already=existing.length>0;
  let applied=false;
  if(!already){
    const body=await readFile(new URL('../supabase/migrations/'+file,import.meta.url),'utf8');
    await sql.unsafe(body);
    const sample=await sql`select * from supabase_migrations.schema_migrations order by version desc limit 1`;
    const row=sample[0]||{};
    const insert={version};
    if('name' in row)insert.name=file.replace(/\.sql$/,'');
    if('statements' in row)insert.statements=['-- applied via scripts/apply-evening-migration.mjs'];
    await sql`insert into supabase_migrations.schema_migrations ${sql(insert)}`;
    applied=true;
  }
  const colCheck=await sql`select
    exists(select 1 from information_schema.columns where table_schema='public' and table_name='notifications' and column_name='deliver_at') as deliver_at,
    exists(select 1 from information_schema.columns where table_schema='public' and table_name='product_updates' and column_name='scheduled_at') as scheduled_at,
    exists(select 1 from information_schema.columns where table_schema='mw2_private' and table_name='provider_reservations' and column_name='execution_multiplier') as execution_multiplier,
    exists(select 1 from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='mw2_private' and p.proname='enqueue_notification') as enqueue_fn`;
  const versions=await sql`select count(*)::int as n from supabase_migrations.schema_migrations`;
  console.log(JSON.stringify({event:'evening_migration',already,applied,columns:cols.map(c=>c.column_name),checks:colCheck[0],recorded_versions:versions[0].n,has_resend:Boolean(env.RESEND_API_KEY),port:env.PORT||null}));
}finally{await sql.end();}
