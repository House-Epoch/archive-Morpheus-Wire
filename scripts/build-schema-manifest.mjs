import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir,writeFile,mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const db=new PGlite();
try {
 await db.exec(`create role anon;create role authenticated;create schema auth;create table auth.users(id uuid primary key);create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;grant usage on schema auth to authenticated;grant execute on function auth.uid() to authenticated;`);
 const migrations=[];
 for(const file of (await readdir('supabase/migrations')).filter(f=>f.endsWith('.sql')).sort()) {
  const sql=await readFile('supabase/migrations/'+file,'utf8');if(!sql.trim())throw new Error('empty_migration');
  await db.exec(sql);migrations.push({version:file.split('_')[0],file,sha256:createHash('sha256').update(sql).digest('hex')});
 }
 const tables=(await db.query(`select n.nspname as schema,c.relname as name,c.relrowsecurity as rls from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private') and c.relkind='r' order by 1,2`)).rows;
 const columns=(await db.query(`select table_schema as schema,table_name as table,column_name as name,udt_name as type,is_nullable='YES' as nullable from information_schema.columns where table_schema in('public','mw2_private') order by 1,2,ordinal_position`)).rows;
 const functions=(await db.query(`select n.nspname as schema,p.proname as name,pg_get_function_identity_arguments(p.oid) as arguments from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='mw2_private' order by 1,2,3`)).rows;
 const constraints=(await db.query(`select n.nspname as schema,c.relname as table,k.conname as name,k.contype as type from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname in('public','mw2_private') and k.contype<>'n' order by 1,2,3`)).rows;
 const manifest={version:1,migrations,tables,columns,functions,constraints};
 await mkdir('ops',{recursive:true});await writeFile('ops/schema-manifest.json',JSON.stringify(manifest,null,2)+'\n');
 console.log(JSON.stringify({event:'schema_manifest_built',migrations:migrations.length,tables:tables.length,columns:columns.length,functions:functions.length,constraints:constraints.length}));
}finally{await db.close();}
