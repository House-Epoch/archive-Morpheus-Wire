import { validateJsonSchema } from '@morpheus/contracts';

const text = { type: 'string', minLength: 1 };
const closed = (properties, required) => ({ type: 'object', additionalProperties: false, properties, required });
export const STORY_OWNER_PAYLOAD_SCHEMAS = Object.freeze({
  'story.inspect': closed({sourceId:text,cursor:{type:'integer',minimum:0},limit:{type:'integer',minimum:1,maximum:50},entityCursor:{type:'integer',minimum:0},entityLimit:{type:'integer',minimum:1,maximum:50}},[]),
  'story.comprehend': closed({ sourceId: text, proposalId: text }, ['sourceId', 'proposalId']),
  'story.prepareLexicon': closed({ sourceId: text, proposalId: text }, ['sourceId','proposalId']),
  'story.resumeTimeGraph': closed({sourceId:text,proposalId:text,sourceSha256:{type:'string',pattern:'^[0-9a-f]{64}$'},frozenLexiconDigest:{type:'string',pattern:'^[0-9a-f]{64}$'}},['sourceId','proposalId','sourceSha256','frozenLexiconDigest']),
  'story.readComprehension': closed({ proposalId: text }, ['proposalId']),
  'story.adoptComprehension': closed({ proposalId: text }, ['proposalId']),
  'story.patchTimePoint': closed({ sourceId: text, tpId: text, patch: closed({
    duration_seconds: { type: 'number', exclusiveMinimum: 0 },
    duration_source: { type: 'string', enum: ['model_estimate','user_edit','workspace_override','measured_audio','media_observed'] },
    timeAnchorMode: { type: 'string', enum: ['opus_context','supplied_audio','audio_first_tts'] },
    audio_anchor_asset_id: { type: ['string','null'] }, action_summary: { type: 'string' },
    dialogue: { type: 'array', items: { type: 'object' } }, continuity: { type: 'object' },
  }, []) }, ['sourceId', 'tpId', 'patch']),
});

function blocked(code, message, jsonPath = '$.payload') {
  return { outcome: 'blocked', data: null, error: { code, message, jsonPath, retryable: false } };
}

/** Runtime presentation adapter. All source/proposal/graph authority stays with Story. */
export function createStoryOwnerPort({ application, store, readPort = null, resolvePolicyFlags, resolveWriteContext = async () => ({}) } = {}) {
  if (!application || typeof application.prepare !== 'function' || typeof application.read !== 'function'
    || typeof application.adopt !== 'function' || !store || typeof resolvePolicyFlags !== 'function'
    || typeof resolveWriteContext !== 'function') {
    throw new TypeError('Story owner port requires the Story application, store and policy resolver');
  }
  const storyReadPort = readPort ?? store.createStoryReadPort?.() ?? null;
  async function context(args, operation) {
    const { projectId, ownerAuthId, requestId, payload = {}, command = {} } = args;
    if (!projectId || !ownerAuthId || !requestId) return { denial: blocked('story_scope_required', 'Verified project, owner and request scope are required') };
    const schema = STORY_OWNER_PAYLOAD_SCHEMAS[operation];
    if (schema) {
      const result = validateJsonSchema(schema, payload);
      if (!result.valid) return { denial: blocked('invalid_story_payload', result.errors[0].message, '$.payload' + result.errors[0].jsonPath.slice(1)) };
    }
    const hostContext = await resolveWriteContext({ projectId, ownerAuthId, operation });
    return { value: { ...hostContext, projectId, ownerAuthId, principalId: args.principalId ?? ownerAuthId,
      requestId, contractVersion: command.contractVersion ?? '1.0.0',
      ...(command.expectedRevision !== undefined ? { expectedRevision: command.expectedRevision } : {}),
      ...(command.readSet ? { readSet: command.readSet } : {}), ...(command.limits ? { limits: command.limits } : {}) } };
  }
  return {
    async inspect(args) {
      const ctx = await context(args, 'story.inspect'); if (ctx.denial) return ctx.denial;
      if (typeof storyReadPort?.readWorkspaceStory !== 'function') return blocked('story_inspection_unavailable','Story inspection is unavailable on this owner.');
      const saved = await storyReadPort.readWorkspaceStory({...ctx.value,sourceId:args.payload.sourceId});
      if (!saved) return blocked('story_project_not_found','The Story project is unavailable in this caller scope.');
      if (args.payload.sourceId && saved.sourceId !== args.payload.sourceId) return blocked('story_source_not_found','The requested source is unavailable in this project.');
      const points=saved.timePoints ?? [], offset=args.payload.cursor ?? 0, limit=args.payload.limit ?? 10;
      const items=points.slice(offset,offset+limit), remaining=Math.max(0,points.length-offset-items.length);
      const entities=saved.entities ?? [], entityOffset=args.payload.entityCursor ?? 0, entityLimit=args.payload.entityLimit ?? 20;
      const entityItems=entities.slice(entityOffset,entityOffset+entityLimit), entityRemaining=Math.max(0,entities.length-entityOffset-entityItems.length);
      return {outcome:'applied',data:{projectId:args.projectId,sourceId:saved.sourceId ?? null,
        entities:entityItems,entityTotalItems:entities.length,entityRemainingItems:entityRemaining,entityContinuationCursor:entityRemaining ? entityOffset+entityItems.length : null,
        timePoints:items,totalItems:points.length,returnedCount:items.length,
        remainingItems:remaining,truncated:remaining>0,continuationCursor:remaining ? offset+items.length : null}};
    },
    async comprehend(args) {
      const ctx = await context(args, 'story.comprehend');
      if (ctx.denial) return ctx.denial;
      const policyFlags = await resolvePolicyFlags({ ...ctx.value, operation: 'story.comprehend' });
      if (policyFlags?.STORY_ATOM_TWO_STEP_ENABLED !== true) return blocked('story_two_step_disabled', 'Story comprehension is disabled by the current policy');
      const result = await application.prepare({ ...ctx.value, ...args.payload, policyFlags });
      const status = result.status;
      if (status === 'disabled' || status === 'unavailable') return blocked('story_comprehension_unavailable', 'Story comprehension is unavailable under this composition');
      return { outcome: status === 'failed' ? 'failed' : 'prepared', data: {
        ...result, projectId: args.projectId, comprehended: false, adoptionRequired: status === 'completed',
        nextAction: status === 'completed' ? 'Review the proposal, then use story.adoptComprehension.' : 'Inspect the retained proposal and its scoped advisories.',
      }, ...(status === 'failed' ? { error: { code: result.proposal?.failure?.code ?? 'story_comprehension_failed', message: 'The Story proposal did not complete; inspect its recorded attempts.', retryable: false } } : {}) };
    },
    async prepareLexicon(args) {
      const ctx=await context(args,'story.prepareLexicon');if(ctx.denial)return ctx.denial;
      if(typeof application.prepareLexicon!=='function')return blocked('story_phase_unavailable','This owner does not expose a frozen lexicon checkpoint');
      const result=await application.prepareLexicon({...ctx.value,...args.payload,policyFlags:await resolvePolicyFlags(ctx.value)});
      if(['disabled','unavailable'].includes(result.status))return blocked('story_comprehension_'+result.status,'The two-step comprehension owner is '+result.status+'.');
      return {outcome:result.status==='failed'?'failed':'prepared',data:{...result,adoptionRequired:false,
        nextAction:result.status==='lexicon_frozen'?'Review the frozen Class Lexicon with story.readComprehension, then use story.resumeTimeGraph with its source and lexicon digests.':'Inspect the retained phase; do not start another paid attempt.'}};
    },
    async resumeTimeGraph(args) {
      const ctx=await context(args,'story.resumeTimeGraph');if(ctx.denial)return ctx.denial;
      if(typeof application.resumeTimeGraph!=='function')return blocked('story_phase_unavailable','This owner does not expose frozen Time Graph continuation');
      const result=await application.resumeTimeGraph({...ctx.value,...args.payload,policyFlags:await resolvePolicyFlags(ctx.value)});
      if(['disabled','unavailable'].includes(result.status))return blocked('story_comprehension_'+result.status,'The two-step comprehension owner is '+result.status+'.');
      return {outcome:result.status==='failed'?'failed':result.status==='completed'?'prepared':'unchanged',data:{...result,
        adoptionRequired:result.status==='completed',nextAction:result.status==='completed'?'Review the proposal, then use story.adoptComprehension.':'Inspect the retained phase; no automatic paid retry is permitted.'}};
    },
    async readComprehension(args) {
      const ctx = await context(args, 'story.readComprehension'); if (ctx.denial) return ctx.denial;
      const result = await application.read({ ...ctx.value, proposalId: args.payload.proposalId });
      return result ? { outcome: 'applied', data: result } : blocked('story_proposal_not_found', 'The Story proposal was not found in this project');
    },
    async adoptComprehension(args) {
      const ctx = await context(args, 'story.adoptComprehension'); if (ctx.denial) return ctx.denial;
      const result = await application.adopt({ ...ctx.value, proposalId: args.payload.proposalId });
      return { outcome: result.replayed ? 'unchanged' : 'applied', data: result };
    },
    async patchTimePoint(args) {
      const ctx = await context(args, 'story.patchTimePoint'); if (ctx.denial) return ctx.denial;
      if (args.command?.expectedRevision === undefined) return blocked('story_revision_required', 'Read the TimePoint revision before editing it', '$.expectedRevision');
      return { outcome: 'applied', data: await store.patchTimePoint({ ...ctx.value, ...args.payload }) };
    },
    async patchCard(args) {
      const ctx = await context(args, 'story.patchCard'); if (ctx.denial) return ctx.denial;
      const allowed = new Set(['operation','targetId','cardType','naturalKey','facets','clearFields','authorship','renameTo','mergeFromIds','splitTargets','reason']);
      if (!args.payload || Object.keys(args.payload).some(key => !allowed.has(key))) return blocked('invalid_story_payload', 'Use the Story card patch payload; authority fields cannot be supplied');
      if (args.payload.operation !== 'create' && args.command?.expectedRevision === undefined) return blocked('story_revision_required', 'Read the card revision before editing it', '$.expectedRevision');
      return { outcome: 'applied', data: await store.patchCard({ ...ctx.value, ...args.payload }) };
    },
  };
}
