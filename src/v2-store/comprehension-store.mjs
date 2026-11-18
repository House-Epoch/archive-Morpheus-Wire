import { canonicalizeJcs, validateContract } from '@morpheus/contracts';
import { createHash } from 'node:crypto';
import { StoreError } from './errors.mjs';

const COMPLETE_PROPOSAL_STATUSES = new Set(['completed', 'partial', 'failed']);

function failure(code, message, httpStatus = 409) {
  return new StoreError(code, message, { httpStatus });
}

function scopedFactId(projectId, sourceId, fact) {
  const key = createHash('sha256').update(canonicalizeJcs({ projectId, sourceId, fact })).digest('hex');
  return `fact_${key}`;
}

export function createComprehensionStore({ runFencedTx, withStoryTx, writeTimePoints, persistAdvisoryNotice }) {
  async function readRevisions(tx, projectId, sourceId, lock = false) {
    const rowLock = lock ? tx.unsafe('FOR UPDATE') : tx.unsafe('');
    const lexicon = await tx`
      SELECT entity_id, canonical_name, authorship, revision::text
      FROM story_private.class_lexicon WHERE project_id = ${projectId}
      ORDER BY entity_id ${rowLock}
    `;
    const timePoints = await tx`
      SELECT tp_id, revision::text FROM story_private.time_points
      WHERE project_id = ${projectId} AND source_id = ${sourceId}
      ORDER BY tp_id ${rowLock}
    `;
    return { lexicon, timePoints };
  }

  async function assertSource(tx, projectId, sourceId) {
    const [source] = await tx`
      SELECT source_sha256, asset_id FROM story_private.sources
      WHERE project_id = ${projectId} AND source_id = ${sourceId}
      FOR UPDATE
    `;
    if (!source) throw failure('source_not_found', 'Story source not found in this project', 404);
    return source;
  }

  async function lockDraft(tx, projectId, proposalId) {
    const [draft] = await tx`
      SELECT * FROM story_private.comprehension_proposals
      WHERE project_id = ${projectId} AND proposal_id = ${proposalId} FOR UPDATE
    `;
    if (!draft) throw failure('proposal_not_found', 'Comprehension proposal not found in this project', 404);
    return draft;
  }

  async function getComprehensionProposal({ projectId, ownerAuthId, proposalId }) {
    return withStoryTx(ownerAuthId, async (tx) => {
      const [draft] = await tx`
        SELECT source_id, source_sha256, status, result
        FROM story_private.comprehension_proposals
        WHERE project_id = ${projectId} AND proposal_id = ${proposalId}
      `;
      return draft ? {
        proposalId, sourceId: draft.source_id, sourceSha256: draft.source_sha256,
        status: draft.status, phase: draft.result?.checkpointState ?? draft.status, result: draft.result,
      } : null;
    });
  }

  async function beginComprehensionProposal(ctx) {
    const { projectId, ownerAuthId, sourceId, proposalId } = ctx;
    return runFencedTx({
      ...ctx, requestId: null, operation: 'story.beginComprehensionProposal', payload: { proposalId, sourceId },
    }, async (tx) => {
      const source = await assertSource(tx, projectId, sourceId);
      const revisions = await readRevisions(tx, projectId, sourceId);
      const [inserted] = await tx`
        INSERT INTO story_private.comprehension_proposals
          (proposal_id, project_id, owner_auth_id, source_id, source_sha256, base_revisions)
        VALUES (${proposalId}, ${projectId}, ${ownerAuthId}::uuid, ${sourceId}, ${source.source_sha256}, ${tx.json(revisions)})
        ON CONFLICT (proposal_id) DO NOTHING RETURNING proposal_id
      `;
      const draft = await lockDraft(tx, projectId, proposalId);
      if (draft.source_id !== sourceId || draft.source_sha256 !== source.source_sha256) {
        throw failure('proposal_conflict', 'A proposal ID already belongs to a different source revision');
      }
      return {
        result: {
          proposalId, sourceId, sourceSha256: draft.source_sha256, assetId: source.asset_id,
          status: draft.status, created: Boolean(inserted), result: draft.result,
          existingEntityIdsByCanonical: Object.fromEntries(
            (draft.base_revisions.lexicon ?? [])
              .filter((entity) => entity.authorship !== 'retired')
              .map((entity) => [entity.canonical_name, entity.entity_id]),
          ),
        },
        aggregateId: proposalId, aggregateRev: 1,
        eventPayload: { type: 'story.comprehension_started', projectId, proposalId },
      };
    });
  }

  async function saveComprehensionLexiconCheckpoint(ctx) {
    const {projectId,proposalId,proposal}=ctx;
    if(proposal?.status!=='lexicon_frozen' || !validateContract('story.class_lexicon/1',proposal.frozenBundle?.lexicon).valid) {
      throw failure('invalid_lexicon_checkpoint','A validated frozen lexicon is required',422);
    }
    return runFencedTx({...ctx,requestId:null,operation:'story.saveComprehensionLexiconCheckpoint',payload:{proposalId}},async tx=>{
      const source=await assertSource(tx,projectId,ctx.sourceId), draft=await lockDraft(tx,projectId,proposalId);
      if(draft.source_sha256!==source.source_sha256 || proposal.sourceSha256!==draft.source_sha256 || proposal.sourceId!==draft.source_id
        || proposal.frozenBundle.lexicon.projectId!==projectId || proposal.frozenBundle.lexicon.sourceId!==draft.source_id
        || proposal.frozenBundle.lexicon.sourceSha256!==draft.source_sha256)throw failure('proposal_conflict','Checkpoint source revision changed');
      const frozenBundleDigest=createHash('sha256').update(canonicalizeJcs(proposal.frozenBundle)).digest('hex');
      if(draft.result?.checkpointState==='lexicon_frozen' && draft.result.frozenBundleDigest===frozenBundleDigest) {
        return {result:{proposalId,status:'lexicon_frozen',proposal:draft.result,replayed:true},aggregateId:proposalId,aggregateRev:2,eventPayload:{type:'story.comprehension_checkpoint_replayed',projectId,proposalId}};
      }
      if(draft.status!=='preparing' || draft.result?.checkpointState)throw failure('proposal_closed','Proposal phase has already advanced');
      const checkpoint={...proposal,checkpointVersion:1,checkpointState:'lexicon_frozen',frozenBundleDigest};
      await tx`UPDATE story_private.comprehension_proposals SET result=${tx.json(checkpoint)} WHERE project_id=${projectId} AND proposal_id=${proposalId}`;
      return {result:{proposalId,status:'lexicon_frozen',proposal:checkpoint},aggregateId:proposalId,aggregateRev:2,
        eventPayload:{type:'story.comprehension_lexicon_frozen',projectId,proposalId,combinedPrefixDigest:proposal.frozenBundle.combinedPrefixDigest}};
    });
  }

  async function claimComprehensionTimeGraph(ctx) {
    const {projectId,proposalId,sourceId,sourceSha256,frozenLexiconDigest}=ctx;
    return runFencedTx({...ctx,requestId:null,operation:'story.claimComprehensionTimeGraph',payload:{proposalId,sourceId,sourceSha256,frozenLexiconDigest}},async tx=>{
      const source=await assertSource(tx,projectId,sourceId),draft=await lockDraft(tx,projectId,proposalId);
      const checkpoint=draft.result;
      if(draft.source_id!==sourceId || draft.source_sha256!==sourceSha256 || source.source_sha256!==sourceSha256
        || checkpoint?.frozenBundle?.combinedPrefixDigest!==frozenLexiconDigest)throw failure('proposal_conflict','Resume requires the exact frozen source and lexicon revision');
      if(checkpoint.frozenBundleDigest && checkpoint.frozenBundleDigest!==createHash('sha256').update(canonicalizeJcs(checkpoint.frozenBundle)).digest('hex'))throw failure('proposal_conflict','Frozen checkpoint integrity changed');
      if(draft.status!=='preparing' || checkpoint.checkpointState==='time_graph_running')return {result:{claimed:false,proposalId,status:draft.status,proposal:checkpoint},aggregateId:proposalId,aggregateRev:3,eventPayload:{type:'story.comprehension_phase_observed',projectId,proposalId}};
      if(checkpoint.checkpointState!=='lexicon_frozen')throw failure('lexicon_checkpoint_required','Prepare and inspect the Class Lexicon before starting Step2');
      const revisions=await readRevisions(tx,projectId,sourceId,true);
      if(canonicalizeJcs(revisions)!==canonicalizeJcs(draft.base_revisions))throw failure('proposal_conflict','Story graph changed after lexicon preparation');
      const [{sequence}]=await tx`SELECT coalesce(max(attempt_number),0)::integer AS sequence FROM story_private.comprehension_attempts WHERE proposal_id=${proposalId}`;
      const running={...checkpoint,checkpointState:'time_graph_running',resumeRequestId:ctx.requestId??null};
      await tx`UPDATE story_private.comprehension_proposals SET result=${tx.json(running)} WHERE project_id=${projectId} AND proposal_id=${proposalId}`;
      return {result:{claimed:true,proposalId,status:'time_graph_running',proposal:running,assetId:source.asset_id,attemptSequenceStart:sequence},aggregateId:proposalId,aggregateRev:3,
        eventPayload:{type:'story.comprehension_time_graph_started',projectId,proposalId,combinedPrefixDigest:frozenLexiconDigest}};
    });
  }

  async function recordComprehensionAttempt({ projectId, ownerAuthId, proposalId, entry }) {
    return withStoryTx(ownerAuthId, async (tx) => {
      const draft = await lockDraft(tx, projectId, proposalId);
      if (draft.status !== 'preparing') throw failure('proposal_closed', 'Comprehension proposal has already settled');
      if (entry.outcome === 'started') {
        await tx`
          INSERT INTO story_private.comprehension_attempts (proposal_id, attempt_number, request)
          VALUES (${proposalId}, ${entry.sequence}, ${tx.json(entry)})
        `;
        return;
      }
      const [settled] = await tx`
        UPDATE story_private.comprehension_attempts SET result = ${tx.json(entry)}, recorded_at = now()
        WHERE proposal_id = ${proposalId} AND attempt_number = ${entry.sequence} AND recorded_at IS NULL
        RETURNING attempt_number
      `;
      if (!settled) throw failure('attempt_conflict', 'Comprehension attempt is missing or already recorded');
    });
  }

  async function finishComprehensionProposal(ctx) {
    const { projectId, proposalId, proposal } = ctx;
    if (!COMPLETE_PROPOSAL_STATUSES.has(proposal.status)) throw failure('invalid_proposal', 'Expected a settled comprehension result', 422);
    return runFencedTx({
      ...ctx, requestId: null, operation: 'story.finishComprehensionProposal', payload: { proposalId },
    }, async (tx) => {
      const draft = await lockDraft(tx, projectId, proposalId);
      if (draft.status !== 'preparing') throw failure('proposal_closed', 'Comprehension proposal has already settled');
      if (draft.source_sha256 !== proposal.sourceSha256 || draft.source_id !== proposal.sourceId) {
        throw failure('proposal_conflict', 'Comprehension result belongs to a different source revision');
      }
      await tx`
        UPDATE story_private.comprehension_proposals
        SET status = ${proposal.status}, result = ${tx.json(proposal)}, finished_at = now()
        WHERE proposal_id = ${proposalId}
      `;
      return {
        result: { proposalId, status: proposal.status, proposal },
        aggregateId: proposalId, aggregateRev: 2,
        eventPayload: { type: 'story.comprehension_settled', projectId, proposalId, status: proposal.status },
      };
    });
  }

  async function adoptComprehensionProposal(ctx) {
    const { projectId, proposalId } = ctx;
    return runFencedTx({
      ...ctx, operation: 'story.adoptComprehensionProposal', payload: { proposalId },
    }, async (tx) => {
      const [locator] = await tx`
        SELECT source_id FROM story_private.comprehension_proposals
        WHERE project_id = ${projectId} AND proposal_id = ${proposalId}
      `;
      if (!locator) throw failure('proposal_not_found', 'Comprehension proposal not found in this project', 404);
      const sourceId = locator.source_id;
      const source = await assertSource(tx, projectId, sourceId);
      const draft = await lockDraft(tx, projectId, proposalId);
      const proposal = draft.result;
      if (draft.status !== 'completed' || source.source_sha256 !== draft.source_sha256
        || !Number.isInteger(proposal?.coverage?.expected) || proposal.coverage.expected <= 0
        || proposal.coverage.accepted !== proposal.coverage.expected) {
        throw failure('proposal_not_adoptable', 'Only a complete proposal for the current source revision can be adopted');
      }
      const revisions = await readRevisions(tx, projectId, sourceId, true);
      if (canonicalizeJcs(revisions) !== canonicalizeJcs(draft.base_revisions)) {
        throw failure('proposal_conflict', 'The Story graph changed while this proposal was under review');
      }
      const lexicon = proposal.frozenBundle?.lexicon;
      const points = proposal.timePoints;
      const pointIds = new Set(Array.isArray(points) ? points.map((tp) => tp.tp_id) : []);
      if (!validateContract('story.class_lexicon/1', lexicon).valid || lexicon.projectId !== projectId
        || lexicon.sourceId !== sourceId || lexicon.sourceSha256 !== draft.source_sha256 || !Array.isArray(points)
        || points.length !== proposal.coverage.expected
        || points.some((tp, index) => tp.ordinal !== index + 1 || tp.tp_id !== `tp_${String(index + 1).padStart(4, '0')}`)
        || revisions.timePoints.some(({ tp_id }) => !pointIds.has(tp_id))) {
        throw failure('invalid_proposal', 'Stored proposal graph does not match the source and owned TimePoint coordinates', 422);
      }
      const entityIds = new Set(lexicon.entities.map(({ entityId }) => entityId));
      const existingIds = new Set(revisions.lexicon.filter((row) => row.authorship !== 'retired').map((row) => row.entity_id));
      for (const entity of lexicon.entities) {
        if (existingIds.has(entity.entityId)) continue;
        await tx`
          INSERT INTO story_private.class_lexicon
            (entity_id, project_id, canonical_name, display_label, entity_class, scoped_aliases, base_appearance, evidence_tps, authorship)
          VALUES (${entity.entityId}, ${projectId}, ${entity.canonicalName}, ${entity.displayLabel}, ${entity.entityClass},
            ${tx.json(entity.scopedAliases)}, ${entity.baseAppearance}, ${entity.evidenceTps}, 'proposal')
        `;
      }
      const personaFacts = (proposal.frozenBundle.personaLinks ?? [])
        .filter((link) => entityIds.has(link.personaEntityId) && entityIds.has(link.baseEntityId) && link.personaEntityId !== link.baseEntityId)
        .map((link) => ({
          subjectEntityId: link.personaEntityId, predicate: 'persona_of',
          objectTarget: { kind: 'entity', refOrValue: link.baseEntityId },
          temporalScope: 'source_wide', uncertainty: null, evidenceTps: [],
        }));
      for (const fact of [...lexicon.knownFacts, ...personaFacts]) {
        if (!entityIds.has(fact.subjectEntityId) || (fact.objectTarget.kind === 'entity' && !entityIds.has(fact.objectTarget.refOrValue))) {
          throw failure('invalid_proposal', 'Known fact refers to an entity outside this frozen Story lexicon', 422);
        }
        await tx`
          INSERT INTO story_private.known_facts
            (fact_id, project_id, subject_entity_id, predicate, object_kind, object_ref_or_value, temporal_scope, uncertainty, evidence_tps, authorship)
          VALUES (${scopedFactId(projectId, sourceId, fact)}, ${projectId}, ${fact.subjectEntityId}, ${fact.predicate},
            ${fact.objectTarget.kind}, ${fact.objectTarget.refOrValue}, ${fact.temporalScope}, ${fact.uncertainty}, ${fact.evidenceTps}, 'proposal')
          ON CONFLICT (fact_id) DO NOTHING
        `;
      }
      const saved = await writeTimePoints(tx, { projectId, sourceId, timePoints: points });
      for (const notice of [...(proposal.advisories?.notices ?? []), ...(proposal.advisories?.modelNotices ?? [])]) {
        await persistAdvisoryNotice(tx, projectId, { ...notice, noticeId: scopedFactId(projectId, sourceId, { proposalId, notice }) });
      }
      await tx`
        UPDATE story_private.comprehension_proposals SET status = 'adopted', adopted_at = now()
        WHERE proposal_id = ${proposalId}
      `;
      return {
        result: { proposalId, sourceId, status: 'adopted', timePointCount: saved.length },
        aggregateId: proposalId, aggregateRev: 3,
        eventPayload: { type: 'story.comprehension_adopted', projectId, proposalId, timePointCount: saved.length },
      };
    });
  }

  return { saveComprehensionLexiconCheckpoint, claimComprehensionTimeGraph, beginComprehensionProposal, recordComprehensionAttempt, finishComprehensionProposal, adoptComprehensionProposal, getComprehensionProposal };
}
