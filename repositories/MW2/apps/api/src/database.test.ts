import { PGlite } from '@electric-sql/pglite';
import { readFile } from 'node:fs/promises';
import { beforeAll, afterAll, describe, it, expect } from 'vitest';

// Embedded PostgreSQL validates SQL semantics, not live Supabase readiness.
const db = new PGlite();
const userA = '00000000-0000-4000-8000-000000000001';
const userB = '00000000-0000-4000-8000-000000000002';
let accountA: string, accountB: string;
async function one<T extends Record<string, unknown>>(sql: string, params: unknown[] = []) {
  return (await db.query<T>(sql, params)).rows[0]!;
}
beforeAll(async () => {
  await db.exec(`create role anon; create role authenticated; create schema auth;
    create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql as $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;
    grant usage on schema auth to authenticated; grant execute on function auth.uid() to authenticated;`);
  await db.exec(await readFile(new URL('../../../supabase/migrations/20260919173250_mw2_foundation.sql', import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL('../../../supabase/migrations/20260919174538_secure_function_search_paths.sql', import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL('../../../supabase/migrations/20260919183122_knowledge_and_worker.sql', import.meta.url), 'utf8'));
  await db.exec(await readFile(new URL('../../../supabase/migrations/20260919190823_provider_reservation_recovery.sql', import.meta.url), 'utf8'));
  await db.query('insert into auth.users values ($1),($2)', [userA,userB]);
  accountA = (await one<{id:string}>('insert into accounts(user_id,display_name) values($1,$2) returning id',[userA,'A'])).id;
  accountB = (await one<{id:string}>('insert into accounts(user_id,display_name) values($1,$2) returning id',[userB,'B'])).id;
  await db.query('insert into projects(account_id,name) values($1,$2),($3,$4)',[accountA,'A story',accountB,'B story']);
});
afterAll(async () => { await db.close(); });

describe('MW2 database security and durability', () => {
  it('exposes knowledge reads only to authenticated owners and keeps provider evidence private',async()=>{
    await db.exec('set role anon');
    try{await expect(db.query('select * from entities')).rejects.toThrow(/permission denied/);}finally{await db.exec('reset role');}
    await db.exec('set role authenticated');
    try{
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userA]);
      expect((await db.query('select * from entities')).rows).toEqual([]);
      await expect(db.query('select * from mw2_private.provider_calls')).rejects.toThrow(/permission denied/);
      await expect(db.query('delete from entities')).rejects.toThrow(/permission denied/);
    }finally{await db.exec('reset role');}
  });
  it('preserves source revision text against in-place edits',async()=>{
    const p=await one<{id:string}>('select id from projects where account_id=$1',[accountA]);
    const source=await one<{id:string}>("insert into sources(account_id,project_id,title,authored_text,content_hash) values($1,$2,'Unit source','Original',repeat('a',64)) returning id",[accountA,p.id]);
    await expect(db.query("update sources set authored_text='Changed' where id=$1",[source.id])).rejects.toThrow(/immutable/);
  });
  it('RLS restricts reads to the signed-in active account; direct writes fail', async () => {
    await db.exec('set role authenticated');
    try {
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userA]);
      const projects = await db.query<{name:string}>('select name from projects');
      expect(projects.rows.map(p => p.name)).toEqual(['A story']);
      await expect(db.query('insert into projects(account_id,name) values($1,$2)',[accountA,'Bypass'])).rejects.toThrow(/permission denied/);
    } finally { await db.exec('reset role'); }
  });
  it('denies anonymous reads', async () => {
    await db.exec('set role anon');
    try { await expect(db.query('select * from projects')).rejects.toThrow(/permission denied/); }
    finally { await db.exec('reset role'); }
  });
  it('prevents cross-account production references', async () => {
    const p = await one<{id:string}>('select id from projects where account_id=$1',[accountA]);
    await expect(db.query("insert into productions(account_id,project_id,name,output_mode) values($1,$2,'Invalid','comic')",[accountB,p.id])).rejects.toThrow(/foreign key/);
  });
  it('closure fences existing JWT account reads', async () => {
    await db.query("update accounts set status='closing' where id=$1",[accountB]);
    await db.exec('set role authenticated');
    try {
      await db.query("select set_config('request.jwt.claim.sub',$1,false)",[userB]);
      expect((await db.query('select * from projects')).rows).toHaveLength(0);
    } finally { await db.exec('reset role'); }
  });
  it('reclaims expired jobs and rejects stale worker publication', async () => {
    const op = await one<{id:string}>("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'test','job-test-1',repeat('a',64),'queued',gen_random_uuid()) returning id",[accountA]);
    await db.query('insert into mw2_private.jobs(account_id,operation_id) values($1,$2)',[accountA,op.id]);
    const first = await one<{id:string;lease_token:string}>('select * from mw2_private.claim_job()');
    await db.query("update mw2_private.jobs set lease_until=now()-interval '1 second' where id=$1",[first.id]);
    const second = await one<{id:string;lease_token:string}>('select * from mw2_private.claim_job()');
    expect(second.lease_token).not.toEqual(first.lease_token);
    expect((await one<{ok:boolean}>("select mw2_private.finish_job($1,$2,'{}') as ok",[first.id,first.lease_token])).ok).toBe(false);
    expect((await one<{ok:boolean}>("select mw2_private.finish_job($1,$2,'{}') as ok",[second.id,second.lease_token])).ok).toBe(true);
    expect((await one<{status:string}>('select status from operations where id=$1',[op.id])).status).toBe('succeeded');
  });
  it('reserves once, rejects overspending and protects ledger evidence', async () => {
    await db.query("insert into ledger_entries(account_id,amount_millicredits,basis,business_event_id) values($1,1000,'promotion','test-grant')",[accountA]);
    const a = await one<{id:string}>("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'test','reserve-a',repeat('a',64),'queued',gen_random_uuid()) returning id",[accountA]);
    const b = await one<{id:string}>("insert into operations(account_id,operation_type,idempotency_key,request_hash,status,request_id) values($1,'test','reserve-b',repeat('b',64),'queued',gen_random_uuid()) returning id",[accountA]);
    const held = await one('select mw2_private.reserve_credit($1,$2,700) as id',[accountA,a.id]);
    expect(await one('select mw2_private.reserve_credit($1,$2,700) as id',[accountA,a.id])).toEqual(held);
    await expect(db.query('select mw2_private.reserve_credit($1,$2,400)',[accountA,b.id])).rejects.toThrow(/insufficient credit/);
    await expect(db.query('update ledger_entries set amount_millicredits=9000')).rejects.toThrow(/immutable/);
    await expect(db.query('select mw2_private.settle_credit($1,800,$2)',[held.id,'usage-test'])).rejects.toThrow(/exceeded/);
    expect((await one<{ok:boolean}>('select mw2_private.settle_credit($1,500,$2) as ok',[held.id,'usage-test'])).ok).toBe(true);
    expect((await one<{ok:boolean}>('select mw2_private.settle_credit($1,500,$2) as ok',[held.id,'usage-test'])).ok).toBe(false);
    await expect(db.query('select mw2_private.settle_credit($1,600,$2)',[held.id,'usage-test'])).rejects.toThrow(/settlement conflict/);
    expect((await one<{balance:number}>('select sum(amount_millicredits)::int as balance from ledger_entries where account_id=$1',[accountA])).balance).toBe(500);
    await expect(db.query("insert into ledger_entries(account_id,amount_millicredits,basis,business_event_id) values($1,1000,'promotion','test-grant')",[accountA])).rejects.toThrow(/unique/);
  });
});
