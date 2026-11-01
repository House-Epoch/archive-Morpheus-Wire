// agent: Roxy. Real PostgreSQL lifecycle exclusion, no cloud data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {PGlite} from '@electric-sql/pglite';
test('deletion locks out late writes and id reuse while other projects remain writable',async()=>{
  const db=new PGlite();
  try {
    await db.exec("create role anon;create role authenticated;create role service_role;create table sa_projects(id text primary key,owner_id text);create table sa_nodes(project_id text,id text);create table sa_runs(project_id text,id text,status text);insert into sa_projects values('project_delete','owner'),('project_keep','owner');");
    await db.exec('create table sa_graph_revisions(project_id text primary key,revision bigint,updated_at timestamptz default now());');
    await db.exec(await readFile(new URL('../../supabase/migrations/20261101063551_project_deletion_lifecycle.sql',import.meta.url),'utf8'));
    await db.exec(await readFile(new URL('../../supabase/migrations/20261101070127_deletion_graph_revision_cleanup.sql',import.meta.url),'utf8'));
    await db.exec('create trigger nodes_revision after insert or update or delete on sa_nodes for each row execute function sa_bump_graph_revision();');
    await db.exec("insert into sa_nodes values('project_delete','before');update sa_projects set deletion_started_at=now() where id='project_delete';insert into sa_project_deletions(project_id,owner_id,phase) values('project_delete','owner','cleaning');");
    await assert.rejects(db.exec("insert into sa_nodes values('project_delete','late')"),/PROJECT_DELETING/);
    await assert.rejects(db.exec("update sa_nodes set id='late' where project_id='project_delete'"),/PROJECT_DELETING/);
    await assert.rejects(db.exec("insert into sa_runs values('project_delete','late','running')"),/PROJECT_DELETING/);
    await db.exec("insert into sa_nodes values('project_keep','safe');delete from sa_nodes where project_id='project_delete';delete from sa_projects where id='project_delete';");
    await assert.rejects(db.exec("insert into sa_nodes values('project_delete','resurrected')"),/PROJECT_DELETING/);
    await assert.rejects(db.exec("insert into sa_projects(id,owner_id) values('project_delete','owner')"),/PROJECT_DELETING/);
    assert.equal((await db.query("select count(*)::int as n from sa_nodes where project_id='project_keep'")).rows[0].n,1);
    assert.equal((await db.query("select revision::int as n from sa_graph_revisions where project_id='project_keep'")).rows[0].n,1);
  } finally {await db.close();}
});
