// Studio's project join against a real owner database (runtime migrations 0001-0016): the Media route with the owner's
// provider grants and its writer fence, and the Spatial writer fence, all keyed by (owner, project). Needs
// MORPHEUS_PROJECT_JOIN_PG_URL pointing at a disposable database with those migrations; skipped without it.
import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import postgres from 'postgres';
import * as policy from '@morpheus/runtime/policy';
import { createProjectJoin } from '../studio/project-join.mjs';

const URL = process.env.MORPHEUS_PROJECT_JOIN_PG_URL;
const PROJECT = `pjoin_${crypto.randomUUID().slice(0, 8)}`;
const A = crypto.randomUUID();
const B = crypto.randomUUID();

describe('a project joins its owner domains', { skip: URL ? false : 'MORPHEUS_PROJECT_JOIN_PG_URL is not set' }, () => {
  let sql;
  const grants = new Map([[A, []], [B, ['higgsfield']]]);
  const join = () => createProjectJoin({ policy, runtimeSql: sql, mediaSql: sql, spatialSql: sql, providerGrantsFor: async ({ ownerAuthId }) => grants.get(ownerAuthId) });
  const route = async (owner) => (await sql`SELECT desired_impl, admission_state, provider_grants FROM runtime_private.desired_routes
    WHERE owner_auth_id = ${owner}::uuid AND project_id = ${PROJECT} AND boundary_id = 'media.primary'`).map((r) => ({ ...r }))[0] ?? null;
  const fences = async (schema, owner) => (await sql.unsafe(`SELECT boundary_id, active_implementation, epoch::int AS epoch, lifecycle_state
    FROM ${schema}.domain_write_fences WHERE owner_auth_id = $1::uuid AND project_id = $2`, [owner, PROJECT])).map((r) => ({ ...r }));

  before(() => { sql = postgres(URL, { onnotice: () => {} }); });
  after(async () => {
    for (const t of ['runtime_private.observed_owner_epochs', 'runtime_private.desired_routes', 'media_private.domain_write_fences', 'spatial_private.domain_write_fences']) {
      await sql.unsafe(`DELETE FROM ${t} WHERE project_id = $1`, [PROJECT]).catch(() => {});
    }
    await sql.end();
  });

  it('enrolls the Media route and fence and creates the Spatial fence for the owner', async () => {
    const result = await join().join({ projectId: PROJECT, ownerAuthId: B });
    assert.deepEqual(result.media.providerGrants, ['higgsfield']);
    assert.deepEqual(await route(B), { desired_impl: 'candidate', admission_state: 'open', provider_grants: ['higgsfield'] });
    assert.deepEqual(await fences('media_private', B), [{ boundary_id: 'media.primary', active_implementation: 'candidate', epoch: 1, lifecycle_state: 'active' }]);
    assert.deepEqual(await fences('spatial_private', B), [{ boundary_id: 'spatial', active_implementation: 'candidate', epoch: 1, lifecycle_state: 'active' }]);
  });

  it('a second owner with the same project id gets its own route and fences, and the first is untouched', async () => {
    await join().join({ projectId: PROJECT, ownerAuthId: A });
    assert.deepEqual((await route(A)).provider_grants, []);
    assert.deepEqual((await route(B)).provider_grants, ['higgsfield']);
    assert.equal((await fences('spatial_private', A)).length, 1);
    assert.equal((await fences('spatial_private', B)).length, 1);
  });

  it('joining again is idempotent, and a new provider grant re-enrolls the route with it', async () => {
    const j = join();
    await j.join({ projectId: PROJECT, ownerAuthId: A });
    await j.join({ projectId: PROJECT, ownerAuthId: A });
    assert.equal((await fences('media_private', A)).length, 1);
    grants.set(A, ['higgsfield']);
    await j.join({ projectId: PROJECT, ownerAuthId: A });
    assert.deepEqual((await route(A)).provider_grants, ['higgsfield']);
    assert.equal((await fences('spatial_private', A))[0].epoch, 1, 'a fence that exists is never reset');
  });

  it('refuses a join without an owner or a project', async () => {
    await assert.rejects(join().join({ projectId: PROJECT }), { message: 'project_join_requires_owner_and_project' });
    await assert.rejects(join().join({ ownerAuthId: A }), { message: 'project_join_requires_owner_and_project' });
  });
});
