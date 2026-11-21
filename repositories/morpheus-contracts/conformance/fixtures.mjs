/**
 * Golden conformance fixtures for `@morpheus/contracts` v1.0.0 (Goal 9).
 */

export const SHA256_A = 'a'.repeat(64);
export const SHA256_B = 'b'.repeat(64);
export const SHA256_C = 'c'.repeat(64);
export const VALID_ENTITY_ULID = 'ent_01JH8Z9X2M4K6P7Q8R9S0T1V2W';
export const VALID_LOCATION_ULID = 'ent_01JH8Z9X2M4K6P7Q8R9S0T1V2X';
export const VALID_PROP_ULID = 'ent_01JH8Z9X2M4K6P7Q8R9S0T1V2Y';
export const VALID_OWNER_UUID = '11111111-2222-4333-8444-555555555555';

export const FIXTURE_COMMAND_A = {
  contract: 'runtime.command/1',
  projectId: 'proj-alpha',
  requestId: 'req-001',
  operation: 'media.prepareShot',
  contractVersion: '1.0.0',
  expectedRevision: 7,
  readSet: [{ id: 'scn_01JH', facet: 'dialogue', revision: 3 }],
  limits: { maxAttempts: 3, deadlineMs: 5000 },
  payload: { shotId: 'shot_01JH', method: 'previs_video_guided', extra: { b: 2, a: 1 } },
};

export const FIXTURE_COMMAND_A_REORDERED_WITH_TRANSPORT = {
  payload: { extra: { a: 1, b: 2 }, method: 'previs_video_guided', shotId: 'shot_01JH' },
  limits: { deadlineMs: 5000, maxAttempts: 3 },
  readSet: [{ revision: 3, facet: 'dialogue', id: 'scn_01JH' }],
  expectedRevision: 7,
  contractVersion: '1.0.0',
  operation: 'media.prepareShot',
  requestId: 'req-001',
  projectId: 'proj-alpha',
  contract: 'runtime.command/1',
  traceId: 'trace-xyz-999',
  spanId: 'span-111',
  transport: 'http',
  observedRouteEpoch: 42,
  retryTimestamp: '2026-11-17T12:00:00Z',
};

export const FIXTURE_TIMEPOINT_OPUS = {
  contract: 'story.time_point/1',
  tp_id: 'tp_0001',
  ordinal: 1,
  token_count: 25,
  source_text: 'Elena steps onto the rain-slicked pier and lowers her lantern.',
  duration_seconds: 3.75,
  duration_source: 'model_estimate',
  timeAnchorMode: 'opus_context',
  audio_anchor_asset_id: null,
  timing_group_ref: 'tg_pier_01',
  sequence_ref: 'seq_01',
  sequence_boundary: 'starts',
  location_entity_id: VALID_LOCATION_ULID,
  present_entity_ids: [VALID_ENTITY_ULID],
  mentioned_entity_ids: [VALID_PROP_ULID],
  action_summary: 'Elena steps onto the pier and lowers the lantern.',
  dialogue: [],
};

export const FIXTURE_TIMEPOINT_AUDIO_FIRST = {
  contract: 'story.time_point/1',
  tp_id: 'tp_0002',
  ordinal: 2,
  token_count: 24,
  source_text: '"Do not leave before the tide turns," Elena warns quietly.',
  duration_seconds: 4.4,
  duration_source: 'measured_audio',
  timeAnchorMode: 'audio_first_tts',
  audio_anchor_asset_id: 'asset_tts_0002',
  timing_group_ref: 'tg_pier_01',
  sequence_ref: 'seq_01',
  sequence_boundary: 'continues',
  location_entity_id: VALID_LOCATION_ULID,
  present_entity_ids: [VALID_ENTITY_ULID],
  mentioned_entity_ids: [],
  action_summary: 'Elena delivers a quiet warning.',
  dialogue: [
    {
      utterance_ref: 'utt_01',
      utterance_boundary: 'complete',
      speaker_turn_ref: 'turn_01',
      speaker_turn_boundary: 'complete',
      speaker_entity_id: VALID_ENTITY_ULID,
      delivery_mode: 'physically_spoken',
      text: 'Do not leave before the tide turns',
      tp_spans: ['tp_0002'],
    },
  ],
};

export const FIXTURE_SHOT_PACKET_VALID = {
  contract: 'media.shot_packet/1',
  projectId: 'proj-alpha',
  outputWorkspaceId: 'ws-film-01',
  shotId: 'shot-001',
  medium: 'film_cut',
  presentationPlanRevision: 2,
  method: 'previs_video_guided',
  tpSpan: ['tp_0001', 'tp_0002'],
  duration_seconds: 8.15,
  timeAnchorMode: 'audio_first_tts',
  audio_anchor_asset_id: 'asset_tts_0002',
  orderedSlots: [
    {
      slotOrdinal: 'Image1',
      groupOrder: 1,
      role: 'location_reference',
      assetId: 'asset-loc-01',
      cleanOriginalSha256: SHA256_A,
      derivativeSha256: SHA256_B,
      staplingPolicy: 'top_right_label',
    },
    {
      slotOrdinal: 'Image2',
      groupOrder: 2,
      role: 'state_reference',
      assetId: 'asset-state-01',
      cleanOriginalSha256: SHA256_A,
      derivativeSha256: SHA256_B,
      staplingPolicy: 'top_right_label',
    },
    {
      slotOrdinal: 'Image3',
      groupOrder: 3,
      role: 'previous_output',
      assetId: 'asset-prev-01',
      cleanOriginalSha256: SHA256_A,
      derivativeSha256: SHA256_B,
      staplingPolicy: 'continuity_banner',
    },
    {
      slotOrdinal: 'Image4',
      groupOrder: 4,
      role: 'previs_video',
      assetId: 'asset-previs-01',
      cleanOriginalSha256: SHA256_A,
      derivativeSha256: SHA256_B,
      staplingPolicy: 'previs_banner',
    },
    {
      slotOrdinal: 'Image5',
      groupOrder: 5,
      role: 'style_sheet',
      assetId: 'asset-style-01',
      cleanOriginalSha256: SHA256_A,
      derivativeSha256: SHA256_C,
      staplingPolicy: 'center_yellow_style_exclusion',
    },
  ],
  compiledPromptText: 'Camera tracks slowly along the wooden pier as Elena lowers her lantern and speaks calmly.',
  exclusions: ['no floating embers'],
  inclusions: ['wet wood reflections'],
  dependencyDigest: SHA256_C,
};

export const FIXTURE_COMIC_BALLOON_PATCH = {
  contract: 'media.comic_balloon_patch/1',
  patch_id: 'patch-001',
  projectId: 'proj-alpha',
  outputWorkspaceId: 'ws-comic-01',
  page_shot_id: 'page-001',
  patch_mode: 'graphical_override',
  balloon_bbox: { x: 120, y: 84, width: 320, height: 110, unit: 'px' },
  infill_mode: 'clean_infill',
  normalized_text: 'DO NOT LEAVE BEFORE THE TIDE TURNS.',
  font_spec: {
    family: 'Manrope',
    size_px: 18,
    weight: 'bold',
    style: 'normal',
    align: 'center',
    color: '#111111',
    line_height: 1.25,
  },
  contrast_ok: true,
  balloon_type: 'speech',
  reading_order: 1,
  speaker_entity_id: VALID_ENTITY_ULID,
};

export const FIXTURE_COMIC_FLIPBOOK = {
  contract: 'media.comic_flipbook/1',
  flipbook_id: 'flip-001',
  projectId: 'proj-alpha',
  outputWorkspaceId: 'ws-comic-01',
  presentation_plan_revision: 3,
  timeAnchorMode: 'audio_first_tts',
  aspect_ratio: '2:3',
  total_duration_seconds: 8.15,
  pages: [
    {
      page_shot_id: 'page-001',
      page_number: 1,
      tp_span: ['tp_0001', 'tp_0002'],
      duration_seconds: 8.15,
      clean_art_asset_id: 'asset-page-001-native',
      composited_asset_id: 'asset-page-001-patched',
      balloon_patch_ids: ['patch-001'],
      audio_anchor_asset_id: 'asset_tts_0002',
      audio_segments: [
        {
          segment_id: 'seg-01',
          start_seconds: 3.75,
          end_seconds: 8.15,
          speaker_entity_id: VALID_ENTITY_ULID,
          audio_asset_id: 'asset_tts_0002',
          text: 'Do not leave before the tide turns.',
        },
      ],
    },
  ],
  export_formats: ['mp4', 'interactive_flipbook'],
  output_asset_id: 'asset-flipbook-mp4-01',
};

export const FIXTURE_BYO_CONNECTION_RAW = {
  connection_id: 'conn-hf-01',
  owner_auth_id: VALID_OWNER_UUID,
  provider: 'higgsfield_api_key',
  auth_mode: 'api_key',
  connected: true,
  key_hint_last4: '9F2A',
  cli_command_ref: null,
  status: 'connected',
  last_verified_at: '2026-11-17T11:30:00Z',
  ciphertext_b64: 'c2VjcmV0',
  iv_b64: 'aXY=',
  auth_tag_b64: 'dGFn',
};
