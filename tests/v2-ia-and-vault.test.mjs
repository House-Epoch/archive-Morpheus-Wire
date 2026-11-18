import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  PROJECT_DESTINATIONS,
  PROJECT_LENSES,
  adaptLegacyProjectId,
  preserveReturnHash,
  resolveProjectLocation,
  resolveProjectLocationAsync,
  serializeProjectLocation,
} from '../src/studio/v2/resolveProjectLocation.mjs';

import {
  createInitialProjectLocationState,
  createLocationRequestGuard,
  projectLocationReducer,
} from '../src/studio/v2/projectLocationState.mjs';

import {
  BYO_PROVIDERS,
  buildVaultWritePayload,
  formatMaskedHint,
  sanitizeMaskedConnection,
  scanForForbiddenVaultOrWalletData,
} from '../src/studio/v2/vaultHelpers.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STUDIO_ROOT = path.resolve(__dirname, '..');
const STORY_ATOM_ROOT = fs.existsSync(path.resolve(STUDIO_ROOT, '..', 'story-atom'))
  ? path.resolve(STUDIO_ROOT, '..', 'story-atom')
  : path.resolve(STUDIO_ROOT, '..', 'morpheus-v2-story-atom');
const STORY_ATOM_NARRATIVE_LENS = path.resolve(
  STORY_ATOM_ROOT,
  'display',
  'graph-navigator',
  'src',
  'narrative-lens.ts',
);

test('resolveProjectLocation opens deep-linked rooms directly without in-memory pickProject() redirect (N06)', async () => {
  const hash =
    '#/studio/project_lantern_01/production?output=ws_comic_2&scene=sc_01&shot=tp_0004&entity=ent_01&asset=ast_09&run=run_77&lens=narrative&range=2-8&conversation=conv_3';
  const res = resolveProjectLocation(hash);
  assert.equal(res.ok, true);
  assert.equal(res.kind, 'project');
  assert.equal(res.location.contract, 'studio.project_location/1');
  assert.equal(res.location.projectId, 'project_lantern_01');
  assert.equal(res.location.destination, 'production');
  assert.equal(res.location.outputWorkspaceId, 'ws_comic_2');
  assert.equal(res.location.storySceneId, 'sc_01');
  assert.equal(res.location.shotId, 'tp_0004');
  assert.equal(res.location.entityId, 'ent_01');
  assert.equal(res.location.assetId, 'ast_09');
  assert.equal(res.location.runId, 'run_77');
  assert.equal(res.location.lens, 'narrative');
  assert.deepEqual(res.location.range, [2, 8]);
  assert.equal(res.location.conversationId, 'conv_3');

  // Round-trip serialization and sign-in return preservation keep deep link intact.
  const preserved = preserveReturnHash(hash);
  assert.equal(preserved, res.canonicalHash);
  const reParsed = resolveProjectLocation(preserved);
  assert.equal(reParsed.ok, true);
  assert.deepEqual(reParsed.location, res.location);

  // Supports all 7 primary destinations and 5 non-mutating lenses.
  assert.deepEqual(PROJECT_DESTINATIONS, ['overview', 'story', 'graph', 'scenes','references', 'production', 'delivery']);
  assert.deepEqual(PROJECT_LENSES, ['focused', 'detailed', 'narrative', 'list', 'timeline']);
  for (const dest of PROJECT_DESTINATIONS) {
    for (const lens of PROJECT_LENSES) {
      const round = resolveProjectLocation(
        serializeProjectLocation({ ...res.location, destination: dest, lens }),
      );
      assert.equal(round.ok, true);
      assert.equal(round.location.destination, dest);
      assert.equal(round.location.lens, lens);
    }
  }
});

test('resolveProjectLocation handles legacy IDs, UUIDs, and explicit error states', async () => {
  const uuid = '123e4567-e89b-12d3-a456-426614174000';
  const uuidRes = resolveProjectLocation(`#/studio/${uuid}/story`);
  assert.equal(uuidRes.ok, true);
  assert.equal(uuidRes.adaptedFrom, 'uuid');
  assert.equal(uuidRes.location.projectId, uuid);

  const aliasRes = adaptLegacyProjectId('receipt_legacy_99', { receipt_legacy_99: 'project_mapped_99' });
  assert.deepEqual(aliasRes, { projectId: 'project_mapped_99', adaptedFrom: 'alias' });

  const malformed = resolveProjectLocation('#/studio/..%2Fetc%2Fpasswd/overview');
  assert.equal(malformed.ok, false);
  assert.equal(malformed.reason, 'invalid_target');

  const unauth = await resolveProjectLocationAsync('#/studio/project_secret/overview', async () => ({
    authorized: false,
    status: 'unauthorized',
  }));
  assert.equal(unauth.ok, false);
  assert.equal(unauth.reason, 'unauthorized');
  assert.equal(unauth.recoveryHash, '#/studio');

  const deleted = await resolveProjectLocationAsync('#/studio/project_gone/delivery', async () => ({
    authorized: false,
    status: 'deleted',
  }));
  assert.equal(deleted.ok, false);
  assert.equal(deleted.reason, 'deleted');
});

test('projectLocationReducer decouples conversationId from outputWorkspaceId (N07) and preserves selections across lenses', () => {
  let state = createInitialProjectLocationState('project_alpha', {
    destination: 'production',
    outputWorkspaceId: 'ws_comic_1',
    conversationId: 'conv_a',
    storySceneId: 'sc_2',
    entityId: 'ent_hero',
    lens: 'focused',
  });

  // Switching conversation NEVER mutates outputWorkspaceId.
  state = projectLocationReducer(state, { type: 'SELECT_CONVERSATION', conversationId: 'conv_b' });
  assert.equal(state.location.conversationId, 'conv_b');
  assert.equal(state.location.outputWorkspaceId, 'ws_comic_1');

  // Switching outputWorkspaceId NEVER discards or mutates conversationId.
  state = projectLocationReducer(state, { type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: 'ws_trailer_1' });
  assert.equal(state.location.outputWorkspaceId, 'ws_trailer_1');
  assert.equal(state.location.conversationId, 'conv_b');

  // Switching among the 5 non-mutating lenses preserves all selected IDs.
  state = projectLocationReducer(state, { type: 'SELECT_LENS', lens: 'narrative' });
  assert.equal(state.location.lens, 'narrative');
  assert.equal(state.location.storySceneId, 'sc_2');
  assert.equal(state.location.entityId, 'ent_hero');
  assert.equal(state.location.outputWorkspaceId, 'ws_trailer_1');

  // Incompatible method triggers explicit confirmation prompt instead of silently changing outputWorkspaceId.
  state = projectLocationReducer(state, {
    type: 'INCOMPATIBLE_OUTPUT_METHOD',
    requestedMethod: 'Comic Balloon Correction',
    requiredMedium: 'comic',
    candidateOutputs: [{ id: 'ws_comic_1', name: 'Issue 1', output: 'comic' }],
  });
  assert.equal(state.location.outputWorkspaceId, 'ws_trailer_1');
  assert.equal(state.pendingSwitchPrompt?.candidateOutputs[0]?.id, 'ws_comic_1');
  state = projectLocationReducer(state, { type: 'DISMISS_SWITCH_PROMPT' });
  assert.equal(state.pendingSwitchPrompt, null);
});

test('createLocationRequestGuard aborts and invalidates stale async responses across switches', () => {
  const guard = createLocationRequestGuard();
  guard.syncLocation({ projectId: 'project_a', outputWorkspaceId: 'ws_1', conversationId: 'conv_1' });

  const t1 = guard.begin('output:pages', { projectId: 'project_a', outputWorkspaceId: 'ws_1', conversationId: 'conv_1' });
  assert.equal(t1.isCurrent(), true);
  assert.equal(t1.signal.aborted, false);

  // User switches output workspace while t1 is in flight.
  guard.syncLocation({ projectId: 'project_a', outputWorkspaceId: 'ws_2', conversationId: 'conv_1' });
  assert.equal(t1.isCurrent(), false);

  const t2 = guard.begin('output:pages', { projectId: 'project_a', outputWorkspaceId: 'ws_2', conversationId: 'conv_1' });
  assert.equal(t1.signal.aborted, true);
  assert.equal(t1.isCurrent(), false);
  assert.equal(t2.isCurrent(), true);
});

test('BYO vault helpers enforce write-only input, masked DTO readback, and zero wallet/secret exposure', () => {
  assert.deepEqual(BYO_PROVIDERS, [
    'higgsfield_api_key',
    'higgsfield_connector',
    'anthropic_api_key',
    'openai_api_key',
    'cli_subscription',
  ]);

  const hfWrite = buildVaultWritePayload({
    provider: 'higgsfield_api_key',
    plaintextSecret: 'hf_live_secret_token_9876',
    label: 'Studio Higgsfield',
  });
  assert.equal(hfWrite.provider, 'higgsfield_api_key');
  assert.equal(hfWrite.auth_mode, 'api_key');

  const cliWrite = buildVaultWritePayload({
    provider: 'cli_subscription',
    cliCommandRef: 'claude --profile studio',
  });
  assert.equal(cliWrite.auth_mode, 'cli_subscription');
  assert.equal(cliWrite.cli_command_ref, 'claude --profile studio');

  // Masked readback strips any accidental secret/wallet fields.
  const masked = sanitizeMaskedConnection({
    connection_id: 'conn_1',
    owner_auth_id: '00000000-0000-4000-8000-000000000001',
    provider: 'anthropic_api_key',
    connected: true,
    key_hint_last4: '9876',
    status: 'connected',
    api_key: 'sk-ant-should-be-stripped',
    wallet_balance: 999,
  });
  assert.equal(masked.key_hint_last4, '9876');
  assert.equal(formatMaskedHint(masked), '••••9876');
  assert.equal('api_key' in masked, false);
  assert.equal('wallet_balance' in masked, false);
  assert.equal(scanForForbiddenVaultOrWalletData(masked).valid, true);

  // Redaction scanner catches plaintext API keys and wallet/ledger fields.
  const leaked = scanForForbiddenVaultOrWalletData({
    secret: 'sk-ant-abc123456789',
    credit_ledger: [],
  });
  assert.equal(leaked.valid, false);
  assert.ok(leaked.violations.some((v) => v.code === 'plaintext_secret_leak'));
  assert.ok(leaked.violations.some((v) => v.code === 'forbidden_wallet_or_ledger_field'));
});

test('story-atom narrative-lens.ts provides pure non-mutating Narrative projection and tp.duration_seconds binder', async () => {
  assert.equal(fs.existsSync(STORY_ATOM_NARRATIVE_LENS), true);
  const mod = await import(pathToFileURL(STORY_ATOM_NARRATIVE_LENS).href);

  const inputGraph = {
    project: { id: 'project_alpha', name: 'Lantern' },
    timepoints: [
      {
        id: 'tp_0001',
        index: 0,
        label: 'Harbor Arrival',
        start: 0,
        end: 5,
        props: {
          duration_seconds: 5,
          duration_source: 'model_estimate',
          timeAnchorMode: 'opus_context',
          sequence_ref: 'seq_1',
          sequence_boundary: 'starts',
          action_summary: 'Mara steps onto the wet pier.',
          dialogue: [{ utterance_ref: 'u_1', speaker_entity_id: 'ent_mara', delivery_mode: 'physically_spoken', text: 'The boat is late.' }],
        },
      },
      {
        id: 'tp_0002',
        index: 1,
        label: 'Lighthouse Door',
        start: 5,
        end: 11,
        props: {
          duration_seconds: 6,
          duration_source: 'measured_audio',
          timeAnchorMode: 'audio_first_tts',
          audio_anchor_asset_id: 'ast_tts_02',
          sequence_ref: 'seq_1',
          sequence_boundary: 'ends',
        },
      },
    ],
    nodes: [
      { id: 'ent_mara', type: 'L4.CAST', label: 'Mara' },
      { id: 'ent_pier', type: 'L3.LOCATION', label: 'North Pier' },
    ],
    edges: [
      { source: 'ent_mara', target: 'tp_0001', kind: 'time_point' },
      { source: 'ent_pier', target: 'tp_0001', kind: 'time_point' },
    ],
  };

  const snapshotBefore = JSON.stringify(inputGraph);
  const projection = mod.toNarrativeLensProjection(inputGraph, {
    order: 'presentation',
    presentationOrderTpIds: ['tp_0002', 'tp_0001'],
    range: [0, 0],
    selectedId: 'tp_0002',
  });

  // Pure non-mutating check:
  assert.equal(JSON.stringify(inputGraph), snapshotBefore);
  assert.equal(projection.lens, 'narrative');
  assert.equal(projection.order, 'presentation');
  assert.equal(projection.entries[0].tpId, 'tp_0002');
  assert.equal(projection.entries[1].tpId, 'tp_0001');
  assert.equal(projection.entries[1].cast[0].label, 'Mara');
  assert.equal(projection.entries[1].dialogue[0].text, 'The boat is late.');
  assert.equal(projection.totalDurationSeconds, 11);
  // Selected tp_0002 was outside range [0,0], so selection is preserved with recovery path!
  assert.equal(projection.selectedVisible, false);
  assert.deepEqual(projection.filterRecoveryPath, { action: 'clear_range', targetId: 'tp_0002' });

  // Duration mutability binder emits story.patchTimePoint without mutating source TimePoint.
  const bound = mod.bindTimePointDurationPatch(inputGraph.timepoints[0], 7.25, {
    expectedRevision: 4,
    timeAnchorMode: 'supplied_audio',
    audioAnchorAssetId: 'ast_wav_9',
  });
  assert.equal(inputGraph.timepoints[0].props.duration_seconds, 5);
  assert.equal(bound.command.operation, 'story.patchTimePoint');
  assert.equal(bound.command.expectedRevision, 4);
  assert.equal(bound.command.patch.duration_seconds, 7.25);
  assert.equal(bound.command.patch.duration_source, 'user_edit');
  assert.equal(bound.command.patch.timeAnchorMode, 'supplied_audio');
  assert.equal(bound.previewTimePoint.end, 7.25);
});

test('v2 UI files exist, preserve zero credit/wallet chrome, and contain no localStorage secret storage', () => {
  const v2Files = [
    'src/studio/v2/resolveProjectLocation.mjs',
    'src/studio/v2/projectLocationState.mjs',
    'src/studio/v2/vaultHelpers.mjs',
    'src/studio/v2/ConnectionsVaultPanel.tsx',
    'src/studio/v2/TimeAnchorControls.tsx',
    'src/studio/v2/ComicFlipbookPlayer.tsx',
    'src/studio/v2/ConflictAlertCard.tsx',
    'src/studio/v2/WorkspaceOverview.tsx',
  ];

  for (const rel of v2Files) {
    const abs = path.join(STUDIO_ROOT, rel);
    assert.equal(fs.existsSync(abs), true, `Missing owned file ${rel}`);
    const content = fs.readFileSync(abs, 'utf8');
    assert.equal(/localStorage|sessionStorage/.test(content), false, `${rel} must not use browser storage for secrets/state`);
  }

  // ConnectionsVaultPanel & WorkspaceOverview must not introduce wallet/credit-ledger/top-up UI.
  const vaultSource = fs.readFileSync(path.join(STUDIO_ROOT, 'src/studio/v2/ConnectionsVaultPanel.tsx'), 'utf8');
  assert.equal(/Add credits|Morpheus Wallet|wallet-panel|credit_balance/i.test(vaultSource), false);

  // App.tsx no longer imports legacy pickProject/landingHash shelf redirect.
  const appSource = fs.readFileSync(path.join(STUDIO_ROOT, 'src/App.tsx'), 'utf8');
  assert.equal(appSource.includes('landingHash'), false);
  assert.equal(appSource.includes('resolveProjectLocation'), true);
  assert.equal(appSource.includes('ConnectionsVaultPanel'), true);

  // StudioRoom.tsx wires unified ProjectLocation reducer decoupling conversationId from outputWorkspaceId.
  const roomSource = fs.readFileSync(path.join(STUDIO_ROOT, 'src/studio/StudioRoom.tsx'), 'utf8');
  assert.equal(roomSource.includes('projectLocationReducer'), true);
  assert.equal(roomSource.includes('WorkspaceOverview'), true);
});
