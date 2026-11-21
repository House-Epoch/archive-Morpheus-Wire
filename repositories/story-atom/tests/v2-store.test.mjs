import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateContract } from '@morpheus/contracts';
import {
  createStoryComprehensionApplication,
  sliceSourceToTimePoints,
  TWO_STEP_WIRE_FORMAT,
} from '@storyatom/story-atom/v2-comprehension';
import {
  createStoryV2Store,
  StoreError,
  generateEntityId,
  isEntityUlid,
  sliceStateIntervals,
  resolveStateAtTp,
} from '@storyatom/story-atom/v2-store';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const TEST_PREFIX = `v2store_${crypto.randomUUID().slice(0, 8)}`;
const USER_A = '11111111-1111-4111-8111-111111111111';
const USER_B = '22222222-2222-4222-8222-222222222222';
const SHA_SRC = 'a'.repeat(64);

let store;

describe('story-atom v2 Postgres Store, Dual Link Index, Stable Patching & Prop State', () => {
  before(async () => {
    store = createStoryV2Store();
    const [{ ok }] = await store.sql`SELECT 1 AS ok`;
    assert.equal(ok, 1);
  });

  after(async () => {
    if (!store) return;
    await store.sql`DELETE FROM story_private.domain_inbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await store.sql`DELETE FROM story_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await store.sql`DELETE FROM story_private.domain_command_receipts WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await store.sql`DELETE FROM story_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await store.sql`DELETE FROM story_private.projects WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await store.close();
  });

  it('has zero STAGE2_SA_ROOT or public.* table references in src/v2-store', async () => {
    const storeDir = path.resolve(__dirname, '../src/v2-store');
    const files = await fs.readdir(storeDir);
    for (const file of files) {
      const content = await fs.readFile(path.join(storeDir, file), 'utf8');
      assert.equal(content.includes('STAGE2_SA_ROOT'), false, `${file} must not reference STAGE2_SA_ROOT`);
      assert.equal(/\bpublic\.[a-z_]+/i.test(content), false, `${file} must not reference public.* tables`);
      assert.equal(/\bsa_runs\b/i.test(content), false, `${file} must not reference sa_runs`);
    }
  });

  it('retains the complete TP edit payload and requires owned measurement to lock audio timing', async () => {
    const projectId = `${TEST_PREFIX}_timing`;
    const sourceId = `${projectId}_source`;
    const scope = { projectId, ownerAuthId: USER_A, sourceId };
    await store.createProject({ projectId, ownerAuthId: USER_A, title: 'TimePoint timing' });
    await store.upsertSource({ ...scope, sourceSha256: SHA_SRC, assetId: 'asset_script' });
    const authored = {
      tp_id: 'tp_0001', ordinal: 1, source_text: 'The lantern goes dark.',
      duration_seconds: 2, duration_source: 'model_estimate', timeAnchorMode: 'opus_context',
      duration_range: [1.5, 2.5], duration_assumptions: ['one quiet beat'],
      sequence_ref: 'tp_0001/1', sequence_boundary: 'complete',
      present_entity_ids: [], mentioned_entity_ids: [], action_summary: 'Lantern goes dark.', dialogue: [],
    };
    const request = { ...scope, requestId: 'same-tp-submission', timePoints: [authored] };
    const { timePoints: [initial] } = await store.upsertTimePoints(request);
    assert.deepEqual(initial.durationRange, authored.duration_range);
    assert.deepEqual(initial.durationAssumptions, authored.duration_assumptions);
    assert.equal((await store.upsertTimePoints(request)).replayed, true);
    await assert.rejects(
      () => store.upsertTimePoints({ ...request, timePoints: [{ ...authored, action_summary: 'Different content.' }] }),
      (err) => err.code === 'idempotency_conflict',
    );

    const edit = { ...scope, tpId: 'tp_0001', expectedRevision: initial.revision };
    const claimedAnchor = {
      timeAnchorMode: 'supplied_audio', duration_source: 'measured_audio',
      duration_seconds: 3.5, audio_anchor_asset_id: 'asset_audio',
    };
    await assert.rejects(
      () => store.patchTimePoint({ ...edit, patch: { duration_source: 'measured_audio' } }),
      (err) => err.code === 'invalid_audio_anchor',
    );
    await assert.rejects(
      () => store.patchTimePoint({ ...edit, patch: claimedAnchor }),
      (err) => err.code === 'unverified_audio_anchor',
    );
    const audioStore = createStoryV2Store({
      sql: store.sql,
      readAudioObservation: async (args) => {
        assert.deepEqual(args, { ...scope, tpId: 'tp_0001', assetId: 'asset_audio', anchorMode: 'supplied_audio' });
        return { assetId: 'asset_audio', revision: 'alignment_2', startSeconds: 1.25, endSeconds: 4.75 };
      },
    });
    const { timePoint: anchored } = await audioStore.patchTimePoint({ ...edit, patch: claimedAnchor });
    assert.equal(anchored.narrativeDurationSeconds, 2);
    assert.equal(anchored.durationSeconds, 3.5);
    assert.deepEqual(anchored.audioObservation, {
      assetId: 'asset_audio', revision: 'alignment_2', startSeconds: 1.25, endSeconds: 4.75,
    });
    assert.deepEqual(anchored.durationRange, authored.duration_range);
  });

  it('retains a private full-source proposal for explicit adoption after an application restart', async () => {
    const projectId = `${TEST_PREFIX}_proposal`;
    const sourceId = `${projectId}_source`;
    const proposalId = `${projectId}_draft`;
    const sourceText = 'Bea raises the lantern. Dressed as the night watch, she steps onto the pier.';
    const sliced = sliceSourceToTimePoints(sourceText, { sourceId });
    const scope = { projectId, ownerAuthId: USER_A, sourceId, proposalId };
    await store.createProject({ projectId, ownerAuthId: USER_A, title: 'Adopted Story' });
    await store.upsertSource({ ...scope, sourceSha256: sliced.source_sha256, assetId: 'asset_script' });
    await store.sql`
      INSERT INTO story_private.project_members (project_id, owner_auth_id, principal_id, access_role)
      VALUES (${projectId}, ${USER_A}, ${USER_B}, 'viewer')
    `;
    const readPort = store.createStoryReadPort();
    const viewer = await readPort.resolveProjectAccess({ projectId, verifiedAuthId: USER_B });
    assert.deepEqual(viewer, { projectId, ownerAuthId: USER_A, accessRole: 'viewer' });
    assert.equal(await readPort.resolveProjectAccess({ projectId, verifiedAuthId: '33333333-3333-4333-8333-333333333333' }), null);
    let dispatched = 0;
    const application = createStoryComprehensionApplication({
      store,
      readSource: async ({ assetId }) => {
        assert.equal(assetId, 'asset_script');
        return sourceText;
      },
      invokeModel: async ({ stage, pool }) => {
        dispatched += 1;
        const parsed = stage === 'lexicon'
          ? { phase: 'lexicon', entities: [
              { slug: 'bea', name: 'Bea', cls: 'character' },
              { slug: 'night_watch', name: 'Night watch', cls: 'character', personaOf: 'bea' },
            ] }
          : stage === 'cache_ready'
            ? { phase: 'cache_ready', ready: true }
            : { phase: 'time_graph', wire_format: TWO_STEP_WIRE_FORMAT, tps: pool.coreTpIds.map((id) => ({
                tp: Number(id.slice(3)), d: 2.5, s: 'tp_0001/1:k', l: null, p: ['e1'], a: 'Bea raises the lantern.',
              })) };
        return { parsed, raw: JSON.stringify(parsed), stop_reason: 'end_turn' };
      },
    });
    const request = { ...scope, policyFlags: { STORY_ATOM_TWO_STEP_ENABLED: true } };
    const [prepared, duplicate] = await Promise.all([application.prepare(request), application.prepare(request)]);
    assert.ok([prepared.status, duplicate.status].includes('completed'));
    assert.equal(dispatched, 3);
    assert.equal((await readPort.getContextPacket({ projectId, ownerAuthId: USER_A })).entities.length, 0);
    assert.equal(await store.getComprehensionProposal({ ...scope, ownerAuthId: USER_B }), null);
    const [{ private_attempts }] = await store.sql`
      SELECT count(*)::int AS private_attempts FROM story_private.comprehension_attempts
      WHERE proposal_id = ${proposalId} AND request->'request' IS NOT NULL AND result->>'responseScope' = 'raw'
    `;
    assert.equal(private_attempts, 3);

    const restarted = createStoryV2Store();
    try {
      const readback = await restarted.getComprehensionProposal(scope);
      assert.equal(readback.status, 'completed');
      assert.equal(readback.result.coverage.accepted, sliced.tp_count);
      assert.ok(readback.result.attempts.every((attempt) => !Object.hasOwn(attempt, 'response')));
      const adopted = await restarted.adoptComprehensionProposal({ ...scope, requestId: 'adopt-proposal' });
      assert.equal(adopted.status, 'adopted');
      assert.equal(adopted.timePointCount, sliced.tp_count);
      assert.equal((await restarted.adoptComprehensionProposal({ ...scope, requestId: 'adopt-proposal' })).replayed, true);
      assert.equal((await restarted.getComprehensionProposal(scope)).status, 'adopted');
    } finally {
      await restarted.close();
    }
    const [{ personas }] = await store.sql`
      SELECT count(*)::int AS personas FROM story_private.known_facts
      WHERE project_id = ${projectId} AND predicate = 'persona_of'
    `;
    assert.equal(personas, 1);
  });

  it('enforces RLS isolation, assert_domain_writer_epoch, JCS deduplication, and atomic outbox commit', async () => {
    const projectId = `${TEST_PREFIX}_epoch_jcs`;
    await store.createProject({
      projectId,
      ownerAuthId: USER_A,
      title: 'Atomic Epoch & JCS Project',
    });

    // User B is blocked by RLS when querying or mutating User A's project
    const readPort = store.createStoryReadPort();
    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_B,
          requestId: 'req-userb-intrude',
          operation: 'create',
          cardType: 'event',
          facets: { summary: 'intrusion' },
        }),
      (err) => err instanceof StoreError && err.code === 'fence_missing',
    );
    const hiddenCheck = await readPort.getContextPacket({ projectId, ownerAuthId: USER_B });
    assert.equal(hiddenCheck.entities.length, 0);
    assert.equal(hiddenCheck.cards.length, 0);

    // Create card with requestId and nested object keys for JCS replay
    const first = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      requestId: 'req-jcs-1',
      operation: 'create',
      targetId: 'card_jcs_01',
      cardType: 'event',
      naturalKey: '@event:pier_arrival',
      facets: { summary: 'Elena arrives at the pier', meta: { b: 2, a: 1 } },
    });
    assert.equal(first.replayed, false);
    assert.ok(first.outboxEventId);

    // Reordered keys + identical semantic fields replay cleanly without duplicating outbox
    const replay = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      requestId: 'req-jcs-1',
      operation: 'create',
      targetId: 'card_jcs_01',
      cardType: 'event',
      naturalKey: '@event:pier_arrival',
      facets: { meta: { a: 1, b: 2 }, summary: 'Elena arrives at the pier' },
    });
    assert.equal(replay.replayed, true);
    assert.equal(replay.outboxEventId, first.outboxEventId);

    const outboxRows = await store.sql`
      SELECT event_id FROM story_private.domain_outbox
      WHERE project_id = ${projectId} AND aggregate_id = 'card_jcs_01'
    `;
    assert.equal(outboxRows.length, 1);

    // Same requestId with mutated payload throws 409 idempotency_conflict
    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_A,
          requestId: 'req-jcs-1',
          operation: 'create',
          targetId: 'card_jcs_01',
          cardType: 'event',
          naturalKey: '@event:pier_arrival',
          facets: { summary: 'Mutated payload' },
        }),
      (err) => err instanceof StoreError && err.code === 'idempotency_conflict' && err.httpStatus === 409,
    );

    // Advance epoch 1 -> 2; stale epoch=1 writer must fail with 409 stale_authority_epoch and roll back
    await store.advanceWriteFence({
      projectId,
      ownerAuthId: USER_A,
      activeImplementation: 'candidate',
      nextEpoch: 2,
    });

    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_A,
          requestId: 'req-stale-epoch',
          expectedEpoch: 1,
          callerImpl: 'v2_primary',
          operation: 'create',
          targetId: 'card_stale_should_rollback',
          cardType: 'event',
          facets: { summary: 'must roll back' },
        }),
      (err) => err instanceof StoreError && err.code === 'stale_authority_epoch' && err.httpStatus === 409,
    );

    const rolledBack = await readPort.getCard({ projectId, ownerAuthId: USER_A, cardId: 'card_stale_should_rollback' });
    assert.equal(rolledBack, null);
  });

  it('implements patchCard & Class Lexicon stable identity, rename without ID change, merge/split tombstones, and worker/proposal hygiene (T05, T06)', async () => {
    const projectId = `${TEST_PREFIX}_identity`;
    await store.createProject({ projectId, ownerAuthId: USER_A, title: 'Stable Identity' });
    const readPort = store.createStoryReadPort();

    // 1. Class Lexicon entity rename preserves ent_<ulid>
    const elenaId = generateEntityId();
    assert.equal(isEntityUlid(elenaId), true);
    await store.upsertClassLexiconEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: elenaId,
      canonicalName: 'elena_vance',
      displayLabel: 'Elena Vance',
      entityClass: 'character',
      baseAppearance: 'dark wool coat, silver hairpin',
      evidenceTps: ['tp_0001'],
    });
    const renamedEnt = await store.renameEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: elenaId,
      expectedRevision: 1,
      canonicalName: 'captain_elena_vance',
      displayLabel: 'Captain Elena Vance',
    });
    assert.equal(renamedEnt.idPreserved, true);
    assert.equal(renamedEnt.entity.entityId, elenaId);
    assert.equal(renamedEnt.entity.revision, 2);

    // 2. Entity merge & split tombstones
    const dupId = generateEntityId();
    await store.upsertClassLexiconEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: dupId,
      canonicalName: 'stranger_on_pier',
      displayLabel: 'Stranger on Pier',
      entityClass: 'character',
      evidenceTps: ['tp_0002'],
    });
    const mergedEnt = await store.mergeEntities({
      projectId,
      ownerAuthId: USER_A,
      sourceEntityIds: [dupId],
      targetEntityId: elenaId,
      expectedRevision: 2,
      reason: 'confirmed_same_character',
    });
    assert.equal(mergedEnt.tombstones[0].mergedInto, elenaId);
    const retiredDup = await readPort.getEntity({ projectId, ownerAuthId: USER_A, entityId: dupId });
    assert.equal(retiredDup.authorship, 'retired');

    const guardGroupId = generateEntityId();
    await store.upsertClassLexiconEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: guardGroupId,
      canonicalName: 'harbor_guards',
      displayLabel: 'Harbor Guards',
      entityClass: 'character',
    });
    const splitEnt = await store.splitEntity({
      projectId,
      ownerAuthId: USER_A,
      sourceEntityId: guardGroupId,
      expectedRevision: 1,
      newEntities: [
        { canonicalName: 'guard_marcus', displayLabel: 'Guard Marcus' },
        { canonicalName: 'guard_lydia', displayLabel: 'Guard Lydia' },
      ],
    });
    assert.equal(splitEnt.retiredEntity.authorship, 'retired');
    assert.equal(splitEnt.tombstone.kind, 'split');
    assert.equal(splitEnt.createdEntities.length, 2);
    assert.equal(splitEnt.tombstone.splitInto.length, 2);

    // 3. patchCard preserves omitted fields, rejects stale expectedRevision, renames without ID change
    const createdCard = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_wardrobe_01',
      cardType: 'wardrobe',
      naturalKey: '@wardrobe:navy_coat',
      facets: { entityId: elenaId, garmentSummary: 'heavy navy wool coat', collar: 'high', pocket: 'brass_zip' },
    });
    assert.equal(createdCard.card.revision, 1);

    const patchedCard = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'patch',
      targetId: 'card_wardrobe_01',
      expectedRevision: 1,
      facets: { collar: 'turned_up' },
    });
    assert.equal(patchedCard.card.revision, 2);
    assert.equal(patchedCard.card.facets.garmentSummary, 'heavy navy wool coat');
    assert.equal(patchedCard.card.facets.pocket, 'brass_zip');
    assert.equal(patchedCard.card.facets.collar, 'turned_up');

    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_A,
          operation: 'patch',
          targetId: 'card_wardrobe_01',
          expectedRevision: 1,
          facets: { collar: 'stale_edit' },
        }),
      (err) => err instanceof StoreError && err.code === 'revision_conflict' && err.httpStatus === 409,
    );

    const renamedCard = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'rename',
      targetId: 'card_wardrobe_01',
      expectedRevision: 2,
      renameTo: { naturalKey: '@wardrobe:captain_storm_coat', displayName: 'Captain Storm Coat' },
    });
    assert.equal(renamedCard.idPreserved, true);
    assert.equal(renamedCard.card.cardId, 'card_wardrobe_01');
    assert.equal(renamedCard.card.naturalKey, '@wardrobe:captain_storm_coat');

    // 4. Card merge & split tombstones
    const cardB = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_wardrobe_02',
      cardType: 'wardrobe',
      naturalKey: '@wardrobe:alt_coat',
      facets: { lining: 'red_flannel' },
    });
    assert.equal(cardB.card.cardId, 'card_wardrobe_02');

    const mergedCard = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'merge',
      targetId: 'card_wardrobe_01',
      expectedRevision: 3,
      mergeFromIds: ['card_wardrobe_02'],
    });
    assert.equal(mergedCard.card.facets.lining, 'red_flannel');
    assert.equal(mergedCard.tombstones[0].mergedInto, 'card_wardrobe_01');
    const retiredCardB = await readPort.getCard({ projectId, ownerAuthId: USER_A, cardId: 'card_wardrobe_02' });
    assert.equal(retiredCardB.authorship, 'retired');
    assert.equal(retiredCardB.facets._tombstone.kind, 'merged');

    const splitCardRes = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'split',
      targetId: 'card_wardrobe_01',
      expectedRevision: 4,
      splitTargets: [
        { naturalKey: '@wardrobe:storm_coat_outer', facets: { layer: 'outer' } },
        { naturalKey: '@wardrobe:storm_coat_vest', facets: { layer: 'inner' } },
      ],
    });
    assert.equal(splitCardRes.retiredCard.authorship, 'retired');
    assert.equal(splitCardRes.tombstone.kind, 'split');
    assert.equal(splitCardRes.createdCards.length, 2);

    // 5. Forged worker operational fields rejected & proposals never auto-adopt from summary/validation (T06)
    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_A,
          workerMode: true,
          operation: 'create',
          targetId: 'card_forged',
          cardType: 'event',
          facets: { summary: 'forged' },
          rawSubmission: {
            contract: 'story.card_patch/1',
            projectId,
            targetKind: 'card',
            targetId: 'card_forged',
            operation: 'create',
            facets: { summary: 'forged' },
            receipt: { ok: true },
          },
        }),
      (err) => err instanceof StoreError && err.code === 'worker_contract_violation' && err.httpStatus === 422,
    );

    await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_proposal_01',
      cardType: 'event',
      authorship: 'proposal',
      facets: { summary: 'Proposed harbor explosion' },
    });
    const summaryPass = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'patch',
      targetId: 'card_proposal_01',
      expectedRevision: 1,
      callerKind: 'summary_or_validation',
      authorship: 'authored',
      facets: { summaryChecked: true },
    });
    assert.equal(summaryPass.card.authorship, 'proposal', 'Summary/validation pass must NEVER auto-adopt a proposal');
  });

  it('enforces Dual Link Index separation, distinct disguise personas, and pending dependency holds', async () => {
    const projectId = `${TEST_PREFIX}_dual_index`;
    await store.createProject({ projectId, ownerAuthId: USER_A, title: 'Dual Link Index' });
    const readPort = store.createStoryReadPort();

    const performerId = generateEntityId();
    const disguiseId = generateEntityId();

    await store.upsertClassLexiconEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: performerId,
      canonicalName: 'julian_thorne',
      displayLabel: 'Julian Thorne',
      entityClass: 'character',
    });
    // Disguise / alternate persona stays a distinct linked entity in class_lexicon
    await store.upsertClassLexiconEntity({
      projectId,
      ownerAuthId: USER_A,
      entityId: disguiseId,
      canonicalName: 'the_dockmaster',
      displayLabel: 'The Dockmaster',
      entityClass: 'character',
      personaOfEntityId: performerId,
      temporalScope: 'act_1',
    });

    const pRow = await readPort.getEntity({ projectId, ownerAuthId: USER_A, entityId: performerId });
    const dRow = await readPort.getEntity({ projectId, ownerAuthId: USER_A, entityId: disguiseId });
    assert.notEqual(pRow.entityId, dRow.entityId);

    // Create a card referencing valid entity + card links
    await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_event_01',
      cardType: 'event',
      naturalKey: '@event:dock_meeting',
      facets: { summary: 'Dockmaster greets Elena' },
      links: [{ kind: 'entity', ref: `@entity:${disguiseId}` }],
    });

    // Crossed Dual Link Index MUST reject (@card passed as entity, ent_<ulid> passed as card)
    const crossedRes = await readPort.resolveLinks({
      projectId,
      ownerAuthId: USER_A,
      references: [
        { kind: 'entity', ref: '@event:dock_meeting' },
        { kind: 'card', ref: performerId },
      ],
    });
    assert.equal(crossedRes.valid, false);
    assert.equal(crossedRes.errors[0].code, 'dual_index_mismatch');
    assert.equal(crossedRes.errors[1].code, 'dual_index_mismatch');

    // Out-of-order valid submission holds as `pending` with ordered `prerequisite_notice`s
    const pendingRes = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_shot_oot',
      cardType: 'shot',
      naturalKey: '@shot:dock_opening',
      facets: { description: 'Wide shot of the dock' },
      dependencyCheck: {
        contractId: 'media.shot_packet/1',
        item: {
          presentationPlanRevision: 2,
          requiredReferenceAssetIds: ['asset_ref_dock'],
          timeAnchorMode: 'supplied_audio',
          audioAnchorAssetId: 'asset_audio_dock',
        },
      },
      availableRevisions: { 'story.presentation_plan/1': 1 },
      availableIds: [],
    });
    assert.equal(pendingRes.dependencyStatus, 'pending');
    assert.equal(pendingRes.prerequisite_notice.length, 3);
    assert.deepEqual(
      pendingRes.prerequisite_notice.map((n) => n.order),
      [1, 2, 3],
    );
    assert.equal(pendingRes.prerequisite_notice.every((n) => n.blocking === false), true);
    assert.equal(pendingRes.card.facets._dependencyStatus, 'pending');
  });

  it('slices State intervals, detects Wardrobe-vs-State conflicts with whereToFix/howToFix, handles fluid presentation_plan, frameManifest, prop State/Progression, and deletion barrier (T19, T20, T44)', async () => {
    const projectId = `${TEST_PREFIX}_full_story`;
    await store.createProject({ projectId, ownerAuthId: USER_A, title: 'Full Story House' });
    const readPort = store.createStoryReadPort();

    const ariaId = generateEntityId();
    const ariaDisguiseId = generateEntityId();
    const butlerId = generateEntityId();
    const parlorLocId = generateEntityId();
    const goBoardId = generateEntityId();

    await store.upsertClassLexiconEntity({
      projectId, ownerAuthId: USER_A, entityId: ariaId,
      canonicalName: 'aria_chen', displayLabel: 'Aria Chen', entityClass: 'character',
    });
    await store.upsertClassLexiconEntity({
      projectId, ownerAuthId: USER_A, entityId: ariaDisguiseId,
      canonicalName: 'masked_guest', displayLabel: 'Masked Guest', entityClass: 'character',
      personaOfEntityId: ariaId,
    });
    await store.upsertClassLexiconEntity({
      projectId, ownerAuthId: USER_A, entityId: butlerId,
      canonicalName: 'butler_hale', displayLabel: 'Butler Hale', entityClass: 'character',
    });
    await store.upsertClassLexiconEntity({
      projectId, ownerAuthId: USER_A, entityId: parlorLocId,
      canonicalName: 'east_parlor', displayLabel: 'East Parlor', entityClass: 'location',
    });
    await store.upsertClassLexiconEntity({
      projectId, ownerAuthId: USER_A, entityId: goBoardId,
      canonicalName: 'kaya_go_board', displayLabel: 'Kaya Go Board', entityClass: 'prop',
      baseAppearance: 'warm golden kaya wood 19x19 Go board with slate and clamshell stones',
    });

    await store.upsertSource({
      projectId, ownerAuthId: USER_A, sourceId: 'src_01',
      sourceSha256: SHA_SRC, assetId: 'asset_script_01',
    });

    await store.upsertTimePoints({
      projectId,
      ownerAuthId: USER_A,
      sourceId: 'src_01',
      timePoints: [
        {
          tp_id: 'tp_0001', ordinal: 1, token_count: 25,
          source_text: 'The masked guest enters the east parlor beside the Go board.',
          duration_seconds: 3.5, duration_source: 'model_estimate', timeAnchorMode: 'opus_context',
          sequence_ref: 'scn_parlor_01', sequence_boundary: 'starts',
          location_entity_id: parlorLocId,
          present_entity_ids: [ariaDisguiseId, butlerId, goBoardId],
          mentioned_entity_ids: [goBoardId],
          visibleEntityIds: [ariaDisguiseId], // butler is present-not-visible!
          action_summary: 'Masked guest enters the parlor.',
          dialogue: [],
        },
        {
          tp_id: 'tp_0002', ordinal: 2, token_count: 25,
          source_text: 'Rain splatters the window as a stone is placed at Q16.',
          duration_seconds: 4.0, duration_source: 'measured_audio', timeAnchorMode: 'supplied_audio',
          audio_anchor_asset_id: 'asset_audio_02',
          sequence_ref: 'scn_parlor_01', sequence_boundary: 'continues',
          location_entity_id: parlorLocId,
          present_entity_ids: [ariaDisguiseId, goBoardId],
          mentioned_entity_ids: [],
          action_summary: 'Stone placed at Q16.',
          dialogue: [
            {
              utterance_ref: 'utt_1', utterance_boundary: 'complete',
              speaker_turn_ref: 'turn_1', speaker_turn_boundary: 'complete',
              speaker_entity_id: ariaDisguiseId, delivery_mode: 'physically_spoken',
              text: 'Your move is late.',
            },
          ],
        },
        {
          tp_id: 'tp_0003', ordinal: 3, token_count: 25,
          source_text: 'A sudden group capture clears three stones.',
          duration_seconds: 3.25, duration_source: 'model_estimate', timeAnchorMode: 'opus_context',
          sequence_ref: 'scn_parlor_02', sequence_boundary: 'starts',
          location_entity_id: parlorLocId,
          present_entity_ids: [ariaId, goBoardId],
          mentioned_entity_ids: [],
          action_summary: 'Capture on the Go board.',
          dialogue: [],
        },
        {
          tp_id: 'tp_0004', ordinal: 4, token_count: 25,
          source_text: 'The board is reset for a new match.',
          duration_seconds: 2.75, duration_source: 'model_estimate', timeAnchorMode: 'opus_context',
          sequence_ref: 'scn_parlor_02', sequence_boundary: 'ends',
          location_entity_id: parlorLocId,
          present_entity_ids: [ariaId, goBoardId],
          mentioned_entity_ids: [],
          action_summary: 'Board reset.',
          dialogue: [],
        },
      ],
    });

    // 1. Engine-sliced State intervals from Progression transitions
    const slicedRes = await store.sliceAndSaveEntityStates({
      projectId,
      ownerAuthId: USER_A,
      entityId: ariaDisguiseId,
      sourceId: 'src_01',
      baseline: { stateLabel: 'dry_evening_attire', wearTags: ['crisp_silk'] },
      progressions: [
        {
          progressionId: 'prog_rain_splatter',
          triggerTpId: 'tp_0002',
          toStateLabel: 'rain_soaked_attire',
          toWearTags: ['rain_soaked', 'hem_fray'],
        },
      ],
    });
    assert.equal(slicedRes.outlines.length, 2);
    assert.deepEqual(slicedRes.outlines[0].tpSpan, ['tp_0001', 'tp_0001']);
    assert.deepEqual(slicedRes.outlines[1].tpSpan, ['tp_0002', 'tp_0004']);
    const seekEarly = resolveStateAtTp({
      intervals: slicedRes.outlines,
      tpId: 'tp_0001',
      timePoints: [
        { tp_id: 'tp_0001', ordinal: 1 },
        { tp_id: 'tp_0002', ordinal: 2 },
        { tp_id: 'tp_0003', ordinal: 3 },
        { tp_id: 'tp_0004', ordinal: 4 },
      ],
    });
    assert.equal(seekEarly.stateLabel, 'dry_evening_attire');

    // 2. Wardrobe vs State conflict alert (sleeveless dress + sleeve_tear -> contract.conflict_alert/1)
    await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_wardrobe_sleeveless',
      cardType: 'wardrobe',
      naturalKey: '@wardrobe:blue_silk_dress',
      facets: { entityId: ariaDisguiseId, garmentSummary: 'sleeveless sapphire silk dress' },
    });
    const badStateRes = await store.patchCard({
      projectId,
      ownerAuthId: USER_A,
      operation: 'create',
      targetId: 'card_state_bad_wear',
      cardType: 'state',
      naturalKey: '@state:storm_arrival',
      facets: {
        entityId: ariaDisguiseId,
        wardrobeCardId: 'card_wardrobe_sleeveless',
        stateLabel: 'storm_arrival',
        wearTags: ['rain_soaked', 'sleeve_tear'],
        tpSpan: ['tp_0002', 'tp_0002'],
      },
    });
    assert.equal(badStateRes.conflictAlerts.length, 1);
    const alert = badStateRes.conflictAlerts[0];
    assert.equal(validateContract('contract.conflict_alert/1', alert).valid, true);
    assert.equal(alert.blocking, false);
    assert.equal(alert.whereToFix.primaryCardId, 'card_state_bad_wear');
    assert.equal(alert.whereToFix.conflictingCardId, 'card_wardrobe_sleeveless');
    assert.ok(alert.howToFix.includes('card_state_bad_wear'));
    assert.equal(alert.suggestedPatches[0].operation, 'replace');

    // 3. Prop State/Progression (T44): two independent occurrences sharing Go-board base appearance
    await store.upsertPropState({
      projectId, ownerAuthId: USER_A, cardId: 'prop_p1_init', propEntityId: goBoardId,
      occurrenceId: 'occ_parlor', arrangementMode: 'exact_grid', stateLabel: 'opening_joseki',
      tpSpan: ['tp_0001', 'tp_0001'], gridLayout: { black: ['Q16'], white: ['D4'] },
    });
    await store.upsertPropState({
      projectId, ownerAuthId: USER_A, cardId: 'prop_p1_mid', propEntityId: goBoardId,
      occurrenceId: 'occ_parlor', arrangementMode: 'exact_grid', stateLabel: 'developed_capture',
      tpSpan: ['tp_0002', 'tp_0003'], gridLayout: { black: ['Q16', 'Q15'], white: ['D4'] },
    });
    await store.upsertPropState({
      projectId, ownerAuthId: USER_A, cardId: 'prop_p1_reset', propEntityId: goBoardId,
      occurrenceId: 'occ_parlor', arrangementMode: 'descriptive_layout', stateLabel: 'reset_empty_board',
      tpSpan: ['tp_0004', 'tp_0004'], descriptiveSummary: 'Empty 19x19 board after reset',
    });
    await store.upsertPropState({
      projectId, ownerAuthId: USER_A, cardId: 'prop_occ2_init', propEntityId: goBoardId,
      occurrenceId: 'occ_courtyard', arrangementMode: 'descriptive_layout', stateLabel: 'courtyard_endgame',
      tpSpan: ['tp_0001', 'tp_0004'], descriptiveSummary: 'Dense mid-endgame cluster in courtyard',
    });

    // Missing transition target emits nonblocking advisory instead of failing
    const missingProg = await store.upsertPropProgression({
      projectId, ownerAuthId: USER_A, progressionId: 'prog_missing_ref',
      propEntityId: goBoardId, occurrenceId: 'occ_parlor',
      fromStateCardRef: 'prop_p1_mid', toStateCardRef: 'prop_nonexistent', triggerTpId: 'tp_0003',
    });
    assert.equal(missingProg.advisories.length, 1);
    assert.equal(missingProg.advisories[0].blocking, false);

    // Backward seek and independent occurrence checks
    const parlorAtTp1 = await readPort.getPropStateAt({
      projectId, ownerAuthId: USER_A, propEntityId: goBoardId, occurrenceId: 'occ_parlor', tpId: 'tp_0001', sourceId: 'src_01',
    });
    const parlorAtTp3 = await readPort.getPropStateAt({
      projectId, ownerAuthId: USER_A, propEntityId: goBoardId, occurrenceId: 'occ_parlor', tpId: 'tp_0003', sourceId: 'src_01',
    });
    const courtyardAtTp1 = await readPort.getPropStateAt({
      projectId, ownerAuthId: USER_A, propEntityId: goBoardId, occurrenceId: 'occ_courtyard', tpId: 'tp_0001', sourceId: 'src_01',
    });
    assert.equal(parlorAtTp1.resolvedState.stateLabel, 'opening_joseki');
    assert.equal(parlorAtTp3.resolvedState.stateLabel, 'developed_capture');
    assert.equal(courtyardAtTp1.resolvedState.stateLabel, 'courtyard_endgame');
    assert.equal(parlorAtTp1.reusesBaseAppearance, true);

    // 4. frameManifest (StoryReadPort): visible vs present-not-visible + persona performer + props + dialogue (T19)
    const manifestTp1 = await readPort.getFrameManifest({
      projectId, ownerAuthId: USER_A, sourceId: 'src_01', tpId: 'tp_0001',
      occurrenceByPropId: { [goBoardId]: 'occ_parlor' },
    });
    assert.equal(validateContract('story.resolved_scene/1', {
      contract: manifestTp1.contract,
      projectId: manifestTp1.projectId,
      sceneId: manifestTp1.sceneId,
      revision: manifestTp1.revision,
      frameManifest: manifestTp1.frameManifest,
    }).valid, true);
    assert.deepEqual(manifestTp1.frameManifest.visibleEntityIds, [ariaDisguiseId]);
    assert.deepEqual(manifestTp1.frameManifest.presentEntityIds, [ariaDisguiseId, butlerId]);
    assert.equal(manifestTp1.frameManifest.omittedCount, 1);
    assert.equal(manifestTp1.detail.visible[0].performerEntityId, ariaId);
    assert.equal(manifestTp1.detail.propsVisible[0].resolvedState.stateLabel, 'opening_joseki');

    const manifestTp2 = await readPort.getFrameManifest({
      projectId, ownerAuthId: USER_A, sourceId: 'src_01', tpId: 'tp_0002',
    });
    assert.equal(manifestTp2.detail.dialogue[0].text, 'Your move is late.');

    // 5. presentation_plan + workspace_tp_overrides + isolated facet invalidation (T20)
    await store.upsertPresentationPlan({
      projectId,
      ownerAuthId: USER_A,
      outputWorkspaceId: 'ws_film',
      medium: 'film_cut',
      planRevision: 1,
      timeAnchorMode: 'supplied_audio',
      items: [
        { shotOrPageId: 'shot_01', orderIndex: 0, tpSpan: ['tp_0001', 'tp_0002'], duration_seconds: 7.5, audio_anchor_asset_id: 'asset_audio_02' },
        { shotOrPageId: 'shot_02', orderIndex: 1, tpSpan: ['tp_0003', 'tp_0004'], duration_seconds: 6.0, audio_anchor_asset_id: null },
      ],
    });
    const beforeTimeline = await readPort.getPresentationTimeline({
      projectId, ownerAuthId: USER_A, outputWorkspaceId: 'ws_film', medium: 'film_cut', sourceId: 'src_01',
    });
    assert.equal(beforeTimeline.totalDurationSeconds, 13.5);

    // Mutate only tp_0001 duration via workspace_tp_overrides -> shot_01 fingerprint changes, shot_02 stays identical!
    await store.setWorkspaceTpOverride({
      projectId, ownerAuthId: USER_A, outputWorkspaceId: 'ws_film', tpId: 'tp_0001', overrideDurationSeconds: 5.25,
    });
    const afterTimeline = await readPort.getPresentationTimeline({
      projectId, ownerAuthId: USER_A, outputWorkspaceId: 'ws_film', medium: 'film_cut', sourceId: 'src_01',
    });
    assert.equal(afterTimeline.items[0].duration_seconds, 9.25);
    assert.equal(afterTimeline.items[1].duration_seconds, 6.0);
    assert.notEqual(afterTimeline.items[0].dependencyFingerprint, beforeTimeline.items[0].dependencyFingerprint);
    assert.equal(afterTimeline.items[1].dependencyFingerprint, beforeTimeline.items[1].dependencyFingerprint);

    // 6. runtime.project_deletion/1 idempotent inbox barrier
    const delEvt1 = crypto.randomUUID();
    const delQuiesce = await store.handleProjectDeletionEvent({
      eventId: delEvt1,
      projectId,
      ownerAuthId: USER_A,
      deletionId: 'del_01',
      lifecycleState: 'quiescing',
      schemasCleared: ['story_private'],
    });
    assert.equal(delQuiesce.status, 'applied');

    // Duplicate delivery replays idempotently
    const delQuiesceReplay = await store.handleProjectDeletionEvent({
      eventId: delEvt1,
      projectId,
      ownerAuthId: USER_A,
      deletionId: 'del_01',
      lifecycleState: 'quiescing',
      schemasCleared: ['story_private'],
    });
    assert.equal(delQuiesceReplay.status, 'replayed');

    // Same eventId with different payload quarantines & throws 409
    await assert.rejects(
      () =>
        store.handleProjectDeletionEvent({
          eventId: delEvt1,
          projectId,
          ownerAuthId: USER_A,
          deletionId: 'del_01',
          lifecycleState: 'deleted',
          schemasCleared: ['story_private'],
        }),
      (err) => err instanceof StoreError && err.code === 'inbox_payload_conflict' && err.httpStatus === 409,
    );

    // Quiescing fence blocks new writes with 423 fence_lifecycle_blocked
    await assert.rejects(
      () =>
        store.patchCard({
          projectId,
          ownerAuthId: USER_A,
          operation: 'create',
          cardType: 'event',
          facets: { summary: 'blocked while quiescing' },
        }),
      (err) => err instanceof StoreError && err.code === 'fence_lifecycle_blocked' && err.httpStatus === 423,
    );

    // Final deleted event cascades project data while preserving fence & inbox
    const delEvt2 = crypto.randomUUID();
    const delFinal = await store.handleProjectDeletionEvent({
      eventId: delEvt2,
      projectId,
      ownerAuthId: USER_A,
      deletionId: 'del_01',
      lifecycleState: 'deleted',
      schemasCleared: ['story_private'],
    });
    assert.equal(delFinal.status, 'applied');
    assert.equal(delFinal.projectDeleted, true);
  });
});
