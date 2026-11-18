import postgres from 'postgres';
import {DEFAULT_POLICY_FLAGS,fetchLatestPolicySnapshot,insertPolicySnapshot} from '../src/policy/index.mjs';

/** The local operator enrolls one owned project. No media/hosted grants are created. */
export async function setLocalStoryPolicy(databaseUrl,{projectId,ownerAuthId,enabled},{verifyOwner,prepareFence}) {
  const u=new URL(databaseUrl);
  if (!['postgres:','postgresql:'].includes(u.protocol) || !['127.0.0.1','[::1]','localhost'].includes(u.hostname)
    || u.search || u.hash || typeof enabled!=='boolean') throw new Error('Use a loopback Postgres URL and an explicit local policy');
  const sql=postgres(u.toString(),{max:1,connect_timeout:4});
  try {
    return await sql.begin(async tx=>{
      await tx`SELECT pg_advisory_xact_lock(hashtextextended(${'morpheus/story-policy/'+projectId},0))`;
      const scopedSql={begin:fn=>tx.savepoint(fn)};
      const scope={projectId,ownerAuthId,enabled};
      if (!await verifyOwner(scopedSql,scope)) throw new Error('The project and owner do not match');
      await tx.unsafe('RESET ROLE');
      await prepareFence(scopedSql,scope);
      await tx.unsafe('RESET ROLE');
      const prior=await fetchLatestPolicySnapshot(scopedSql,{projectId,ownerAuthId});
      if (enabled && prior && Object.entries(prior.flags).some(([key,value])=>
        ['CALLMESH_ENGINE_ENABLED','AGENT_SESSION_EXECUTION_ENABLED','SHADOW_REPLAY_ENABLED','CANDIDATE_PREVIEW_ENABLED'].includes(key) && value===true)) {
        throw new Error('The project already has a wider policy. Use the deployment operator.');
      }
      await tx.unsafe('RESET ROLE');
      const receipt=await insertPolicySnapshot(scopedSql,{projectId,ownerAuthId,
        policyRevision:(prior?.policyRevision ?? 0)+1,executionMode:enabled?'authoritative':'offline',
        flags:{...DEFAULT_POLICY_FLAGS,CANDIDATE_ENGINE_ENABLED:enabled,STORY_ATOM_TWO_STEP_ENABLED:enabled,
          DARK_LAUNCH:!enabled,CANDIDATE_EMERGENCY_STOP:!enabled}});
      return {projectId,policyRevision:receipt.policyRevision,enabled};
    });
  } finally {await sql.end();}
}
