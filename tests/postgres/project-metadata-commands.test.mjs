// Actual proposed SQL in isolated PostgreSQL (PGlite 0.5.8), with real roles,
// RLS, triggers and transaction rollback. This is not a hosted/OAuth proof.
//
// The fixture copies the relevant predecessor tables/defaults/FKs/policies from:
// 20260415080000_user_projects.sql; 20260415180000_screenwire_persistence.sql;
// 20260501050000_fix_project_member_recursion.sql; and the compatibility views
// from 20260527110000_morpheuswire_remaining_relation_renames.sql. auth.users is
// reduced to its referenced UUID key. auth.uid/role simulate verified claims;
// they do not validate JWTs. Later unrelated schema/approval guards are not
// replaced by this fixture: run the existing full-chain/checkpoint tests too.
//
// PGlite has one backend connection. All calls here are deliberately sequential.
// Promise.all would queue calls, not prove advisory/row-lock races or deadlocks.
// Independent-session PostgreSQL tests remain a rollout gate (see final TODO).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile, mkdtemp, rm} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createHash, randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {citext} from '@electric-sql/pglite/contrib/citext';

const migration = name => readFile(new URL('../../supabase/migrations/' + name, import.meta.url), 'utf8');
const schemaMigration = '20261008210000_project_metadata_commands.sql';
const activationMigration = '20261008210100_project_metadata_commands_activation.sql';
const rpcSignature = 'public.morpheuswire_rename_project(text,uuid,uuid,bigint,text)';
const receiptTable = 'public.morpheuswire_project_metadata_commands';
const MAX = 9007199254740991;
const receiptFields = ['schema_version','command_id','project_id','command_type','request_sha256',
  'expected_metadata_revision','applied_metadata_revision','name','committed_at'].sort();
const canonicalGuard = `create trigger project_metadata_guard before insert or update
  on public.user_projects for each row execute function public.morpheuswire_guard_project_metadata()`;
const mirrorGuard = `create trigger project_metadata_mirror_guard before insert or update
  on public.morpheuswire_projects for each row execute function public.morpheuswire_guard_project_metadata_mirror()`;

const predecessorSchema = new URL('./project-metadata-schema.sql', import.meta.url);

function requestHash(f, name, revision=0, command=f.command) {
  return createHash('sha256').update(['morpheus.project.rename/v1', f.owner, command,
    f.project, String(revision), name].join('\u001f'), 'utf8').digest('hex');
}
function without(value, fields) {
  return Object.fromEntries(Object.entries(value).filter(([key]) => !fields.includes(key)));
}
async function rejected(promise, code, message, details) {
  await assert.rejects(promise, error => {
    assert.equal(error.code, code);
    if (message) assert.equal(error.message, message);
    if (details !== undefined) assert.deepEqual(JSON.parse(error.detail), details);
    return true;
  });
}

test('project metadata staged activation, ownership, CAS, receipts and compatibility guards', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'morpheus-project-metadata-'));
  let db = await PGlite.create(directory, {extensions:{citext}});
  const asRole = async (role, action, {subject='', claim=role}={}) => {
    assert.ok(['anon','authenticated','service_role','public_only','restricted_mirror_writer'].includes(role));
    await db.exec('set role ' + role);
    try {
      await db.query("select set_config('request.jwt.claim.role',$1,false),set_config('request.jwt.claim.sub',$2,false)", [claim,subject]);
      return await action();
    } finally {
      await db.exec('reset role');
      await db.query("select set_config('request.jwt.claim.role','',false),set_config('request.jwt.claim.sub','',false)");
    }
  };
  const rawRename = (f, {name='Accepted name', revision=0, command=f.command, owner=f.owner, project=f.project}={}) =>
    db.query('select public.morpheuswire_rename_project($1::text,$2::uuid,$3::uuid,$4::bigint,$5::text) result',
      [project,owner,command,revision,name]).then(result => result.rows[0].result);
  const rename = (f, options={}) => asRole('service_role', () => rawRename(f,options));
  const seed = async ({owner=randomUUID(), project='project_'+randomUUID().replaceAll('-',''), name='Original name',
    summary={creationContract:{state:'ready',inputs:{name:'Original name'}}}, mirror=true,
    mirrorOwner=owner, mirrorName=name}={}) => {
    await db.query('insert into auth.users(id) values($1) on conflict do nothing', [owner]);
    if (mirrorOwner && mirrorOwner !== owner) await db.query('insert into auth.users(id) values($1) on conflict do nothing',[mirrorOwner]);
    await db.query(`insert into public.user_projects
      (id,owner_user_id,owner_email,name,description,concept,manifest_summary,cover_image_url,storage_prefix)
      values($1,$2,'owner@example.test',$3,'Preserved description',$4::jsonb,$5::jsonb,'https://media.example.test/cover',$6)`,
      [project,owner,name,JSON.stringify({sourceText:'Existing Story Atom premise.'}),JSON.stringify(summary),owner+'/'+project]);
    if (mirror) await db.query(`insert into public.morpheuswire_projects
      (id,slug,name,manifest_project_id,owner_user_id,storage_prefix,metadata)
      values($1,$1,$2,$3,$4,$5,'{"existing":"preserved"}')`,
      [project,mirrorName,'sw_lg_'+project,mirrorOwner,owner+'/'+project]);
    return {project,owner,name,command:randomUUID()};
  };
  const row = async (table, id) => (await db.query(`select to_jsonb(p) value from ${table} p where id=$1`,[id])).rows[0]?.value ?? null;
  const commands = async f => (await db.query(`select to_jsonb(c) value from ${receiptTable} c
    where project_id=$1 order by applied_metadata_revision`,[f.project])).rows.map(r => r.value);
  const state = async f => ({canonical:await row('public.user_projects',f.project),
    mirror:await row('public.morpheuswire_projects',f.project),commands:await commands(f)});
  let accepted, firstReceipt, beforeActivation;
  try {
    await db.exec(await readFile(predecessorSchema, 'utf8'));
    accepted = await seed();
    beforeActivation = {canonical:await row('public.user_projects',accepted.project),
      mirror:await row('public.morpheuswire_projects',accepted.project)};
    await db.exec(await migration(schemaMigration));

    await t.test('additive schema preserves every existing field and accepts no command before activation', async () => {
      const after = await state(accepted);
      assert.deepEqual(without(after.canonical,['metadata_revision']), beforeActivation.canonical);
      assert.equal(after.canonical.metadata_revision,0);
      assert.deepEqual(after.mirror,beforeActivation.mirror);
      assert.deepEqual(after.commands,[]);
      await rejected(rename(accepted),'PT503','project_metadata_contract_unavailable');
      assert.deepEqual(await state(accepted),after);
      assert.equal((await db.query(`select count(*)::int n from pg_trigger
        where tgname in ('project_metadata_guard','project_metadata_mirror_guard')`)).rows[0].n,0);
      // Old writers still function during stage 1; the new revisioned writer does not.
      await asRole('service_role', () => db.query('update public.user_projects set description=$2 where id=$1',
        [accepted.project,'Staged deploy may still update unrelated metadata']));
    });

    await t.test('partial activation is refused, and both guards are activated together', async () => {
      await db.exec(canonicalGuard);
      await rejected(rename(accepted),'PT503','project_metadata_contract_unavailable');
      await db.exec('drop trigger project_metadata_guard on public.user_projects');
      await db.exec(mirrorGuard);
      await rejected(rename(accepted),'PT503','project_metadata_contract_unavailable');
      await db.exec('drop trigger project_metadata_mirror_guard on public.morpheuswire_projects');
      await db.exec(await migration(activationMigration));
      const rows = (await db.query(`select tgname,tgtype,tgenabled from pg_trigger
        where tgname in ('project_metadata_guard','project_metadata_mirror_guard') order by tgname`)).rows;
      assert.equal(rows.length,2); for (const r of rows) {assert.equal(r.tgtype,23);assert.equal(r.tgenabled,'O');}
    });

    await t.test('grants deny PUBLIC/client RPC and journal access while service can only read receipts directly', async () => {
      for (const role of ['anon','authenticated','public_only','service_role']) {
        const grants = (await db.query(`select has_function_privilege($1,$2,'EXECUTE') rpc,
          has_table_privilege($1,$3,'SELECT') read,
          has_table_privilege($1,$3,'INSERT,UPDATE,DELETE,TRUNCATE') write`,[role,rpcSignature,receiptTable])).rows[0];
        assert.equal(grants.rpc,role==='service_role');assert.equal(grants.read,role==='service_role');assert.equal(grants.write,false);
        if (role!=='service_role') await asRole(role,async()=>{
          await rejected(rawRename(accepted),'42501');
          await rejected(db.query('select * from '+receiptTable),'42501');
        },{subject:accepted.owner,claim:'service_role'});
      }
      await asRole('service_role',async()=>{
        await rejected(db.query('delete from '+receiptTable),'42501');
        await rejected(db.query(`update ${receiptTable} set name='forged'`),'42501');
      });
      await rejected(asRole('service_role',()=>rawRename(accepted),{claim:'authenticated'}),'42501','project_metadata_service_required');
      await rejected(rawRename(accepted),'42501','project_metadata_service_required');
      assert.equal((await db.query('select relrowsecurity from pg_class where oid=$1::regclass',[receiptTable])).rows[0].relrowsecurity,true);
      assert.equal((await db.query(`select count(*)::int n from pg_constraint
        where conrelid=$1::regclass and contype='f'`,[receiptTable])).rows[0].n,0);
    });

    await t.test('first command atomically changes only display metadata and freezes its complete receipt', async () => {
      const before = await state(accepted);
      const result = await rename(accepted,{name:'Accepted title'});
      firstReceipt = result.receipt;
      assert.deepEqual(Object.keys(result).sort(),['envelope_schema_version','replayed','receipt','current','current_matches_receipt'].sort());
      assert.equal(result.envelope_schema_version,1);assert.equal(result.replayed,false);assert.equal(result.current_matches_receipt,true);
      assert.deepEqual(Object.keys(firstReceipt).sort(),receiptFields);
      assert.equal(firstReceipt.schema_version,1);assert.equal(firstReceipt.command_type,'project.rename');
      assert.equal(firstReceipt.command_id,accepted.command);assert.equal(firstReceipt.project_id,accepted.project);
      assert.equal(firstReceipt.name,'Accepted title');assert.equal(firstReceipt.expected_metadata_revision,0);
      assert.equal(firstReceipt.applied_metadata_revision,1);
      assert.equal(firstReceipt.request_sha256,requestHash(accepted,'Accepted title'));
      assert.ok(Number.isFinite(Date.parse(firstReceipt.committed_at)));
      const after=await state(accepted);
      assert.equal(after.canonical.name,'Accepted title');assert.equal(after.mirror.name,'Accepted title');
      assert.equal(after.canonical.metadata_revision,1);assert.equal(after.commands.length,1);
      assert.deepEqual(without(after.canonical,['name','metadata_revision','updated_at']),without(before.canonical,['name','metadata_revision','updated_at']));
      assert.deepEqual(without(after.mirror,['name','updated_at']),without(before.mirror,['name','updated_at']));
      assert.equal(after.commands[0].previous_name,before.canonical.name);
      assert.deepEqual(result.current,{project_id:accepted.project,name:'Accepted title',metadata_revision:1,updated_at:after.canonical.updated_at});
    });

    await t.test('lost acknowledgement replay returns the same receipt without touching either row', async () => {
      const before=await state(accepted);
      const result=await rename(accepted,{name:'Accepted title'});
      assert.equal(result.replayed,true);assert.equal(result.current_matches_receipt,true);
      assert.deepEqual(result.receipt,firstReceipt);assert.deepEqual(await state(accepted),before);
    });

    await t.test('a distinct stale command loses CAS and discloses only the current metadata revision', async () => {
      const before=await state(accepted);
      await rejected(rename(accepted,{name:'Stale title',command:randomUUID()}),
        'PT409','project_metadata_conflict',{metadata_revision:1});
      assert.deepEqual(await state(accepted),before);
    });

    await t.test('command identities cannot be rebound to a name, revision, or another owned project', async () => {
      const other=await seed({owner:accepted.owner});
      const before=await state(accepted),otherBefore=await state(other);
      for(const options of [{name:'Different title'}, {name:'Accepted title',revision:1},
        {name:'Accepted title',project:other.project}]) {
        await rejected(rename(accepted,options),'PT409','project_command_identity_conflict');
      }
      assert.deepEqual(await state(accepted),before);assert.deepEqual(await state(other),otherBefore);
    });

    await t.test('current ownership is checked before replay, and account RLS still hides foreign projects', async () => {
      const other=await seed();
      for(const options of [{owner:other.owner,name:'Accepted title'},{project:'project_missing',name:'Accepted title'}])
        await rejected(rename(accepted,options),'PT404','project_not_found');
      await asRole('authenticated',async()=>{
        assert.equal((await db.query('select id from public.user_projects where id=$1',[accepted.project])).rows.length,0);
        assert.equal((await db.query('update public.user_projects set description=$2 where id=$1 returning id',[accepted.project,'forged'])).rows.length,0);
      },{subject:other.owner});
      await asRole('authenticated',async()=>{
        assert.equal((await db.query('select id from public.user_projects where id=$1',[accepted.project])).rows.length,1);
        await rejected(db.query('update public.user_projects set name=$2 where id=$1',[accepted.project,'bypass']),
          '42501','project_metadata_command_required');
      },{subject:accepted.owner});
    });

    await t.test('later edits and same-value commands retain an earlier immutable receipt', async () => {
      const second=await rename(accepted,{name:'Later title',revision:1,command:randomUUID()});
      const third=await rename(accepted,{name:'Later title',revision:2,command:randomUUID()});
      assert.equal(second.receipt.applied_metadata_revision,2);assert.equal(third.receipt.applied_metadata_revision,3);
      const before=await state(accepted);
      const replay=await rename(accepted,{name:'Accepted title'});
      assert.deepEqual(replay.receipt,firstReceipt);assert.equal(replay.current.name,'Later title');
      assert.equal(replay.current.metadata_revision,3);assert.equal(replay.current_matches_receipt,false);
      assert.deepEqual(await state(accepted),before);
    });

    await t.test('UTF-8 hashes match independently computed Unicode bytes without NFC normalization', async () => {
      const f=await seed();let revision=0;const digests=[];
      for(const name of ['Café 🌙 雪','Cafe\u0301 🌙 雪','\u00a0title\u00a0','\u2003title\u2003','👨‍👩‍👧‍👦', '😀'.repeat(256)]) {
        const command=randomUUID();
        const result=await rename(f,{name,revision,command});
        assert.equal(result.receipt.name,name);
        assert.equal(result.receipt.request_sha256,requestHash(f,name,revision,command));
        digests.push(result.receipt.request_sha256);revision++;
      }
      assert.notEqual(digests[0],digests[1]);
      assert.equal((await state(f)).canonical.metadata_revision,6);
    });

    await t.test('invalid normalized names, identifiers, nulls and unsafe revisions fail before any receipt', async () => {
      const f=await seed(),before=await state(f);
      for(const name of [null,'',' padded','padded ',' ', 'x'.repeat(257),'😀'.repeat(257),
        ...[1,9,10,13,31,127].map(n=>'bad'+String.fromCodePoint(n)+'name')])
        await rejected(rename(f,{name}),'PT400','project_metadata_command_invalid');
      for(const revision of [null,-1,MAX])
        await rejected(rename(f,{revision}),'PT400','project_metadata_command_invalid');
      for(const project of [null,'','/escape','a/b','bad\n','a'.repeat(201)])
        await rejected(rename(f,{project}),'PT400','project_metadata_command_invalid');
      await rejected(rename(f,{owner:null}),'PT400','project_metadata_command_invalid');
      await rejected(rename(f,{command:null}),'PT400','project_metadata_command_invalid');
      assert.deepEqual(await state(f),before);
      // SQL type casts reject booleans/fractional bigint parameters before the
      // function; Python service tests cover bool/int/UUID canonical shape.
    });

    await t.test('legacy projects work; incomplete or malformed present creation contracts do not', async () => {
      const legacy=await seed({summary:{legacy:true}});
      assert.equal((await rename(legacy)).receipt.applied_metadata_revision,1);
      for(const creationContract of [null,false,'ready',[],{}, {state:'creating'},{state:null},{state:true}]) {
        const f=await seed({summary:{creationContract}}),before=await state(f);
        await rejected(rename(f),'PT409','project_creation_not_ready');
        assert.deepEqual(await state(f),before);
      }
    });

    await t.test('missing or foreign-owned compatibility rows fail, while a legacy null owner is accepted', async () => {
      for(const options of [{mirror:false},{mirrorOwner:randomUUID()}]) {
        const f=await seed(options),before=await state(f);
        await rejected(rename(f),'PT409','project_mirror_reconciliation_required');
        assert.deepEqual(await state(f),before);
      }
      const f=await seed({mirrorOwner:null});
      assert.equal((await rename(f)).receipt.applied_metadata_revision,1);
      assert.equal((await state(f)).mirror.owner_user_id,null);
    });

    await t.test('a fake marker never authorizes direct canonical writes and nonzero inserts are refused', async () => {
      const f=await seed(),before=await state(f);
      await asRole('service_role',async()=>{
        await db.query("select set_config('morpheuswire.project_metadata_command','on',false)");
        try {
          await rejected(db.query('update public.user_projects set name=$2,metadata_revision=1 where id=$1',[f.project,'forged']),
            '42501','project_metadata_command_required');
          await rejected(db.query('update public.user_projects set metadata_revision=1 where id=$1',[f.project]),
            '42501','project_metadata_command_required');
          await rejected(db.query(`insert into public.user_projects(id,owner_user_id,owner_email,name,metadata_revision)
            values($1,$2,'test@example.test','forged',1)`,['project_'+randomUUID(),f.owner]),
            '42501','project_metadata_initial_revision_invalid');
        } finally {await db.query("select set_config('morpheuswire.project_metadata_command','',false)");}
      });
      // Even another action running as the migration/function owner needs a
      // matching receipt; the marker alone is not a capability.
      await db.query("select set_config('morpheuswire.project_metadata_command','on',false)");
      try {
        await rejected(db.query('update public.user_projects set name=$2,metadata_revision=1 where id=$1',[f.project,'forged']),
          '42501','project_metadata_receipt_required');
      } finally {await db.query("select set_config('morpheuswire.project_metadata_command','',false)");}
      assert.deepEqual(await state(f),before);
    });

    await t.test('unrelated worker/client updates and same-input incomplete creation retries still work', async () => {
      const f=await seed({summary:{creationContract:{state:'creating'}}});
      await asRole('service_role',async()=>{
        await db.query(`insert into public.user_projects(id,owner_user_id,owner_email,name,progress)
          values($1,$2,'owner@example.test',$3,37)
          on conflict(id) do update set name=excluded.name,progress=excluded.progress`,[f.project,f.owner,f.name]);
        await db.query(`update public.user_projects set status='running',cover_image_url=$2 where id=$1`,[f.project,'https://media.example.test/new']);
      });
      await asRole('authenticated',()=>db.query('update public.user_projects set description=$2 where id=$1',[f.project,'Owner description']),{subject:f.owner});
      const result=await state(f);
      assert.equal(result.canonical.metadata_revision,0);assert.equal(result.canonical.progress,37);
      assert.equal(result.canonical.status,'running');assert.equal(result.canonical.description,'Owner description');
      assert.equal(result.commands.length,0);
    });

    await t.test('stale compatibility UPDATE and ON CONFLICT upsert preserve the accepted name and apply other fields', async () => {
      const f=await seed();await rename(f,{name:'Canonical accepted name'});
      const canonicalBefore=(await state(f)).canonical;
      await asRole('service_role',async()=>{
        await db.query(`update public.morpheuswire_projects set name='stale direct name',status='running' where id=$1`,[f.project]);
        await db.query(`insert into public.morpheuswire_projects(id,slug,name,owner_user_id,storage_prefix,metadata)
          values($1,$1,'stale retry name',$2,$3,'{"retry":"preserved"}')
          on conflict(id) do update set name=excluded.name,metadata=excluded.metadata`,[f.project,f.owner,f.owner+'/'+f.project]);
        await db.query(`update public.screenwire_projects set name='stale legacy view',status='ready' where id=$1`,[f.project]);
      });
      const after=await state(f);
      assert.equal(after.mirror.name,'Canonical accepted name');assert.equal(after.mirror.status,'ready');
      assert.deepEqual(after.mirror.metadata,{retry:'preserved'});assert.deepEqual(after.canonical,canonicalBefore);
      assert.equal(after.commands.length,1);
      // A pre-cutover canonical create retry must be fixed in application code:
      // it cannot silently overwrite a renamed project after activation.
      await rejected(asRole('service_role',()=>db.query(`insert into public.user_projects
        (id,owner_user_id,owner_email,name,status) values($1,$2,'owner@example.test','Original name','onboarding')
        on conflict(id) do update set name=excluded.name,status=excluded.status`,[f.project,f.owner])),
        '42501','project_metadata_command_required');
      assert.deepEqual(await state(f),after);
    });

    await t.test('compatibility INSERT copies the canonical name and non-owned project behavior remains intact', async () => {
      const f=await seed({mirror:false});
      await asRole('service_role',()=>db.query(`insert into public.morpheuswire_projects(id,name,storage_prefix,owner_user_id)
        values($1,'wrong hydration name',$2,$3)`,[f.project,f.owner+'/'+f.project,f.owner]));
      assert.equal((await state(f)).mirror.name,f.name);
      const id='unowned_'+randomUUID();
      await asRole('service_role',async()=>{
        await db.query('insert into public.morpheuswire_projects(id,name,storage_prefix) values($1,$2,$1)',[id,'Local existing project']);
        await db.query('update public.morpheuswire_projects set name=$2 where id=$1',[id,'Local updated project']);
      });
      assert.equal((await row('public.morpheuswire_projects',id)).name,'Local updated project');
    });

    await t.test('RLS-hidden canonical rows cannot be mistaken for non-owned projects by a new mirror writer', async () => {
      const f=await seed(),before=await state(f);
      // Deliberately simulate future policy drift without granting BYPASSRLS.
      await db.exec(`grant select on public.user_projects to restricted_mirror_writer;
        grant select,insert,update on public.morpheuswire_projects to restricted_mirror_writer;
        create policy fixture_mirror_writer on public.morpheuswire_projects
        for all to restricted_mirror_writer using(true) with check(true)`);
      try {
        await asRole('restricted_mirror_writer',async()=>{
          assert.equal((await db.query('select id from public.user_projects where id=$1',[f.project])).rows.length,0);
          await rejected(db.query('update public.morpheuswire_projects set name=$2 where id=$1',[f.project,'RLS-hidden overwrite']),
            '42501','project_metadata_mirror_server_writer_required');
          // Unrelated writes return before the canonical visibility check.
          await db.query('update public.morpheuswire_projects set status=$2 where id=$1',[f.project,'ordinary progress']);
        });
      } finally {await db.exec('drop policy fixture_mirror_writer on public.morpheuswire_projects');}
      const after=await state(f);assert.deepEqual(after.canonical,before.canonical);
      assert.equal(after.mirror.name,before.mirror.name);assert.equal(after.mirror.status,'ordinary progress');
    });

    await t.test('canonical/mirror failures, suppressed updates and outer rollback leave no accepted receipt', async () => {
      for(const target of ['canonical','mirror_raise','mirror_suppress','mirror_rewrite']) {
        const f=await seed(),before=await state(f);
        const table=target==='canonical'?'public.user_projects':'public.morpheuswire_projects';
        const action=target==='mirror_suppress'?'return null;':target==='mirror_rewrite'?'new.name:=old.name; return new;':
          "raise exception 'isolated injected failure' using errcode='P0001';";
        await db.exec(`create function public.fixture_metadata_failure() returns trigger language plpgsql as $$
          begin ${action} end $$;
          create trigger zzzz_fixture_metadata_failure before update on ${table}
          for each row execute function public.fixture_metadata_failure()`);
        try {
          if(target==='canonical'||target==='mirror_raise') await rejected(rename(f),'P0001','isolated injected failure');
          else await rejected(rename(f),'42501','project_metadata_mirror_write_unconfirmed');
          assert.deepEqual(await state(f),before);
        } finally {await db.exec(`drop trigger zzzz_fixture_metadata_failure on ${table};drop function public.fixture_metadata_failure()`);}
        // The same command is safe to retry after a confirmed database rollback.
        assert.equal((await rename(f)).replayed,false);assert.equal((await commands(f)).length,1);
      }
      const f=await seed(),before=await state(f);
      await asRole('service_role',async()=>{
        await db.exec('begin');
        try {assert.equal((await rawRename(f)).replayed,false);} finally {await db.exec('rollback');}
      });
      assert.deepEqual(await state(f),before);
    });

    await t.test('deleting/recreating a project cannot reset revisions under retained receipts', async () => {
      const f=await seed();await rename(f);const history=await commands(f);
      await asRole('authenticated',()=>db.query('delete from public.user_projects where id=$1',[f.project]),{subject:f.owner});
      assert.deepEqual(await commands(f),history);
      await db.query(`insert into public.user_projects(id,owner_user_id,owner_email,name)
        values($1,$2,'owner@example.test','Recreated baseline')`,[f.project,f.owner]);
      const before=await state(f);
      await rejected(rename(f),'PT409','project_metadata_reconciliation_required');
      await rejected(rename(f,{command:randomUUID()}),'PT409','project_metadata_reconciliation_required');
      assert.deepEqual(await state(f),before);
    });

    await t.test('history heads must match both current revision and name, not just a command UUID', async () => {
      for(const fault of ['missing_history','name_drift','revision_drift']) {
        const f=await seed();await rename(f);
        // Privileged fixture corruption simulates incomplete recovery. These
        // operations are not granted to the application/service role.
        if(fault==='missing_history') await db.query(`delete from ${receiptTable} where project_id=$1`,[f.project]);
        else {
          await db.exec('alter table public.user_projects disable trigger project_metadata_guard');
          try {await db.query(fault==='name_drift'?'update public.user_projects set name=$2 where id=$1':
            'update public.user_projects set metadata_revision=2 where id=$1',fault==='name_drift'?[f.project,'corrupt name']:[f.project]);}
          finally {await db.exec('alter table public.user_projects enable trigger project_metadata_guard');}
        }
        const before=await state(f);
        await rejected(rename(f,{revision:before.canonical.metadata_revision,command:randomUUID()}),
          'PT409','project_metadata_reconciliation_required');
        assert.deepEqual(await state(f),before);
      }
    });

    await t.test('account transfer does not rewrite historical authorship or authorize the previous owner', async () => {
      const f=await seed();await rename(f);const original=(await commands(f))[0];const newOwner=randomUUID();
      await db.query('insert into auth.users(id) values($1)',[newOwner]);
      // Account/ownership transfer is a separate trusted authority, not exposed
      // by the metadata RPC. Only its resulting record state is modeled here.
      await db.query('update public.user_projects set owner_user_id=$2 where id=$1',[f.project,newOwner]);
      await db.query('update public.morpheuswire_projects set owner_user_id=$2 where id=$1',[f.project,newOwner]);
      await rejected(rename(f),'PT404','project_not_found');
      const next=await rename({...f,owner:newOwner},{revision:1,name:'New owner title',command:randomUUID()});
      assert.equal(next.receipt.applied_metadata_revision,2);assert.deepEqual((await commands(f))[0],original);
    });

    await t.test('safe-integer ceiling is enforced without rounding a revision or overflowing its receipt', async () => {
      const f=await seed();const prior=MAX-1;
      // Synthetic restored head avoids creating quadrillions of test commands.
      // This is a privileged recovery fixture, not an accepted application path.
      await db.query(`insert into ${receiptTable}(owner_user_id,command_id,project_id,command_type,
        expected_metadata_revision,applied_metadata_revision,request_sha256,previous_name,name)
        values($1,$2,$3,'project.rename',$4,$5,$6,'before',$7)`,
        [f.owner,randomUUID(),f.project,prior-1,prior,'a'.repeat(64),f.name]);
      await db.exec('alter table public.user_projects disable trigger project_metadata_guard');
      try {await db.query('update public.user_projects set metadata_revision=$2 where id=$1',[f.project,prior]);}
      finally {await db.exec('alter table public.user_projects enable trigger project_metadata_guard');}
      const result=await rename(f,{revision:prior});assert.equal(result.receipt.applied_metadata_revision,MAX);
      assert.equal(result.current.metadata_revision,MAX);
      await rejected(rename(f,{revision:MAX,command:randomUUID()}),'PT400','project_metadata_command_invalid');
    });

    await t.test('disabled, replica-only, narrowed, conditional and wrongly bound guards all stop the RPC', async () => {
      const f=await seed(),before=await state(f);
      for(const table of ['public.user_projects','public.morpheuswire_projects']) {
        const trigger=table==='public.user_projects'?'project_metadata_guard':'project_metadata_mirror_guard';
        for(const mode of ['disable','enable replica']) {
          await db.exec(`alter table ${table} ${mode} trigger ${trigger}`);
          try {await rejected(rename(f),'PT503','project_metadata_contract_unavailable');}
          finally {await db.exec(`alter table ${table} enable trigger ${trigger}`);}
        }
      }
      await db.exec('drop trigger project_metadata_guard on public.user_projects');
      for(const definition of [
        'before update on public.user_projects for each row execute function public.morpheuswire_guard_project_metadata()',
        'before insert or update of name on public.user_projects for each row execute function public.morpheuswire_guard_project_metadata()',
        'before insert or update on public.user_projects for each row when (new.name is not null) execute function public.morpheuswire_guard_project_metadata()',
        'before insert or update on public.user_projects for each row execute function public.set_updated_at()',
      ]) {
        await db.exec('create trigger project_metadata_guard '+definition);
        try {await rejected(rename(f),'PT503','project_metadata_contract_unavailable');}
        finally {await db.exec('drop trigger project_metadata_guard on public.user_projects');}
      }
      await db.exec(canonicalGuard);
      assert.deepEqual(await state(f),before);
      // Deactivation also fences receipt replay, preventing a misleading claim
      // that the revision boundary is healthy merely because an old receipt exists.
      await db.exec('alter table public.morpheuswire_projects disable trigger project_metadata_mirror_guard');
      try {await rejected(rename(accepted,{name:'Accepted title'}),'PT503','project_metadata_contract_unavailable');}
      finally {await db.exec('alter table public.morpheuswire_projects enable trigger project_metadata_mirror_guard');}
    });

    await t.test('closing and reopening the database preserves rows and exact receipt replay', async () => {
      const before=await state(accepted);
      await db.close();db=await PGlite.create(directory,{extensions:{citext}});
      assert.deepEqual(await state(accepted),before);
      const replay=await rename(accepted,{name:'Accepted title'});
      assert.equal(replay.replayed,true);assert.deepEqual(replay.receipt,firstReceipt);
      assert.equal(replay.current.metadata_revision,3);assert.equal(replay.current_matches_receipt,false);
      assert.deepEqual(await state(accepted),before);
    });
  } finally {
    await db.close();await rm(directory,{recursive:true,force:true});
  }
});

test.todo('independent PostgreSQL sessions: duplicate command wait/replay, competing CAS, rollback/retry, mirror-upsert race, FK KEY SHARE, and deadlock/serialization recovery');
