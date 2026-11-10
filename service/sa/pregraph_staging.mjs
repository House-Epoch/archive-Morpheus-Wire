// PREGRAPH TRUST GATE (Morpheus Wire Simplification Plan, Phase 4, 2026-11-10; principle 5).
// Material ingested from existing sources is UNTRUSTED until promoted. A staging project is a normal
// project row whose staging_of names the canonical project it feeds: ingest and the graph build run
// against the staging project id with the ordinary machinery, so the staging graph lives entirely
// under its own project id and is absent from the canonical graph by construction. This module is the
// ONLY code that sets staging_of or copies rows from one project to another. Promotion is a single
// deterministic copy: the workflow executes the copy and nothing else. The review that decides the
// copy should happen is the agent's and the person's (principle 6); there are no semantic checks here.
import { createProject, ownedProject } from './projects.mjs';

// The tables that make up a project's graph, in copy order (sources and time points first: nodes,
// edges, versions and flags reference them).
export const PROMOTE_TABLES = Object.freeze(['sa_sources', 'sa_time_points', 'sa_nodes', 'sa_edges', 'sa_node_versions', 'sa_flags']);

export const isStagingProject = project => Boolean(project?.staging_of);
export const trustOf = project => project?.staging_of
  ? { trust: 'staging', staging_of: project.staging_of, promoted_at: project.promoted_at ?? null }
  : { trust: 'canonical', staging_of: null, promoted_at: null };

/** Create the staging project for an ingest: the canonical target is created empty when not given. */
export async function stagePregraphIngest(store, user, { name = null, canonical_project_id = null } = {}) {
  const canonical = canonical_project_id
    ? await ownedProject(store, user, canonical_project_id)
    : await createProject(store, { owner_id: user, name: name || 'Untitled' });
  if (canonical.staging_of) throw new Error('STAGE_TARGET_IS_STAGING');
  const staging = await createProject(store, { owner_id: user, name: `${canonical.name || 'Untitled'} - pregraph staging` });
  const flagged = await store.update('sa_projects', { id: staging.id }, { staging_of: canonical.id });
  return { canonical_project_id: canonical.id, staging_project_id: staging.id, staging: flagged ?? staging };
}

const graphCounts = async (store, project_id) => Object.fromEntries(await Promise.all(
  ['sa_sources', 'sa_time_points', 'sa_nodes', 'sa_edges'].map(async t => [t.replace('sa_', ''), (await store.list(t, { project_id })).length])));

/** Where a project stands with the gate: its trust state; a staging project also reports the canonical side's counts. */
export async function stagingStatus(store, user, project_id) {
  const project = await ownedProject(store, user, project_id);
  if (!project.staging_of) return { project_id: project.id, ...trustOf(project), counts: await graphCounts(store, project.id) };
  const canonical = await ownedProject(store, user, project.staging_of);
  return {
    project_id: project.id, ...trustOf(project), counts: await graphCounts(store, project.id),
    canonical_project_id: canonical.id, canonical_counts: await graphCounts(store, canonical.id),
  };
}

/**
 * THE promote action: copy the reviewed staging graph into its canonical project. Deterministic
 * execution only. Refuses when either side has a live run, when the staging project was already
 * promoted, or when the canonical target already holds graph content (merging two graphs is the
 * identity-merge subsystem's job, not a copy). On a copy failure the partial canonical rows are
 * removed again, so a failed promotion leaves the canonical graph untouched. The staging project
 * keeps its rows and its promoted_at stamp as the audit trail.
 */
export async function promoteStagingProject(store, user, staging_project_id) {
  const staging = await ownedProject(store, user, staging_project_id);
  if (!staging.staging_of) throw new Error('NOT_A_STAGING_PROJECT');
  if (staging.promoted_at) throw new Error('STAGING_ALREADY_PROMOTED');
  const canonical = await ownedProject(store, user, staging.staging_of);
  if (canonical.staging_of) throw new Error('PROMOTE_TARGET_IS_STAGING');
  for (const pid of [staging.id, canonical.id]) {
    if ((await store.list('sa_runs', { project_id: pid })).some(r => r.status === 'running')) throw new Error('PROMOTE_RUN_ACTIVE');
  }
  const before = await graphCounts(store, canonical.id);
  if (before.sources || before.time_points || before.nodes || before.edges) throw new Error('PROMOTE_TARGET_NOT_EMPTY');
  const copied = {};
  const copiedTables = [];
  try {
    for (const table of PROMOTE_TABLES) {
      const rows = await store.list(table, { project_id: staging.id });
      for (const row of rows) await store.insert(table, { ...row, project_id: canonical.id });
      copied[table.replace('sa_', '')] = rows.length;
      copiedTables.push(table);
    }
    // The canonical project inherits the build progress earned on identical content; the story itself
    // is NOT confirmed by promotion (story_confirmed_at stays empty until the person confirms it).
    await store.update('sa_projects', { id: canonical.id }, {
      graph_pass: staging.graph_pass ?? {},
      living_stage_completed_at: staging.living_stage_completed_at ?? null,
    });
  } catch (error) {
    for (const table of copiedTables) await store.remove(table, { project_id: canonical.id }).catch(() => {});
    throw error;
  }
  await store.update('sa_projects', { id: staging.id }, { promoted_at: new Date().toISOString() });
  return { canonical_project_id: canonical.id, staging_project_id: staging.id, copied, canonical_counts: await graphCounts(store, canonical.id) };
}
