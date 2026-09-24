import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { PGlite } from '@electric-sql/pglite';

test('service-role production RPC can invoke its invoker core after the grant migration', async () => {
  const db = await PGlite.create();
  try {
    await db.exec(`create role anon; create role authenticated; create role service_role;
      create function public.morpheuswire_create_production_run_automatic_core(
        uuid,text,uuid,jsonb,jsonb,jsonb) returns jsonb language sql security invoker
        as $$ select '{"accepted":true}'::jsonb $$;
      create function public.morpheuswire_create_production_run(
        p_run_id uuid,p_project_id text,p_owner_user_id uuid,p_plan jsonb,p_context jsonb,p_context_reference jsonb)
        returns jsonb language sql security invoker as $$
          select public.morpheuswire_create_production_run_automatic_core(
            p_run_id,p_project_id,p_owner_user_id,p_plan,p_context,p_context_reference)
        $$;
      revoke all on function public.morpheuswire_create_production_run_automatic_core(
        uuid,text,uuid,jsonb,jsonb,jsonb) from public,anon,authenticated,service_role;
      grant execute on function public.morpheuswire_create_production_run(
        uuid,text,uuid,jsonb,jsonb,jsonb) to service_role;`);
    const migration = await readFile(new URL('../../supabase/migrations/20260924163000_ms_production_run_core_grant.sql', import.meta.url), 'utf8');
    await db.exec(migration);
    for (const role of ['anon', 'authenticated']) {
      const result = await db.query(`select has_function_privilege($1,
        'morpheuswire_create_production_run_automatic_core(uuid,text,uuid,jsonb,jsonb,jsonb)','EXECUTE') allowed`, [role]);
      assert.equal(result.rows[0].allowed, false);
    }
    await db.exec('set role service_role');
    const result = await db.query(`select public.morpheuswire_create_production_run(
      '00000000-0000-0000-0000-000000000001','test','00000000-0000-0000-0000-000000000002','{}','{}','{}') value`);
    assert.deepEqual(result.rows[0].value, { accepted: true });
  } finally {
    await db.close();
  }
});
