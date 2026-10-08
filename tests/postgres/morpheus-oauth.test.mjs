// Execute the actual additive OAuth migration in isolated PostgreSQL (PGlite).
// This proves SQL/privileges/CAS; real concurrent-host RPC checks are a separate gate.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';

const migration = new URL('../../supabase/migrations/20261008193350_morpheus_oauth_record_boundary.sql', import.meta.url);
const key=(kind,id)=>({kind,key:createHash('sha256').update(id).digest('hex')});
const value=(more={})=>({schema_version:1,...more});
const future=()=>Math.floor(Date.now()/1000)+3600;

test('private OAuth records enforce SQL admission, atomic CAS, and expiry',async t=>{
  const db=await PGlite.create();
  try{
    await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
      create role public_only; grant usage on schema public to anon,authenticated,service_role,public_only;
      alter default privileges in schema public grant execute on functions to anon,authenticated,service_role;`);
    await db.exec(await readFile(migration,'utf8'));
    const commit=async(expected,writes,live=[])=>(await db.query(
      'select public.morpheus_oauth_record_commit($1::jsonb,$2::jsonb,$3::jsonb) result',
      [JSON.stringify(expected),JSON.stringify(writes),JSON.stringify(live)])).rows[0].result;
    const get=async k=>(await db.query('select public.morpheus_oauth_record_read($1,$2) result',[k.kind,k.key])).rows[0].result;
    const size=async()=>(await db.query('select count(*)::int n from morpheus_oauth.records')).rows[0].n;

    await t.test('anonymous and account roles cannot read tables or execute RPCs',async()=>{
      for(const role of ['anon','authenticated','public_only']){
        await db.exec('set role '+role);
        await assert.rejects(db.query('select * from morpheus_oauth.records'),e=>e.code==='42501');
        await assert.rejects(db.query('select public.morpheus_oauth_record_read($1,$2)',['client','a'.repeat(64)]),e=>e.code==='42501');
        await assert.rejects(commit([{...key('client','x'),revision:null}],[{...key('client','x'),payload:value()}]),e=>e.code==='42501');
        await db.exec('reset role');
      }
      assert.equal(await size(),0);
      assert.equal((await db.query("select relrowsecurity from pg_class where oid='morpheus_oauth.records'::regclass")).rows[0].relrowsecurity,true);
    });

    const client=key('client','client-one'),grant=key('grant','grant-one'),code=key('code','code-one');
    await t.test('service role can atomically create and read only observed records',async()=>{
      await db.exec('set role service_role');
      assert.equal(await commit([{...client,revision:null}],[{...client,payload:value({metadata:{client_id:'test'}})}]),true);
      assert.equal((await get(client)).revision,1);
      assert.equal(await commit([{...grant,revision:null},{...code,revision:null}],
        [{...grant,payload:value({expires_at:future(),revoked_at:null})},{...code,payload:value({expires_at:future(),consumed_at:null})}]),true);
    });

    await t.test('one code consumption wins and replay has no extra successor',async()=>{
      const one=key('access','one'),two=key('refresh','two'),other=key('access','other');
      assert.equal(await commit([{...code,revision:1},{...grant,revision:1},{...one,revision:null},{...two,revision:null}],
        [{...code,payload:value({expires_at:future(),consumed_at:1})},{...one,payload:value()},{...two,payload:value()}],[code,grant]),true);
      const before=await size();
      assert.equal(await commit([{...code,revision:1},{...grant,revision:1},{...other,revision:null}],
        [{...code,payload:value({expires_at:future(),consumed_at:2})},{...other,payload:value()}],[code,grant]),false);
      assert.equal(await size(),before);assert.equal(await get(other),null);
    });

    await t.test('revocation changes the grant revision and fences a stale redemption',async()=>{
      assert.equal(await commit([{...grant,revision:1}],[{...grant,payload:value({expires_at:future(),revoked_at:1})}]),true);
      const child=key('access','revocation-race');
      assert.equal(await commit([{...grant,revision:1},{...child,revision:null}],[{...child,payload:value()}],[grant]),false);
      assert.equal(await get(child),null);
    });

    await t.test('expired observed records cannot commit; revocation remains possible',async()=>{
      const expired=key('refresh','expired'),child=key('access','expired-child');
      assert.equal(await commit([{...expired,revision:null}],[{...expired,payload:value({expires_at:1})}]),true);
      assert.equal(await commit([{...expired,revision:1},{...child,revision:null}],
        [{...expired,payload:value({expires_at:future()})},{...child,payload:value()}],[expired]),false);
      assert.equal((await get(expired)).payload.expires_at,1);
      assert.equal(await commit([{...expired,revision:1}],[{...expired,payload:value({expires_at:1,revoked_at:1})}]),true);
    });

    await t.test('malformed revisions, keys, schema versions and duplicate identities fail',async()=>{
      const k=key('access','invalid');
      for(const revision of [true,false,0,-1,1.5,'1',{},[]]){
        await assert.rejects(commit([{...k,revision}],[{...k,payload:value()}]));
      }
      for(const payload of [{},{schema_version:null},{schema_version:'1'},{schema_version:true},[],null,{schema_version:2}]){
        await assert.rejects(commit([{...k,revision:null}],[{...k,payload}]));
      }
      await assert.rejects(commit([{kind:'unknown',key:k.key,revision:null}],[{kind:'unknown',key:k.key,payload:value()}]));
      await assert.rejects(commit([{...k,key:'bad',revision:null}],[{...k,key:'bad',payload:value()}]));
      await assert.rejects(commit([{...k,revision:null},{...k,revision:null}],[{...k,payload:value()}]));
      await assert.rejects(commit([{...k,revision:null}],[{...k,payload:value()},{...k,payload:value()}]));
      await assert.rejects(commit([{...k,revision:null}],[{...k,payload:value()}],[k]));
      await assert.rejects(commit([],[]));
      assert.equal(await get(k),null);
    });

    await t.test('oversized and invalid second writes roll back the whole transaction',async()=>{
      const a=key('access','rollback-a'),b=key('access','rollback-b');
      const before=await size();
      await assert.rejects(commit([{...a,revision:null},{...b,revision:null}],
        [{...a,payload:value()},{...b,payload:value({data:'x'.repeat(33000)})}]));
      assert.equal(await size(),before);assert.equal(await get(a),null);
      await db.exec('reset role');
      await db.exec(`create function morpheus_oauth.inject_failure() returns trigger language plpgsql as $$
        begin if new.payload->>'injected_failure'='yes' then raise exception 'isolated failure'; end if; return new; end $$;
        create trigger injected before insert on morpheus_oauth.records for each row execute function morpheus_oauth.inject_failure();`);
      await db.exec('set role service_role');
      await assert.rejects(commit([{...a,revision:null},{...b,revision:null}],
        [{...a,payload:value()},{...b,payload:value({injected_failure:'yes'})}]));
      assert.equal(await get(a),null);assert.equal(await size(),before);
    });

    await t.test('invalid request clients cannot bypass capacity; rate limit is transactional',async()=>{
      for(const client_id of [null,'', '   ',17,{},'x'.repeat(513)]){
        const k=key('request','invalid-'+JSON.stringify(client_id));
        await assert.rejects(commit([{...k,revision:null}],[{...k,payload:value({client_id})}]));
      }
      for(let i=0;i<40;i++){
        const k=key('request','bounded-'+i);
        assert.equal(await commit([{...k,revision:null}],[{...k,payload:value({client_id:'bounded'})}]),true);
      }
      const a=key('access','capacity-rollback'),b=key('request','bounded-41');
      await assert.rejects(commit([{...a,revision:null},{...b,revision:null}],
        [{...a,payload:value()},{...b,payload:value({client_id:'bounded'})}]),e=>e.code==='53300');
      assert.equal(await get(a),null);assert.equal(await get(b),null);
    });
  }finally{await db.close();}
});
