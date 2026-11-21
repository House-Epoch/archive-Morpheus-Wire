import {spawn} from 'node:child_process';
import {readFile,readdir,mkdir,writeFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {join} from 'node:path';
// This script never reads .env, DATABASE_URL or a managed database. The only
// database it can reach is a newly labeled, network-isolated local container.
const token=randomUUID(),name=`mw2-schema-restore-${token.slice(0,8)}`,events=[];let containerId;
const log=event=>{const row={time:new Date().toISOString(),...event};events.push(row);console.log(JSON.stringify(row));};
async function run(args,input){return new Promise((resolve,reject)=>{const child=spawn('docker',args,{windowsHide:true,shell:false,stdio:['pipe','pipe','pipe']});let out='',err='';child.stdout.on('data',data=>out+=String(data));child.stderr.on('data',data=>err=(err+String(data)).slice(-10000));child.on('error',()=>reject(new Error('docker_unavailable')));child.on('close',code=>code===0?resolve(out):reject(new Error(`docker_${args[0]}_failed`)));child.stdin.end(input);});}
const sql=(database,input)=>run(['exec','-i',name,'psql','--no-psqlrc','-v','ON_ERROR_STOP=1','-U','postgres','-d',database,'-At'],input);
const fingerprint=`select jsonb_build_object(
 'tables',(select jsonb_agg(row_to_json(t) order by t.schemaname,t.tablename) from (select schemaname,tablename,rowsecurity from pg_tables where schemaname in('public','mw2_private')) t),
 'columns',(select jsonb_agg(row_to_json(t) order by t.table_schema,t.table_name,t.ordinal_position) from (select table_schema,table_name,column_name,ordinal_position,column_default,is_nullable,data_type,udt_name from information_schema.columns where table_schema in('public','mw2_private')) t),
 'constraints',(select jsonb_agg(row_to_json(t) order by t.schema,t.table,t.name) from(select n.nspname as schema,c.relname as table,k.conname as name,pg_get_constraintdef(k.oid) as definition from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private')) t),
 'policies',(select jsonb_agg(row_to_json(t) order by t.schemaname,t.tablename,t.policyname) from(select * from pg_policies where schemaname in('public','mw2_private')) t),
 'functions',(select jsonb_agg(row_to_json(t) order by t.name,t.arguments) from(select p.proname as name,pg_get_function_identity_arguments(p.oid) as arguments,pg_get_functiondef(p.oid) as definition from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='mw2_private') t),
 'triggers',(select jsonb_agg(row_to_json(t) order by t.schema,t.table,t.name) from(select n.nspname as schema,c.relname as table,t.tgname as name,pg_get_triggerdef(t.oid) as definition from pg_trigger t join pg_class c on c.oid=t.tgrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private') and not t.tgisinternal) t),
 'grants',(select jsonb_agg(row_to_json(t) order by t.table_schema,t.table_name,t.grantee,t.privilege_type) from(select table_schema,table_name,grantee,privilege_type from information_schema.role_table_grants where table_schema in('public','mw2_private')) t)
);`;
try {
 containerId=(await run(['run','--detach','--network','none','--label',`mw2.schema-restore=${token}`,'--name',name,'--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_DB=mw2_schema_source','postgres:17-bookworm'])).trim();
 let ready=false;for(let attempt=0;attempt<30;attempt++){try{await run(['exec',name,'pg_isready','-U','postgres']);ready=true;break;}catch{await new Promise(resolve=>setTimeout(resolve,1000));}}if(!ready)throw new Error('isolated_postgres_not_ready');
 await sql('mw2_schema_source',`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const files=(await readdir('supabase/migrations')).filter(file=>file.endsWith('.sql')).sort();
 for(const file of files){const migration=await readFile(join('supabase/migrations',file),'utf8');if(!migration.trim())throw new Error('empty_migration');await sql('mw2_schema_source',migration);}
 log({event:'isolated_migrations_applied',count:files.length,application_records:0});
 const original=(await sql('mw2_schema_source',fingerprint)).trim();
 await run(['exec',name,'pg_dump','-U','postgres','-d','mw2_schema_source','--format=custom','--no-owner','--file=/tmp/mw2-schema.dump']);
 await run(['exec',name,'createdb','-U','postgres','mw2_schema_restored']);
 await run(['exec',name,'pg_restore','-U','postgres','--exit-on-error','--no-owner','--dbname=mw2_schema_restored','/tmp/mw2-schema.dump']);
 const restored=(await sql('mw2_schema_restored',fingerprint)).trim();if(original!==restored)throw new Error('restored_schema_fingerprint_mismatch');
 const accounts=Number((await sql('mw2_schema_restored','select count(*) from public.accounts;')).trim());if(accounts!==0)throw new Error('unexpected_application_records');
 const rls=Number((await sql('mw2_schema_restored',"select count(*) from pg_tables where schemaname in('public','mw2_private') and not rowsecurity;")).trim());if(rls!==0)throw new Error('restored_rls_missing');
 log({event:'schema_backup_restore_passed',engine:'PostgreSQL 17',migrations:files.length,schema_sha256:createHash('sha256').update(original).digest('hex'),checked:['tables','columns','constraints','RLS policies','functions','triggers','grants'],application_records:accounts,managed_database_accessed:false,storage_restore_tested:false});
}catch(error){log({event:'schema_restore_failed',code:error instanceof Error?error.message:'unknown'});process.exitCode=1;}
finally{
 if(containerId){try{const current=JSON.parse(await run(['inspect',name]))[0];if(current.Id!==containerId||current.Config.Labels['mw2.schema-restore']!==token)throw new Error('container_identity_mismatch');await run(['rm','--force',containerId]);log({event:'isolated_container_removed'});}catch{log({event:'isolated_cleanup_failed',container:name});process.exitCode=1;}}
 const output=process.argv[2];if(output){await mkdir(output,{recursive:true});const stamp=new Date().toISOString().replace(/[-:]/g,'').replace('T','-').slice(0,15);await writeFile(join(output,`${stamp}_schema-restore.log`),events.map(event=>JSON.stringify(event)).join('\n')+'\n');}
}
