// Focused coexistence proof, not the full production migration chain.
// Loads unchanged actual predecessor projection guards and the 20261005143000
// checkpoint command body. The second run uses read-only captured live guard
// definitions from 2026-10-08. Supporting table types come from the existing
// approval fixture; publication/source/job rows are synthetic test records.
// No replacement approval RPC, fake checker RPC, financial RPC, or provider.
// Later publication/binding-policy and job/execution guards are outside scope.
// PGlite has one backend: these tests do not prove concurrent lock behavior.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {citext} from '@electric-sql/pglite/contrib/citext';

const migration = name => readFile(new URL('../../supabase/migrations/' + name, import.meta.url), 'utf8');
const baseFile = new URL('./project-metadata-schema.sql', import.meta.url);
const approvalFixture = new URL('./approval-authority-schema.sql', import.meta.url);

function section(source, start, end) {
  const first = source.indexOf(start);
  const last = source.indexOf(end, first + start.length);
  assert.ok(first >= 0 && last > first, `Required predecessor section missing: ${start}`);
  return source.slice(first,last);
}
function realFunction(source, name) {
  const match = source.match(new RegExp(`create(?: or replace)? function public\\.${name}\\([\\s\\S]*?\\$\\$;`, 'i'));
  assert.ok(match, `Required real function missing: ${name}`);
  return match[0];
}
function realTable(source, name) {
  const match = source.match(new RegExp(`create table public\\.${name} \\([\\s\\S]*?\\n\\);`, 'i'));
  assert.ok(match, `Required predecessor table missing: ${name}`);
  return match[0];
}
function except(value, fields) {
  return Object.fromEntries(Object.entries(value).filter(([key]) => !fields.includes(key)));
}
async function rejected(promise, code, message) {
  await assert.rejects(promise, error => {
    assert.equal(error.code,code); assert.equal(error.message,message); return true;
  });
}

for (const guardSource of ['repository', 'captured_live_20261008']) {
test(`metadata commands coexist with ${guardSource} approval projection guards`, async t => {
  const db = await PGlite.create({extensions:{citext}});
  const bounded = await migration('20261004040209_bounded_checkpoint_approval_authority.sql');
  const caller = await migration('20261004050120_approval_admission_owner_revision_guard.sql');
  const approvalSchema = await readFile(approvalFixture,'utf8');
  const row = async (table,id) => (await db.query(`select to_jsonb(r) row from ${table} r where id=$1`,[id])).rows[0].row;
  const role = async action => {
    await db.exec('set role service_role');
    await db.query("select set_config('request.jwt.claim.role','service_role',false)");
    try {return await action();}
    finally {
      await db.exec('reset role');
      await db.query("select set_config('request.jwt.claim.role','',false),set_config('morpheuswire.approval_command','',false)");
    }
  };
  const rename = (f, command=randomUUID(), revision=0, name='Renamed while approved') => role(async () =>
    (await db.query('select public.morpheuswire_rename_project($1,$2::uuid,$3::uuid,$4::bigint,$5) result',
      [f.project,f.owner,command,revision,name])).rows[0].result);
  const approve = (f, action='approve', revision=0, command=randomUUID()) => role(async () =>
    (await db.query(`select public.morpheuswire_checkpoint_command($1,$2::uuid,$3::uuid,$4,'skeleton',$5::bigint,$6::jsonb) result`,
      [f.project,f.owner,command,action,revision,JSON.stringify(action==='approve'?f.evidence:{})])).rows[0].result);
  const seed = async ({approved=false}={}) => {
    const f={project:'project_coexist_'+randomUUID().replaceAll('-',''),owner:randomUUID()};
    await db.query('insert into auth.users values($1)',[f.owner]);
    await db.query(`insert into public.user_projects
      (id,owner_user_id,owner_email,name,description,concept,manifest_summary,current_gate,
       approval_revision,approval_withdrawal_revision,skeleton_approved_at,pre_assets_approved_at,
       references_approved_at,script_approved_at,timeline_approved_at,video_approved_at)
      values($1,$2,'fixture@example.test','Before rename','Preserved description',
       '{"premise":"existing narrative"}','{"creationContract":{"state":"ready","inputs":{"name":"Original intake name"}}}',
       $3,$4,$5,$6,$7,$8,$9,$10,$11)`,
      [f.project,f.owner,approved?'video':null,approved?12:0,approved?3:0,
       ...Array.from({length:6},(_,i)=>approved?`2026-10-0${i+1}T12:00:00.123456+00:00`:null)]);
    await db.query(`insert into public.morpheuswire_projects(id,slug,name,owner_user_id,storage_prefix,metadata)
      values($1,$1,'Before rename',$2,$1,'{"preserve":"mirror metadata"}')`,[f.project,f.owner]);
    return f;
  };
  const approvalRecords = async f => Object.fromEntries(await Promise.all([
    'commands','bindings','publications','dispatch_outbox'].map(async suffix => [suffix,
      (await db.query(`select to_jsonb(r) row from public.morpheuswire_checkpoint_${suffix} r
        where project_id=$1 order by to_jsonb(r)::text`,[f.project])).rows.map(r=>r.row)])));
  try {
    await db.exec(await readFile(baseFile,'utf8'));
    // Exact timestamp/current-gate types from approval-authority-schema.sql.
    await db.exec(`alter table public.user_projects add column current_gate text,
      add column skeleton_approved_at timestamptz,add column pre_assets_approved_at timestamptz,
      add column references_approved_at timestamptz,add column script_approved_at timestamptz,
      add column timeline_approved_at timestamptz,add column video_approved_at timestamptz`);
    for (const name of ['morpheuswire_project_assets','morpheuswire_pipeline_jobs','morpheuswire_storyatom_launch_intents']) {
      await db.exec(realTable(approvalSchema,name));
    }
    // Actual revisions, checkpoint journal, bindings, publications, policy and outbox.
    await db.exec(section(bounded,'alter table public.user_projects','create function public.morpheuswire_approval_gate_index'));
    await db.exec(section(bounded,'create table public.morpheuswire_checkpoint_publications','create function public.morpheuswire_record_checkpoint_publication'));
    for (const name of ['morpheuswire_approval_gate_index','morpheuswire_approval_source_assets',
      'morpheuswire_approval_source_context','morpheuswire_approval_validate_assets']) {
      await db.exec(realFunction(bounded,name));
    }
    // Actual 20261005143000 function, not a marker-setting substitute. This
    // focused fixture does not load every later approval-policy migration.
    await db.exec(await migration('20261005143000_fix_checkpoint_command_binding_order.sql'));
    await db.exec(`revoke all on function public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb)
      from public,anon,authenticated; grant execute on function
      public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb) to service_role`);
    await db.exec(section(bounded,'create function public.morpheuswire_guard_checkpoint_projection()',
      'create table public.morpheuswire_checkpoint_publications'));
    await db.exec(section(caller,'create function public.morpheuswire_guard_approval_projection_caller()', 'commit;'));

    if (guardSource === 'captured_live_20261008') {
      const captured=JSON.parse(await readFile(new URL('./fixtures/metadata-approval-guards-20261008.json',import.meta.url),'utf8'));
      assert.equal(captured.format,'morpheus.metadata-approval-coexistence-capture/v1');
      assert.equal(captured.read_only,true);
      assert.deepEqual(captured.functions.map(f=>f.proname).sort(),
        ['morpheuswire_guard_approval_projection_caller','morpheuswire_guard_checkpoint_projection']);
      // Exact read-only pg_get_functiondef capture, executed only in this new
      // PGlite instance. No connection or credentials for the captured server.
      for (const fn of captured.functions) await db.exec(fn.definition);
    }

    // This is an existing approved row before the new additive metadata column.
    const existing=await seed({approved:true});
    const beforeSchema=await row('public.user_projects',existing.project);
    await db.exec(await migration('20261008210000_project_metadata_commands.sql'));
    await db.exec(await migration('20261008210100_project_metadata_commands_activation.sql'));

    await t.test('both actual approval guards remain enabled beside the new metadata guard', async () => {
      const triggers=(await db.query(`select tgname,tgtype,tgenabled,p.proname,p.prosecdef
        from pg_trigger t join pg_proc p on p.oid=t.tgfoid
        where t.tgrelid='public.user_projects'::regclass and not t.tgisinternal order by tgname`)).rows;
      for (const [name,fn,type] of [
        ['aaa_approval_projection_caller_guard','morpheuswire_guard_approval_projection_caller',19],
        ['approval_projection_guard','morpheuswire_guard_checkpoint_projection',19],
        ['project_metadata_guard','morpheuswire_guard_project_metadata',23]]) {
        const trigger=triggers.find(r=>r.tgname===name);
        assert.equal(trigger.proname,fn);assert.equal(trigger.tgtype,type);
        assert.equal(trigger.tgenabled,'O');assert.equal(trigger.prosecdef,false);
      }
      const after=await row('public.user_projects',existing.project);
      assert.deepEqual(except(after,['metadata_revision']),beforeSchema);
      assert.equal(after.metadata_revision,0);
    });

    await t.test('rename and exact replay preserve all six approval stamps, both revisions and current gate', async () => {
      const before=await row('public.user_projects',existing.project);
      const mirrorBefore=await row('public.morpheuswire_projects',existing.project);
      const authorityBefore=await approvalRecords(existing);
      const command=randomUUID();
      const first=await rename(existing,command);
      const after=await row('public.user_projects',existing.project);
      assert.equal(after.name,'Renamed while approved');assert.equal(after.metadata_revision,1);
      assert.deepEqual(except(after,['name','metadata_revision','updated_at']),except(before,['name','metadata_revision','updated_at']));
      const mirror=await row('public.morpheuswire_projects',existing.project);
      assert.equal(mirror.name,after.name);
      assert.deepEqual(except(mirror,['name','updated_at']),except(mirrorBefore,['name','updated_at']));
      assert.deepEqual(await approvalRecords(existing),authorityBefore);
      const replay=await rename(existing,command);
      assert.equal(replay.replayed,true);assert.deepEqual(replay.receipt,first.receipt);
      assert.deepEqual(await row('public.user_projects',existing.project),after);
      assert.deepEqual(await approvalRecords(existing),authorityBefore);
      assert.equal((await db.query(`select count(*)::int n from public.morpheuswire_project_metadata_commands where project_id=$1`,[existing.project])).rows[0].n,1);
    });

    await t.test('existing caller guard still rejects direct approval writes and caller-set marker forgery', async () => {
      const before=await row('public.user_projects',existing.project);
      for (const assignment of ['approval_revision=approval_revision+1','current_gate=null','skeleton_approved_at=null']) {
        await rejected(role(()=>db.query(`update public.user_projects set ${assignment} where id=$1`,[existing.project])),
          '42501','approval_command_required');
      }
      await rejected(role(async()=>{
        await db.query("select set_config('morpheuswire.approval_command','on',false)");
        return db.query('update public.user_projects set approval_revision=approval_revision+1 where id=$1',[existing.project]);
      }),'42501','approval_command_required');
      assert.deepEqual(await row('public.user_projects',existing.project),before);
    });

    await t.test('real checkpoint approve and revoke still work after metadata activation and rename', async () => {
      const f=await seed();
      await rename(f);
      const job=randomUUID(),source=randomUUID(),review=randomUUID(),publication=randomUUID();
      const assets=[
        {logicalPath:'source_files/onboarding_config.json',assetId:source,bucket:'project-assets',objectPath:f.project+'/source.json',sha256:'a'.repeat(64),byteSize:42},
        {logicalPath:'story_atom/story/graph/project_graph.json',assetId:review,bucket:'project-assets',objectPath:f.project+'/graph.json',sha256:'b'.repeat(64),byteSize:100},
      ];
      for (const [i,a] of assets.entries()) await db.query(`insert into public.morpheuswire_project_assets
        (id,project_id,logical_path,asset_kind,storage_bucket,storage_object_path,checksum_sha256,byte_size)
        values($1,$2,$3,$4,$5,$6,$7,$8)`,[a.assetId,f.project,a.logicalPath,i?'graph':'source_file',a.bucket,a.objectPath,a.sha256,a.byteSize]);
      await db.query(`insert into public.morpheuswire_pipeline_jobs
        (id,project_id,owner_user_id,job_key,target_phase,status,completed_at)
        values($1,$2,$3,'atom_outline',1,'complete','2026-10-08T10:00:00+00:00')`,[job,f.project,f.owner]);
      const context=(await db.query('select public.morpheuswire_approval_source_context($1) context',[f.project])).rows[0].context;
      const sourceAssets=(await db.query('select public.morpheuswire_approval_source_assets($1) assets',[f.project])).rows[0].assets;
      await db.query(`insert into public.morpheuswire_checkpoint_publications
        (id,project_id,owner_user_id,job_id,gate,fence_token,fence_version,input_revision,output_revision,
         source_assets,source_context,review_assets,checker)
        values($1,$2,$3,$4,'skeleton',$5,1,'fixture-source','fixture-projection',$6::jsonb,$7::jsonb,$8::jsonb,
         '{"passed":true,"kind":"fixture-existing-publication","scope":"skeleton"}')`,
        [publication,f.project,f.owner,job,randomUUID(),JSON.stringify(sourceAssets),JSON.stringify(context),JSON.stringify([assets[1]])]);
      f.evidence={publication_id:publication,source_assets:sourceAssets,source_context:context,
        review_assets:[assets[1]],input_revision:'fixture-source',output_revision:'fixture-projection',
        producer_jobs:[{id:job,job_key:'atom_outline',status:'complete',completed_at:'2026-10-08T10:00:00+00:00'}],dispatch_jobs:[]};
      const metadataBefore=await row('public.user_projects',f.project);
      const approved=await approve(f);
      assert.equal(approved.approvalRevision,1);
      const approvedRow=await row('public.user_projects',f.project);
      assert.ok(approvedRow.skeleton_approved_at);assert.equal(approvedRow.approval_revision,1);
      assert.equal(approvedRow.name,metadataBefore.name);assert.equal(approvedRow.metadata_revision,1);
      assert.equal((await approvalRecords(f)).commands.length,1);
      assert.equal((await approvalRecords(f)).bindings.length,1);
      const approvedAuthority=await approvalRecords(f);
      await rename(f,randomUUID(),1,'Rename after ordinary approval');
      const renamed=await row('public.user_projects',f.project);
      assert.deepEqual(except(renamed,['name','metadata_revision','updated_at']),except(approvedRow,['name','metadata_revision','updated_at']));
      assert.deepEqual(await approvalRecords(f),approvedAuthority);
      const revoked=await approve(f,'revoke',1);
      assert.equal(revoked.approvalRevision,2);
      const revokedRow=await row('public.user_projects',f.project);
      assert.equal(revokedRow.skeleton_approved_at,null);assert.equal(revokedRow.approval_withdrawal_revision,2);
      assert.equal(revokedRow.current_gate,'skeleton');assert.equal(revokedRow.metadata_revision,2);
      assert.equal(revokedRow.name,'Rename after ordinary approval');
      assert.equal((await approvalRecords(f)).commands.length,2);assert.equal((await approvalRecords(f)).bindings.length,0);
    });
  } finally { await db.close(); }
});
}
