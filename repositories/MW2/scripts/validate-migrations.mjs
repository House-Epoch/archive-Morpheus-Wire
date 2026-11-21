import {PGlite} from '@electric-sql/pglite';
import {readFile,readdir} from 'node:fs/promises';
const db=new PGlite();
try {
  await db.exec(`create role anon; create role authenticated; create schema auth; create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
    grant usage on schema auth to authenticated; grant execute on function auth.uid() to authenticated;`);
  for(const file of (await readdir('supabase/migrations')).filter(f=>f.endsWith('.sql')).sort()) {
    const sql=await readFile('supabase/migrations/'+file,'utf8');
    if(!sql.trim()) throw new Error('Empty migration: '+file);
    await db.exec(sql);
    console.log('PASS '+file);
  }
  const tables=await db.query(`select schemaname,tablename,rowsecurity from pg_tables where schemaname in ('public','mw2_private') and not rowsecurity`);
  if(tables.rows.length) throw new Error('Tables without RLS: '+tables.rows.map(t=>t.schemaname+'.'+t.tablename).join(', '));
  console.log('PASS all application tables enable RLS');
} finally {await db.close();}
