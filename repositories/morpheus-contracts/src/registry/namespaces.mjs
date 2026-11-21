/**
 * Single source of truth for Morpheus Wire v2 versioned contract namespaces.
 * Every schema uses JSON Schema 2020-12 with `additionalProperties: false` (closed schemas).
 */

const JSON_SCHEMA_2020 = 'https://json-schema.org/draft/2020-12/schema';

const BOUNDARY_STATE_ENUM = ['starts', 'continues', 'ends', 'complete', 'unknown'];
const ENTITY_CLASS_ENUM = ['character', 'location', 'prop', 'creature', 'faction_cohort', 'other'];
const DELIVERY_MODE_ENUM = ['narration', 'voiceover', 'thought', 'quoted_speech', 'physically_spoken'];
const TIME_ANCHOR_MODE_ENUM = ['opus_context', 'audio_first_tts', 'supplied_audio'];
const DURATION_SOURCE_ENUM = ['model_estimate', 'user_edit', 'workspace_override', 'measured_audio', 'media_observed'];
const MEDIUM_ENUM = ['film_cut', 'trailer', 'comic_book', 'storyboard', 'music_video'];
const SHOT_METHOD_ENUM = ['storyboard_guided', 'previs_video_guided', 'reference_guided'];
const BYO_PROVIDER_ENUM = ['higgsfield_api_key', 'higgsfield_connector', 'anthropic_api_key', 'openai_api_key', 'cli_subscription'];
const HIGGSFIELD_MODEL_ENUM = ['nano_banana_2_1', 'seedance_2_5', 'text2speech_v2'];

const SHA256_TYPE = { type: 'string', pattern: '^[a-f0-9]{64}$' };
const ENTITY_ULID_TYPE = { type: 'string', pattern: '^ent_[0-9A-HJKMNP-TV-Z]{26}$' };
const TP_ID_TYPE = { type: 'string', pattern: '^tp_[0-9]{4,}$' };
const NON_EMPTY_STRING = { type: 'string', minLength: 1 };
const POSITIVE_FLOAT = { type: 'number', exclusiveMinimum: 0 };

const WHERE_TO_FIX_SCHEMA = {
  type: 'object',
  additionalProperties: false,
  properties: {
    primaryCardId: NON_EMPTY_STRING,
    primaryCardType: NON_EMPTY_STRING,
    primaryFacet: NON_EMPTY_STRING,
    conflictingCardId: NON_EMPTY_STRING,
    conflictingCardType: NON_EMPTY_STRING,
    conflictingFacet: NON_EMPTY_STRING,
  },
  required: ['primaryCardId', 'primaryCardType', 'primaryFacet'],
};

const SUGGESTED_PATCHES_SCHEMA = {
  type: 'array',
  minItems: 1,
  items: {
    type: 'object',
    additionalProperties: false,
    properties: {
      operation: { type: 'string', enum: ['patch', 'replace', 'remove', 'add'] },
      cardId: NON_EMPTY_STRING,
      facet: NON_EMPTY_STRING,
      suggestedValueHint: { type: ['string', 'number', 'boolean', 'array', 'object', 'null'] },
    },
    required: ['operation', 'cardId', 'facet'],
  },
};

function contractSlug(contractId) {
  const [name, ver] = contractId.split('/');
  return `${name.replace(/\./g, '-')}.v${ver}`;
}

function makeContract(contractId, owner, mutability, schemaBody, options = {}) {
  const slug = contractSlug(contractId);
  const properties = {
    contract: { type: 'string', const: contractId },
    ...(schemaBody.properties || {}),
  };
  const required = Array.from(new Set(['contract', ...(schemaBody.required || [])]));

  return {
    contractId,
    slug,
    owner,
    mutability,
    supportsDualSchema: Boolean(options.supportsDualSchema),
    schema: {
      $schema: JSON_SCHEMA_2020,
      $id: `https://morpheus.local/schemas/${slug}.schema.json`,
      title: options.title || contractId,
      type: 'object',
      additionalProperties: false,
      properties,
      required,
      ...(schemaBody.$defs ? { $defs: schemaBody.$defs } : {}),
      ...(schemaBody.if ? { if: schemaBody.if, then: schemaBody.then, else: schemaBody.else } : {}),
    },
  };
}

const TIME_POINT_SCHEMA_BODY = {
  properties: {
    tp_id: TP_ID_TYPE,
    ordinal: { type: 'integer', minimum: 1 },
    token_count: { type: 'integer', minimum: 1 },
    source_text: { type: 'string' },
    duration_seconds: POSITIVE_FLOAT,
    duration_source: { type: 'string', enum: DURATION_SOURCE_ENUM },
    timeAnchorMode: { type: 'string', enum: TIME_ANCHOR_MODE_ENUM },
    audio_anchor_asset_id: { type: ['string', 'null'], minLength: 1 },
    duration_range: {
      type: 'array',
      minItems: 2,
      prefixItems: [POSITIVE_FLOAT, POSITIVE_FLOAT],
      items: false,
    },
    duration_assumptions: { type: 'array', items: { type: 'string' } },
    timing_group_ref: { type: ['string', 'null'] },
    sequence_ref: NON_EMPTY_STRING,
    sequence_boundary: { type: 'string', enum: BOUNDARY_STATE_ENUM },
    location_entity_id: { type: ['string', 'null'], pattern: '^ent_[0-9A-HJKMNP-TV-Z]{26}$' },
    present_entity_ids: { type: 'array', items: ENTITY_ULID_TYPE },
    mentioned_entity_ids: { type: 'array', items: ENTITY_ULID_TYPE },
    action_summary: { type: 'string' },
    relationships: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        properties: {
          subject_entity_id: { type: ['string', 'null'], pattern: ENTITY_ULID_TYPE.pattern },
          predicate: NON_EMPTY_STRING,
          object_entity_id: { type: ['string', 'null'], pattern: ENTITY_ULID_TYPE.pattern },
          temporal_scope: NON_EMPTY_STRING,
          uncertainty: { type: ['string', 'null'] },
          evidence_tps: { type: 'array', minItems: 1, items: TP_ID_TYPE },
        },
        required: ['subject_entity_id', 'predicate', 'object_entity_id', 'temporal_scope', 'uncertainty', 'evidence_tps'],
      },
    },
    dialogue: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        properties: {
          utterance_ref: NON_EMPTY_STRING,
          utterance_boundary: { type: 'string', enum: BOUNDARY_STATE_ENUM },
          speaker_turn_ref: NON_EMPTY_STRING,
          speaker_turn_boundary: { type: 'string', enum: BOUNDARY_STATE_ENUM },
          speaker_entity_id: { type: ['string', 'null'], pattern: '^ent_[0-9A-HJKMNP-TV-Z]{26}$' },
          delivery_mode: { type: 'string', enum: DELIVERY_MODE_ENUM },
          text: { type: 'string' },
          tp_spans: { type: 'array', items: TP_ID_TYPE },
        },
        required: [
          'utterance_ref',
          'utterance_boundary',
          'speaker_turn_ref',
          'speaker_turn_boundary',
          'speaker_entity_id',
          'delivery_mode',
          'text',
        ],
      },
    },
  },
  required: [
    'tp_id',
    'ordinal',
    'duration_seconds',
    'duration_source',
    'timeAnchorMode',
    'sequence_ref',
    'sequence_boundary',
    'present_entity_ids',
    'mentioned_entity_ids',
    'action_summary',
    'dialogue',
  ],
  if: {
    properties: {
      timeAnchorMode: { enum: ['audio_first_tts', 'supplied_audio'] },
    },
  },
  then: {
    required: ['audio_anchor_asset_id'],
    properties: {
      audio_anchor_asset_id: NON_EMPTY_STRING,
    },
  },
};

export const CONTRACT_DEFINITIONS = [
  // =========================================================================
  // 1. RUNTIME & VALIDATION (29)
  // =========================================================================
  makeContract('runtime.command/1', 'morpheus-runtime', 'operational', {
    properties: {
      projectId: NON_EMPTY_STRING,
      requestId: NON_EMPTY_STRING,
      operation: NON_EMPTY_STRING,
      contractVersion: NON_EMPTY_STRING,
      expectedRevision: { type: 'integer', minimum: 0 },
      readSet: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            id: NON_EMPTY_STRING,
            facet: NON_EMPTY_STRING,
            revision: { type: 'integer', minimum: 0 },
          },
          required: ['id', 'facet', 'revision'],
        },
      },
      limits: {
        type: 'object',
        additionalProperties: false,
        properties: {
          maxTokens: { type: 'integer', minimum: 1 },
          maxAttempts: { type: 'integer', minimum: 1, maximum: 3 },
          deadlineMs: { type: 'integer', minimum: 1 },
        },
      },
      payload: { type: 'object' },
    },
    required: ['projectId', 'requestId', 'operation', 'contractVersion', 'payload'],
  }),

  makeContract('runtime.result/1', 'morpheus-runtime', 'operational', {
    properties: {
      requestId: NON_EMPTY_STRING,
      outcome: {
        type: 'string',
        enum: ['applied', 'prepared', 'unchanged', 'blocked', 'conflict', 'failed', 'uncertain'],
      },
      requestDigestSha256: SHA256_TYPE,
      revision: { type: 'integer', minimum: 0 },
      data: { type: ['object', 'array', 'null'] },
      error: {
        type: ['object', 'null'],
        additionalProperties: false,
        properties: {
          code: NON_EMPTY_STRING,
          jsonPath: { type: 'string' },
          message: NON_EMPTY_STRING,
          retryable: { type: 'boolean' },
        },
        required: ['code', 'message'],
      },
    },
    required: ['requestId', 'outcome'],
  }),

  makeContract('runtime.run/1', 'morpheus-runtime', 'operational', {
    properties: {
      runId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      objective: NON_EMPTY_STRING,
      status: { type: 'string', enum: ['queued', 'running', 'paused', 'completed', 'cancelled', 'failed', 'incomplete'] },
      stepIds: { type: 'array', items: NON_EMPTY_STRING },
      createdAt: { type: 'string', format: 'date-time' },
    },
    required: ['runId', 'projectId', 'objective', 'status'],
  }),

  makeContract('runtime.step/1', 'morpheus-runtime', 'operational', {
    properties: {
      stepId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      operation: NON_EMPTY_STRING,
      status: { type: 'string', enum: ['pending', 'ready', 'claimed', 'succeeded', 'failed', 'blocked'] },
      attemptIds: { type: 'array', items: NON_EMPTY_STRING },
    },
    required: ['stepId', 'runId', 'operation', 'status'],
  }),

  makeContract('runtime.attempt/1', 'morpheus-runtime', 'operational', {
    properties: {
      attemptId: NON_EMPTY_STRING,
      stepId: NON_EMPTY_STRING,
      leaseToken: NON_EMPTY_STRING,
      leaseExpiresAt: { type: 'string', format: 'date-time' },
      status: { type: 'string', enum: ['leased', 'running', 'succeeded', 'failed', 'uncertain', 'expired'] },
    },
    required: ['attemptId', 'stepId', 'status'],
  }),

  makeContract('runtime.effect_decision/1', 'morpheus-runtime', 'operational', {
    properties: {
      decisionId: NON_EMPTY_STRING,
      allowed: { type: 'boolean' },
      denialCode: { type: ['string', 'null'] },
      policySnapshot: {
        type: 'object',
        additionalProperties: false,
        properties: {
          DARK_LAUNCH: { type: 'boolean' },
          CANARY_ENABLED: { type: 'boolean' },
          STORY_ATOM_TWO_STEP_ENABLED: { type: 'boolean' },
          MEDIA_HIGGSFIELD_ENABLED: { type: 'boolean' },
          COMIC_CORRECTION_LAYER_ENABLED: { type: 'boolean' },
          AUDIO_ANCHOR_FIRST_ENABLED: { type: 'boolean' },
          SPATIAL_ENGINE_V2_ENABLED: { type: 'boolean' },
          QUALIFICATION_CREDIT_CAP_ENABLED: { type: 'boolean' },
        },
        required: ['DARK_LAUNCH', 'CANARY_ENABLED'],
      },
    },
    required: ['decisionId', 'allowed', 'policySnapshot'],
  }),

  makeContract('runtime.route/1', 'morpheus-runtime', 'operational', {
    properties: {
      projectId: NON_EMPTY_STRING,
      boundaryId: NON_EMPTY_STRING,
      targetImplementation: { type: 'string', enum: ['v2_primary', 'candidate'] },
      epoch: { type: 'integer', minimum: 1 },
    },
    required: ['projectId', 'boundaryId', 'targetImplementation', 'epoch'],
  }),

  makeContract('runtime.cutover/1', 'morpheus-runtime', 'operational', {
    properties: {
      cutoverId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      fromEpoch: { type: 'integer', minimum: 1 },
      toEpoch: { type: 'integer', minimum: 2 },
      phase: { type: 'string', enum: ['quiescing', 'fenced', 'switched', 'rolled_back'] },
    },
    required: ['cutoverId', 'projectId', 'fromEpoch', 'toEpoch', 'phase'],
  }),

  makeContract('runtime.project_deletion/1', 'morpheus-runtime', 'operational', {
    properties: {
      deletionId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      schemasCleared: {
        type: 'array',
        items: { type: 'string', enum: ['story_private', 'spatial_private', 'media_private', 'runtime_private', 'studio_private'] },
      },
      lifecycleState: { type: 'string', enum: ['quiescing', 'deleting', 'deleted'] },
    },
    required: ['deletionId', 'projectId', 'schemasCleared', 'lifecycleState'],
  }),

  makeContract('domain.write_fence_receipt/1', 'domain-owner', 'operational', {
    properties: {
      projectId: NON_EMPTY_STRING,
      boundaryId: NON_EMPTY_STRING,
      active_implementation: { type: 'string', enum: ['v2_primary', 'candidate'] },
      store_generation: { type: 'integer', minimum: 1 },
      epoch: { type: 'integer', minimum: 1 },
      lifecycle_state: { type: 'string', enum: ['active', 'quiescing', 'deleting', 'deleted'] },
    },
    required: ['projectId', 'boundaryId', 'active_implementation', 'store_generation', 'epoch', 'lifecycle_state'],
  }),

  makeContract('runtime.handoff_event/1', 'morpheus-runtime', 'operational', {
    properties: {
      eventId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      traceId: NON_EMPTY_STRING,
      eventType: NON_EMPTY_STRING,
      payload: { type: 'object' },
      occurredAt: { type: 'string', format: 'date-time' },
    },
    required: ['eventId', 'projectId', 'runId', 'eventType', 'payload'],
  }),

  makeContract('runtime.failure_report/1', 'morpheus-runtime', 'operational', {
    properties: {
      reportId: NON_EMPTY_STRING,
      stage: NON_EMPTY_STRING,
      code: NON_EMPTY_STRING,
      observedFacts: { type: 'array', items: { type: 'string' } },
      hypotheses: { type: 'array', items: { type: 'string' } },
    },
    required: ['reportId', 'stage', 'code', 'observedFacts'],
  }),

  makeContract('runtime.tool_descriptor/1', 'morpheus-runtime', 'static', {
    properties: {
      toolName: NON_EMPTY_STRING,
      description: NON_EMPTY_STRING,
      aliasOf: NON_EMPTY_STRING,
      deprecated: { type: 'boolean' },
      version: NON_EMPTY_STRING,
      effectClass: { type: 'string', enum: ['read', 'write_domain', 'external_effect'] },
      inputSchemaRef: NON_EMPTY_STRING,
      outputSchemaRef: NON_EMPTY_STRING,
      jobScopedOnly: { type: 'boolean' },
    },
    required: ['toolName', 'version', 'effectClass', 'inputSchemaRef', 'outputSchemaRef'],
  }),

  makeContract('runtime.workflow_definition/1', 'morpheus-runtime', 'static', {
    properties: {
      workflowId: NON_EMPTY_STRING,
      version: NON_EMPTY_STRING,
      nodes: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            nodeId: NON_EMPTY_STRING,
            operation: NON_EMPTY_STRING,
            dependsOn: { type: 'array', items: NON_EMPTY_STRING },
          },
          required: ['nodeId', 'operation', 'dependsOn'],
        },
      },
    },
    required: ['workflowId', 'version', 'nodes'],
  }),

  makeContract('runtime.participation/1', 'morpheus-runtime', 'operational', {
    properties: {
      projectId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      mode: { type: 'string', enum: ['hands_on', 'collaborate', 'delegate'] },
    },
    required: ['projectId', 'runId', 'mode'],
  }),

  makeContract('runtime.room_work_packet/1', 'morpheus-runtime', 'operational', {
    properties: {
      packetId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      roomId: NON_EMPTY_STRING,
      role: { type: 'string', enum: ['concierge', 'orchestrator', 'worker', 'engine'] },
      allowedOperations: { type: 'array', items: NON_EMPTY_STRING },
      secretFree: { type: 'boolean', const: true },
    },
    required: ['packetId', 'projectId', 'roomId', 'role', 'allowedOperations', 'secretFree'],
  }),

  makeContract('runtime.hook_definition/1', 'morpheus-runtime', 'operational', {
    properties: {
      hookId: NON_EMPTY_STRING,
      release: NON_EMPTY_STRING,
      definitionDigest: SHA256_TYPE,
      handlerId: NON_EMPTY_STRING,
      eventType: NON_EMPTY_STRING,
      phase: { type: 'string', enum: ['pre', 'post', 'on_error'] },
      requirement: { type: 'string', enum: ['required_guard', 'required_prepare', 'required_record', 'required_delivery', 'advisory'] },
      deadlineMs: { type: 'integer', minimum: 1 },
      maxAttempts: { type: 'integer', minimum: 1 },
    },
    required: ['hookId', 'release', 'definitionDigest', 'handlerId', 'eventType', 'phase', 'requirement'],
  }),

  makeContract('runtime.hook_invocation/1', 'morpheus-runtime', 'operational', {
    properties: {
      invocationId: NON_EMPTY_STRING,
      eventId: NON_EMPTY_STRING,
      definitionRef: NON_EMPTY_STRING,
      phase: { type: 'string', enum: ['pre', 'post', 'on_error'] },
      projectId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      deliveryAttempt: { type: 'integer', minimum: 1 },
      inputDigest: SHA256_TYPE,
    },
    required: ['invocationId', 'eventId', 'definitionRef', 'phase', 'projectId', 'runId', 'deliveryAttempt'],
  }),

  makeContract('runtime.hook_result/1', 'morpheus-runtime', 'operational', {
    properties: {
      invocationId: NON_EMPTY_STRING,
      handlerRelease: NON_EMPTY_STRING,
      outcome: { type: 'string', enum: ['continue', 'block', 'defer', 'observed', 'unsupported', 'failed', 'timed_out'] },
      diagnosticCodes: { type: 'array', items: { type: 'string' } },
      receiptRef: { type: ['string', 'null'] },
    },
    required: ['invocationId', 'handlerRelease', 'outcome'],
  }),

  makeContract('runtime.agent_session/1', 'morpheus-runtime', 'operational', {
    properties: {
      sessionId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      generation: { type: 'integer', minimum: 1 },
      state: { type: 'string', enum: ['attaching', 'attached', 'active', 'detaching', 'ended', 'lost', 'replaced'] },
    },
    required: ['sessionId', 'projectId', 'runId', 'generation', 'state'],
  }),

  makeContract('runtime.agent_event/1', 'morpheus-runtime', 'operational', {
    properties: {
      eventId: NON_EMPTY_STRING,
      sessionId: NON_EMPTY_STRING,
      kind: NON_EMPTY_STRING,
      observedAt: { type: 'string', format: 'date-time' },
      detail: { type: 'object' },
    },
    required: ['eventId', 'sessionId', 'kind'],
  }),

  makeContract('runtime.agent_host_capabilities/1', 'morpheus-runtime', 'operational', {
    properties: {
      hostId: NON_EMPTY_STRING,
      adapterVersion: NON_EMPTY_STRING,
      supportsNativeHooks: { type: 'boolean' },
      supportsResume: { type: 'boolean' },
      supportsSteer: { type: 'boolean' },
      maxContextTokens: { type: 'integer', minimum: 1 },
    },
    required: ['hostId', 'adapterVersion', 'supportsNativeHooks', 'supportsResume', 'supportsSteer'],
  }),

  makeContract('runtime.agent_work_packet/1', 'morpheus-runtime', 'operational', {
    properties: {
      packetId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      role: { type: 'string', enum: ['concierge', 'orchestrator', 'worker', 'engine'] },
      objective: NON_EMPTY_STRING,
      jobScopedTools: { type: 'array', items: NON_EMPTY_STRING },
      allowedWriteFacets: { type: 'array', items: { type: 'string' } },
      skillBindingRefs: { type: 'array', items: NON_EMPTY_STRING },
    },
    required: ['packetId', 'projectId', 'runId', 'role', 'objective', 'jobScopedTools'],
  }),

  makeContract('runtime.agent_checkpoint/1', 'morpheus-runtime', 'operational', {
    properties: {
      checkpointId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      stepId: NON_EMPTY_STRING,
      attachmentGeneration: { type: 'integer', minimum: 1 },
      acceptedReceiptRefs: { type: 'array', items: NON_EMPTY_STRING },
      remainingAttempts: { type: 'integer', minimum: 0, maximum: 3 },
      nextActionCandidates: { type: 'array', items: { type: 'string' } },
    },
    required: ['checkpointId', 'runId', 'stepId', 'attachmentGeneration', 'acceptedReceiptRefs'],
  }),

  makeContract('runtime.agent_handoff/1', 'morpheus-runtime', 'operational', {
    properties: {
      handoffId: NON_EMPTY_STRING,
      runId: NON_EMPTY_STRING,
      checkpointId: NON_EMPTY_STRING,
      fromGeneration: { type: 'integer', minimum: 1 },
      toGeneration: { type: 'integer', minimum: 2 },
    },
    required: ['handoffId', 'runId', 'checkpointId', 'fromGeneration', 'toGeneration'],
  }),

  makeContract('runtime.agent_qualification_case/1', 'morpheus-runtime', 'static', {
    properties: {
      caseId: NON_EMPTY_STRING,
      suite: { type: 'string', enum: ['T25', 'H01-H22', 'E01-E14'] },
      fixtureHash: SHA256_TYPE,
      allowedOperations: { type: 'array', items: NON_EMPTY_STRING },
    },
    required: ['caseId', 'suite', 'fixtureHash', 'allowedOperations'],
  }),

  makeContract('runtime.agent_qualification_receipt/1', 'morpheus-runtime', 'operational', {
    properties: {
      receiptId: NON_EMPTY_STRING,
      caseId: NON_EMPTY_STRING,
      model: NON_EMPTY_STRING,
      passed: { type: 'boolean' },
      interventionsCount: { type: 'integer', minimum: 0 },
      evidenceScope: { type: 'string', enum: ['fixture', 'local_render', 'provider_sample', 'human_review'] },
    },
    required: ['receiptId', 'caseId', 'model', 'passed', 'evidenceScope'],
  }),

  makeContract('contract.validation.structural/1', 'morpheus-contracts', 'operational', {
    properties: {
      validationId: NON_EMPTY_STRING,
      targetContract: NON_EMPTY_STRING,
      targetRevision: { type: 'integer', minimum: 0 },
      passed: { type: 'boolean' },
      blocking: { type: 'boolean', const: true },
      checks: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            rule: {
              type: 'string',
              enum: [
                'closed_json_schema',
                'dual_index_entity_or_card_link',
                'fluid_duration_positive',
                'contiguous_half_open_intervals',
                'prompt_economy_5block',
                'image_over_text_smart_baseline',
                'banned_render_or_id_leak',
                'deterministic_5group_slot_order_style_last',
                'exif1_normalized_canvas',
                'writer_epoch_fence',
                'sha256_verified_bytes',
                'model_registry_pin',
                'zero_wallet_or_secret_fields',
              ],
            },
            passed: { type: 'boolean' },
            jsonPath: { type: 'string' },
            detail: { type: 'string' },
          },
          required: ['rule', 'passed'],
        },
      },
    },
    required: ['validationId', 'targetContract', 'targetRevision', 'passed', 'blocking', 'checks'],
  }),

  makeContract('contract.validation.perceivable/1', 'morpheus-contracts', 'operational', {
    properties: {
      validationId: NON_EMPTY_STRING,
      evidenceScope: { type: 'string', enum: ['fixture', 'local_render', 'provider_sample', 'human_review'] },
      inputFingerprintSha256: SHA256_TYPE,
      outputSha256: { type: ['string', 'null'], pattern: '^[a-f0-9]{64}$' },
      status: { type: 'string', enum: ['passed', 'flagged', 'not_run', 'inconclusive'] },
      dimensions: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            check: {
              type: 'string',
              enum: [
                'comprehension_speech_rate_plausibility',
                'spatial_static_geometry',
                'spatial_seek_invariance',
                'spatial_rendered_visibility_12fps_jump',
                'zero_dead_frames_motion',
                'stapled_label_scaled_legibility',
                'whisper_dialogue_alignment_s14',
                'muted_mv_master_sync',
                'svg_comic_lettering_fit',
                'comic_graphical_normalization_contrast',
                'nine_dim_media_review',
                'ui_rendered_zero_ghost_copy_a11y',
              ],
            },
            result: { type: 'string', enum: ['passed', 'failed', 'not_run', 'unsupported', 'inconclusive'] },
            measuredValue: { type: ['number', 'string'] },
            notes: { type: 'string' },
          },
          required: ['check', 'result'],
        },
      },
    },
    required: ['validationId', 'evidenceScope', 'inputFingerprintSha256', 'outputSha256', 'status', 'dimensions'],
  }),

  makeContract('contract.conflict_alert/1', 'morpheus-contracts', 'operational', {
    properties: {
      alertId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      origin: { type: 'string', enum: ['checker', 'engine', 'model'] },
      blocking: { type: 'boolean', const: false },
      code: NON_EMPTY_STRING,
      message: NON_EMPTY_STRING,
      whereToFix: WHERE_TO_FIX_SCHEMA,
      howToFix: NON_EMPTY_STRING,
      suggestedPatches: SUGGESTED_PATCHES_SCHEMA,
    },
    required: ['alertId', 'projectId', 'origin', 'blocking', 'code', 'message', 'whereToFix', 'howToFix', 'suggestedPatches'],
  }),

  // =========================================================================
  // 2. STORY ATOM (11)
  // =========================================================================
  makeContract('story.project/1', 'story-atom', 'authored', {
    properties: {
      projectId: NON_EMPTY_STRING,
      ownerAuthId: { type: 'string', format: 'uuid' },
      title: NON_EMPTY_STRING,
      brief: { type: 'object' },
      revision: { type: 'integer', minimum: 1 },
    },
    required: ['projectId', 'ownerAuthId', 'title'],
  }, { supportsDualSchema: true }),

  makeContract('story.card_patch/1', 'story-atom', 'authored', {
    properties: {
      projectId: NON_EMPTY_STRING,
      targetKind: { type: 'string', enum: ['entity', 'card'] },
      targetId: NON_EMPTY_STRING,
      operation: { type: 'string', enum: ['create', 'patch', 'rename', 'merge', 'split', 'retire'] },
      expectedRevision: { type: 'integer', minimum: 0 },
      facets: { type: 'object' },
      exclusions: { type: 'array', items: { type: 'string' } },
      inclusions: { type: 'array', items: { type: 'string' } },
    },
    required: ['projectId', 'targetKind', 'targetId', 'operation', 'facets'],
  }, { supportsDualSchema: true }),

  makeContract('story.presentation_plan/1', 'story-atom', 'authored', {
    properties: {
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      medium: { type: 'string', enum: MEDIUM_ENUM },
      planRevision: { type: 'integer', minimum: 1 },
      timeAnchorMode: { type: 'string', enum: TIME_ANCHOR_MODE_ENUM },
      items: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            shotOrPageId: NON_EMPTY_STRING,
            orderIndex: { type: 'integer', minimum: 0 },
            tpSpan: {
              type: 'array',
              prefixItems: [TP_ID_TYPE, TP_ID_TYPE],
              items: false,
            },
            duration_seconds: POSITIVE_FLOAT,
            audio_anchor_asset_id: { type: ['string', 'null'] },
          },
          required: ['shotOrPageId', 'orderIndex', 'tpSpan', 'duration_seconds'],
        },
      },
    },
    required: ['projectId', 'outputWorkspaceId', 'medium', 'planRevision', 'timeAnchorMode', 'items'],
  }, { supportsDualSchema: true }),

  makeContract('story.class_lexicon/1', 'story-atom', 'provisional', {
    properties: {
      projectId: NON_EMPTY_STRING,
      sourceId: NON_EMPTY_STRING,
      sourceSha256: SHA256_TYPE,
      combinedPrefixDigest: SHA256_TYPE,
      lexiconRevision: { type: 'integer', minimum: 1 },
      entities: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            entityId: ENTITY_ULID_TYPE,
            canonicalName: { type: 'string', pattern: '^[a-z][a-z0-9_]*$' },
            displayLabel: NON_EMPTY_STRING,
            entityClass: { type: 'string', enum: ENTITY_CLASS_ENUM },
            scopedAliases: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                properties: {
                  alias: NON_EMPTY_STRING,
                  scopeTpRange: {
                    type: 'array',
                    prefixItems: [TP_ID_TYPE, TP_ID_TYPE],
                    items: false,
                  },
                },
                required: ['alias'],
              },
            },
            baseAppearance: { type: 'string' },
            evidenceTps: { type: 'array', items: TP_ID_TYPE },
          },
          required: ['entityId', 'canonicalName', 'displayLabel', 'entityClass', 'scopedAliases', 'baseAppearance', 'evidenceTps'],
        },
      },
      knownFacts: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            factId: NON_EMPTY_STRING,
            subjectEntityId: ENTITY_ULID_TYPE,
            predicate: NON_EMPTY_STRING,
            objectTarget: {
              type: 'object',
              additionalProperties: false,
              properties: {
                kind: { type: 'string', enum: ['entity', 'card', 'literal'] },
                refOrValue: NON_EMPTY_STRING,
              },
              required: ['kind', 'refOrValue'],
            },
            temporalScope: NON_EMPTY_STRING,
            uncertainty: { type: ['string', 'null'] },
            evidenceTps: { type: 'array', items: TP_ID_TYPE },
          },
          required: ['factId', 'subjectEntityId', 'predicate', 'objectTarget', 'temporalScope', 'evidenceTps'],
        },
      },
    },
    required: ['projectId', 'sourceId', 'sourceSha256', 'combinedPrefixDigest', 'lexiconRevision', 'entities', 'knownFacts'],
  }, { supportsDualSchema: true }),

  makeContract('story.time_point/1', 'story-atom', 'provisional', TIME_POINT_SCHEMA_BODY, { supportsDualSchema: true }),

  makeContract('story.time_graph_batch/1', 'story-atom', 'provisional', {
    properties: {
      projectId: NON_EMPTY_STRING,
      sourceId: NON_EMPTY_STRING,
      frozenLexiconRevision: { type: 'integer', minimum: 1 },
      combinedPrefixDigest: SHA256_TYPE,
      coreTpRange: { type: 'array', prefixItems: [TP_ID_TYPE, TP_ID_TYPE], items: false },
      marginTpRange: { type: 'array', prefixItems: [TP_ID_TYPE, TP_ID_TYPE], items: false },
      timePoints: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: TIME_POINT_SCHEMA_BODY.properties,
          required: TIME_POINT_SCHEMA_BODY.required,
          if: TIME_POINT_SCHEMA_BODY.if,
          then: TIME_POINT_SCHEMA_BODY.then,
        },
      },
      modelIssues: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            code: NON_EMPTY_STRING,
            message: NON_EMPTY_STRING,
            tpIds: { type: 'array', items: TP_ID_TYPE },
          },
          required: ['code', 'message', 'tpIds'],
        },
      },
    },
    required: ['projectId', 'sourceId', 'frozenLexiconRevision', 'combinedPrefixDigest', 'coreTpRange', 'marginTpRange', 'timePoints'],
  }, { supportsDualSchema: true }),

  makeContract('story.advisory_notice/1', 'story-atom', 'provisional', {
    properties: {
      noticeId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      origin: { type: 'string', enum: ['checker', 'engine', 'model'] },
      blocking: { type: 'boolean', const: false },
      code: NON_EMPTY_STRING,
      message: NON_EMPTY_STRING,
      tpIds: { type: 'array', items: TP_ID_TYPE },
      whereToFix: WHERE_TO_FIX_SCHEMA,
      howToFix: NON_EMPTY_STRING,
      suggestedPatches: SUGGESTED_PATCHES_SCHEMA,
    },
    required: ['noticeId', 'projectId', 'origin', 'blocking', 'code', 'message', 'whereToFix', 'howToFix', 'suggestedPatches'],
  }),

  makeContract('story.prop_state_facet/1', 'story-atom', 'authored', {
    properties: {
      propEntityId: ENTITY_ULID_TYPE,
      arrangementMode: { type: 'string', enum: ['exact_grid', 'descriptive_layout'] },
      stateLabel: NON_EMPTY_STRING,
      wearTags: { type: 'array', items: { type: 'string' } },
      tpSpan: { type: 'array', prefixItems: [TP_ID_TYPE, TP_ID_TYPE], items: false },
    },
    required: ['propEntityId', 'arrangementMode', 'stateLabel', 'tpSpan'],
  }, { supportsDualSchema: true }),

  makeContract('story.prop_progression/1', 'story-atom', 'authored', {
    properties: {
      progressionId: NON_EMPTY_STRING,
      propEntityId: ENTITY_ULID_TYPE,
      fromStateCardRef: NON_EMPTY_STRING,
      toStateCardRef: NON_EMPTY_STRING,
      triggerTpId: TP_ID_TYPE,
    },
    required: ['progressionId', 'propEntityId', 'fromStateCardRef', 'toStateCardRef', 'triggerTpId'],
  }, { supportsDualSchema: true }),

  makeContract('story.resolved_scene/1', 'story-atom', 'derived', {
    properties: {
      projectId: NON_EMPTY_STRING,
      sceneId: NON_EMPTY_STRING,
      revision: { type: 'integer', minimum: 1 },
      frameManifest: {
        type: 'object',
        additionalProperties: false,
        properties: {
          visibleEntityIds: { type: 'array', items: ENTITY_ULID_TYPE },
          presentEntityIds: { type: 'array', items: ENTITY_ULID_TYPE },
          omittedCount: { type: 'integer', minimum: 0 },
        },
        required: ['visibleEntityIds', 'presentEntityIds', 'omittedCount'],
      },
    },
    required: ['projectId', 'sceneId', 'revision', 'frameManifest'],
  }),

  makeContract('story.context_packet/1', 'story-atom', 'derived', {
    properties: {
      projectId: NON_EMPTY_STRING,
      readRevision: { type: 'integer', minimum: 1 },
      storyAsDataNotice: NON_EMPTY_STRING,
      maxItems: { type: 'integer', minimum: 1 },
      omittedCount: { type: 'integer', minimum: 0 },
      deeperReadHandle: { type: ['string', 'null'] },
    },
    required: ['projectId', 'readRevision', 'storyAsDataNotice', 'omittedCount'],
  }),

  // =========================================================================
  // 3. MEDIA (10)
  // =========================================================================
  makeContract('media.reference_manifest/1', 'morpheus-media', 'derived', {
    properties: {
      projectId: NON_EMPTY_STRING,
      lookDigest: SHA256_TYPE,
      styleSheetMedium: { type: 'string', enum: MEDIUM_ENUM },
      styleAssetId: NON_EMPTY_STRING,
      modelId: { type: 'string', const: 'nano_banana_2_1' },
      entries: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            entityId: ENTITY_ULID_TYPE,
            role: { type: 'string', enum: ['style_sheet', 'identity', 'character_sheet', 'state_reference', 'prop_identity', 'location_reference'] },
            assetId: NON_EMPTY_STRING,
            cleanOriginalSha256: SHA256_TYPE,
            derivativeSha256: SHA256_TYPE,
            exifOrientation: { type: 'integer', const: 1 },
          },
          required: ['entityId', 'role', 'assetId', 'cleanOriginalSha256', 'derivativeSha256', 'exifOrientation'],
        },
      },
    },
    required: ['projectId', 'lookDigest', 'styleSheetMedium', 'styleAssetId', 'modelId', 'entries'],
  }, { supportsDualSchema: true }),

  makeContract('media.shot_packet/1', 'morpheus-media', 'derived', {
    properties: {
      packetId: NON_EMPTY_STRING,
      packetDigest: SHA256_TYPE,
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      shotId: NON_EMPTY_STRING,
      medium: { type: 'string', enum: MEDIUM_ENUM },
      presentationPlanRevision: { type: 'integer', minimum: 1 },
      method: { type: 'string', enum: SHOT_METHOD_ENUM },
      tpSpan: { type: 'array', prefixItems: [TP_ID_TYPE, TP_ID_TYPE], items: false },
      duration_seconds: POSITIVE_FLOAT,
      timeAnchorMode: { type: 'string', enum: TIME_ANCHOR_MODE_ENUM },
      audio_anchor_asset_id: { type: ['string', 'null'] },
      orderedSlots: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            slotOrdinal: { type: 'string', pattern: '^Image[1-9][0-9]*$' },
            groupOrder: { type: 'integer', enum: [1, 2, 3, 4, 5] },
            role: {
              type: 'string',
              enum: [
                'location_reference',
                'character_sheet',
                'identity',
                'prop_identity',
                'state_reference',
                'previous_output',
                'blocking_still',
                'previs_video',
                'style_sheet',
              ],
            },
            assetId: NON_EMPTY_STRING,
            cleanOriginalSha256: SHA256_TYPE,
            derivativeSha256: SHA256_TYPE,
            staplingPolicy: { type: 'string', enum: ['top_right_label', 'center_yellow_style_exclusion', 'previs_banner', 'continuity_banner', 'clean'] },
          },
          required: ['slotOrdinal', 'groupOrder', 'role', 'assetId', 'cleanOriginalSha256', 'derivativeSha256', 'staplingPolicy'],
        },
      },
      compiledPromptText: NON_EMPTY_STRING,
      exclusions: { type: 'array', items: { type: 'string' } },
      inclusions: { type: 'array', items: { type: 'string' } },
      dependencyDigest: SHA256_TYPE,
    },
    required: [
      'projectId',
      'outputWorkspaceId',
      'shotId',
      'medium',
      'presentationPlanRevision',
      'method',
      'tpSpan',
      'duration_seconds',
      'timeAnchorMode',
      'orderedSlots',
      'compiledPromptText',
      'dependencyDigest',
    ],
  }, { supportsDualSchema: true }),

  makeContract('media.assembly_recipe/1', 'morpheus-media', 'derived', {
    properties: {
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      medium: { type: 'string', enum: MEDIUM_ENUM },
      presentationPlanRevision: { type: 'integer', minimum: 1 },
      fpsNumerator: { type: 'integer', minimum: 1 },
      fpsDenominator: { type: 'integer', minimum: 1 },
      tracks: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            trackId: NON_EMPTY_STRING,
            kind: { type: 'string', enum: ['video', 'audio_master', 'voice_line', 'sound_effect', 'comic_overlay', 'title_graphic'] },
            items: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                properties: {
                  itemId: NON_EMPTY_STRING,
                  startSeconds: { type: 'number', minimum: 0 },
                  endSeconds: POSITIVE_FLOAT,
                  assetId: NON_EMPTY_STRING,
                },
                required: ['itemId', 'startSeconds', 'endSeconds', 'assetId'],
              },
            },
          },
          required: ['trackId', 'kind', 'items'],
        },
      },
    },
    required: ['projectId', 'outputWorkspaceId', 'medium', 'presentationPlanRevision', 'fpsNumerator', 'fpsDenominator', 'tracks'],
  }, { supportsDualSchema: true }),

  makeContract('media.submit_prepared/1', 'morpheus-media', 'command', {
    properties: {
      packetId: NON_EMPTY_STRING,
      packetDigest: SHA256_TYPE,
      kind: { type: 'string', enum: ['image', 'video', 'storyboard', 'comic_page'] },
      connectionProvider: { type: 'string', enum: ['higgsfield_api_key', 'higgsfield_connector'] },
      approvalToken: NON_EMPTY_STRING,
      retry: { type: 'boolean' },
      submissionRequestId: NON_EMPTY_STRING,
    },
    required: ['packetId', 'packetDigest', 'kind'],
    if: { properties: { retry: { const: true } }, required: ['retry'] },
    then: { required: ['submissionRequestId'] },
    else: { not: { required: ['submissionRequestId'] } },
  }),

  makeContract('media.job_query/1', 'morpheus-media', 'command', {
    properties: { jobId: NON_EMPTY_STRING, submissionRequestId: NON_EMPTY_STRING },
    if: { required: ['jobId'] },
    then: { not: { required: ['submissionRequestId'] } },
    else: { required: ['submissionRequestId'] },
  }),

  makeContract('media.audio_first/1', 'morpheus-media', 'command', {
    properties: {
      sourceId: NON_EMPTY_STRING, tpId: TP_ID_TYPE, expectedRevision: {type:'integer',minimum:1},
      voiceId: NON_EMPTY_STRING, voiceType: {type:'string',enum:['preset','element']},
      retry: {type:'boolean'}, submissionRequestId: NON_EMPTY_STRING,
    },
    required:['sourceId','tpId','expectedRevision','voiceId','voiceType'],
    if:{properties:{retry:{const:true}},required:['retry']},
    then:{required:['submissionRequestId']},else:{not:{required:['submissionRequestId']}},
  }),

  makeContract('media.supplied_audio/1', 'morpheus-media', 'command', {
    properties: {
      sourceId:NON_EMPTY_STRING,tpId:TP_ID_TYPE,expectedRevision:{type:'integer',minimum:1},
      source:{oneOf:[
        {type:'object',additionalProperties:false,properties:{kind:{const:'upload'},scope:{type:'string',enum:['per_time_point','whole_track']},fileName:NON_EMPTY_STRING,sha256:SHA256_TYPE,contentBase64:{type:'string',minLength:4,maxLength:29360128,pattern:'^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$'}},required:['kind','scope','fileName','sha256','contentBase64']},
        {type:'object',additionalProperties:false,properties:{kind:{const:'stored_asset'},scope:{type:'string',enum:['per_time_point','whole_track']},assetId:NON_EMPTY_STRING,sha256:SHA256_TYPE},required:['kind','scope','assetId','sha256']},
      ]},
      span:{type:'object',additionalProperties:false,properties:{startSeconds:{type:'number',minimum:0},endSeconds:POSITIVE_FLOAT},required:['startSeconds','endSeconds']},
    },required:['sourceId','tpId','expectedRevision','source'],
  }),

  makeContract('media.audio_anchor_receipt/1', 'morpheus-media', 'operational', {
    properties:{
      requestId:NON_EMPTY_STRING,sourceId:NON_EMPTY_STRING,tpId:TP_ID_TYPE,timePointRevision:{type:'integer',minimum:1},
      status:{const:'applied'},anchorMode:{const:'supplied_audio'},scope:{const:'per_time_point'},
      inputKind:{type:'string',enum:['upload','stored_asset']},assetId:NON_EMPTY_STRING,sha256:SHA256_TYPE,
      measurementRevision:SHA256_TYPE,startSeconds:{const:0},endSeconds:POSITIVE_FLOAT,durationSeconds:POSITIVE_FLOAT,
      measurementKind:{const:'container_probe'},evidenceScope:{const:'local_file'},reviewStatus:{const:'not_run'},
    },required:['requestId','sourceId','tpId','timePointRevision','status','anchorMode','scope','inputKind','assetId','sha256','measurementRevision','startSeconds','endSeconds','durationSeconds','measurementKind','evidenceScope','reviewStatus'],
  }),

  makeContract('media.prepared_job/1', 'morpheus-media', 'operational', {
    properties: {
      jobId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      provider: { type: 'string', const: 'higgsfield' },
      modelId: { type: 'string', enum: HIGGSFIELD_MODEL_ENUM },
      shotPacketId: NON_EMPTY_STRING,
      audioReferenceAssetIds: { type: 'array', items: NON_EMPTY_STRING },
      mutedClip: { type: 'boolean' },
      requestDigestSha256: SHA256_TYPE,
    },
    required: ['jobId', 'projectId', 'provider', 'modelId', 'shotPacketId', 'requestDigestSha256'],
  }),

  makeContract('media.job_receipt/1', 'morpheus-media', 'operational', {
    properties: {
      requestId: NON_EMPTY_STRING,
      packetId: { type: ['string', 'null'] },
      requestDigestSha256: SHA256_TYPE,
      reviewStatus: { type: 'string', enum: ['not_run', 'flagged'] },
      diagnosticCode: NON_EMPTY_STRING,
      audioAnchorStatus:{type:'string',enum:['applied','out_of_date','collected_unlinked']},
      jobId: NON_EMPTY_STRING,
      provider: { type: 'string', const: 'higgsfield' },
      modelId: { type: 'string', enum: HIGGSFIELD_MODEL_ENUM },
      providerJobId: { type: ['string', 'null'] },
      status: { type: 'string', enum: ['queued', 'running', 'submitted', 'dispatch_uncertain', 'needs_check', 'blocked', 'retry_queued', 'collected_unlinked', 'completed', 'failed', 'gave_up'] },
      outputAssetId: { type: ['string', 'null'] },
    },
    required: ['jobId', 'provider', 'modelId', 'status'],
  }),

  makeContract('media.retry_episode/1', 'morpheus-media', 'operational', {
    properties: {
      episodeId: NON_EMPTY_STRING,
      jobId: NON_EMPTY_STRING,
      pinnedModelId: { type: 'string', enum: HIGGSFIELD_MODEL_ENUM },
      initialAttemptCount: { type: 'integer', const: 1 },
      retriesUsed: { type: 'integer', minimum: 0, maximum: 2 },
      maxRetries: { type: 'integer', const: 2 },
      autoModelFallback: { type: 'boolean', const: false },
      terminalState: { type: 'string', enum: ['active', 'succeeded', 'gave_up'] },
    },
    required: ['episodeId', 'jobId', 'pinnedModelId', 'initialAttemptCount', 'retriesUsed', 'maxRetries', 'autoModelFallback', 'terminalState'],
  }),

  makeContract('media.asset_receipt/1', 'morpheus-media', 'operational', {
    properties: {
      assetId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      bucket: { type: 'string', enum: ['morpheus-sources', 'morpheus-assets', 'morpheus-deliveries', 'morpheus-shadow'] },
      sha256: SHA256_TYPE,
      byteLength: { type: 'integer', minimum: 1 },
      mimeType: NON_EMPTY_STRING,
      status: { type: 'string', enum: ['staged', 'linked', 'quarantined'] },
    },
    required: ['assetId', 'projectId', 'bucket', 'sha256', 'byteLength', 'mimeType', 'status'],
  }),

  makeContract('media.delivery/1', 'morpheus-media', 'operational', {
    properties: {
      deliveryId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      status: { type: 'string', enum: ['complete', 'delivered_with_gaps'] },
      assetIds: { type: 'array', items: NON_EMPTY_STRING },
      correctionCardKeys: { type: 'array', items: NON_EMPTY_STRING },
      dialogueGapCount: { type: 'integer', minimum: 0 },
    },
    required: ['deliveryId', 'projectId', 'outputWorkspaceId', 'status', 'assetIds'],
  }),

  makeContract('media.comic_balloon_patch/1', 'morpheus-media', 'authored', {
    properties: {
      patch_id: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      page_shot_id: NON_EMPTY_STRING,
      patch_mode: { type: 'string', enum: ['native_preserved', 'graphical_override', 'text_edit', 'new_balloon'] },
      balloon_bbox: {
        type: 'object',
        additionalProperties: false,
        properties: {
          x: { type: 'number', minimum: 0 },
          y: { type: 'number', minimum: 0 },
          width: POSITIVE_FLOAT,
          height: POSITIVE_FLOAT,
          unit: { type: 'string', enum: ['px', 'normalized'] },
        },
        required: ['x', 'y', 'width', 'height'],
      },
      infill_mode: { type: 'string', enum: ['clean_infill', 'solid_white', 'sampled_background', 'patch_mask', 'none'] },
      normalized_text: { type: 'string' },
      font_spec: {
        type: 'object',
        additionalProperties: false,
        properties: {
          family: NON_EMPTY_STRING,
          size_px: POSITIVE_FLOAT,
          weight: { type: ['string', 'integer'] },
          style: { type: 'string', enum: ['normal', 'italic'] },
          align: { type: 'string', enum: ['left', 'center', 'right'] },
          color: NON_EMPTY_STRING,
          letter_spacing: { type: 'number' },
          line_height: POSITIVE_FLOAT,
        },
        required: ['family', 'size_px', 'color'],
      },
      contrast_ok: { type: 'boolean' },
      balloon_type: { type: 'string', enum: ['speech', 'thought', 'caption', 'sfx'] },
      reading_order: { type: 'integer', minimum: 0 },
      speaker_entity_id: { type: ['string', 'null'], pattern: '^ent_[0-9A-HJKMNP-TV-Z]{26}$' },
    },
    required: ['patch_id', 'projectId', 'outputWorkspaceId', 'page_shot_id', 'balloon_bbox', 'infill_mode', 'normalized_text', 'font_spec', 'contrast_ok'],
  }, { supportsDualSchema: true }),

  makeContract('media.comic_flipbook/1', 'morpheus-media', 'derived', {
    properties: {
      flipbook_id: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      outputWorkspaceId: NON_EMPTY_STRING,
      presentation_plan_revision: { type: 'integer', minimum: 1 },
      timeAnchorMode: { type: 'string', enum: TIME_ANCHOR_MODE_ENUM },
      aspect_ratio: { type: 'string', const: '2:3' },
      total_duration_seconds: POSITIVE_FLOAT,
      pages: {
        type: 'array',
        minItems: 1,
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            page_shot_id: NON_EMPTY_STRING,
            page_number: { type: 'integer', minimum: 1 },
            tp_span: { type: 'array', prefixItems: [TP_ID_TYPE, TP_ID_TYPE], items: false },
            duration_seconds: POSITIVE_FLOAT,
            clean_art_asset_id: NON_EMPTY_STRING,
            composited_asset_id: NON_EMPTY_STRING,
            balloon_patch_ids: { type: 'array', items: NON_EMPTY_STRING },
            audio_anchor_asset_id: { type: ['string', 'null'] },
            audio_segments: {
              type: 'array',
              items: {
                type: 'object',
                additionalProperties: false,
                properties: {
                  segment_id: NON_EMPTY_STRING,
                  start_seconds: { type: 'number', minimum: 0 },
                  end_seconds: POSITIVE_FLOAT,
                  speaker_entity_id: { type: ['string', 'null'], pattern: '^ent_[0-9A-HJKMNP-TV-Z]{26}$' },
                  audio_asset_id: NON_EMPTY_STRING,
                  text: { type: 'string' },
                },
                required: ['segment_id', 'start_seconds', 'end_seconds', 'audio_asset_id'],
              },
            },
          },
          required: ['page_shot_id', 'page_number', 'tp_span', 'duration_seconds', 'clean_art_asset_id', 'composited_asset_id', 'audio_segments'],
        },
      },
      export_formats: {
        type: 'array',
        minItems: 1,
        items: { type: 'string', enum: ['mp4', 'interactive_flipbook'] },
      },
      output_asset_id: { type: ['string', 'null'] },
    },
    required: ['flipbook_id', 'projectId', 'outputWorkspaceId', 'presentation_plan_revision', 'timeAnchorMode', 'aspect_ratio', 'total_duration_seconds', 'pages', 'export_formats'],
  }, { supportsDualSchema: true }),

  // =========================================================================
  // 4. SPATIAL LANG (6)
  // =========================================================================
  makeContract('spatial.engine_capabilities/1', 'SpatialLang', 'static', {
    properties: {
      engineAbiVersion: NON_EMPTY_STRING,
      units: { type: 'string', const: 'meters' },
      handedness: { type: 'string', const: 'right_handed_y_up' },
      supportedPasses: { type: 'array', items: { type: 'string' } },
      maxCaptureResolution: { type: 'integer', minimum: 1 },
    },
    required: ['engineAbiVersion', 'units', 'handedness', 'supportedPasses'],
  }),

  makeContract('spatial.world_bundle/2', 'SpatialLang', 'authored', {
    properties: {
      bundleId: NON_EMPTY_STRING,
      bundleRevision: { type: 'integer', minimum: 1 },
      contentDigest: SHA256_TYPE,
      units: { type: 'string', const: 'meters' },
      sceneLanguageVersion: NON_EMPTY_STRING,
      assetManifest: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            logicalName: NON_EMPTY_STRING,
            sha256: SHA256_TYPE,
            mimeType: NON_EMPTY_STRING,
            byteLength: { type: 'integer', minimum: 1 },
          },
          required: ['logicalName', 'sha256', 'mimeType', 'byteLength'],
        },
      },
      entityBindings: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            localInstanceId: NON_EMPTY_STRING,
            opaqueEntityRef: NON_EMPTY_STRING,
            representationRevision: { type: 'integer', minimum: 1 },
          },
          required: ['localInstanceId', 'opaqueEntityRef', 'representationRevision'],
        },
      },
    },
    required: ['bundleId', 'bundleRevision', 'contentDigest', 'units', 'sceneLanguageVersion', 'assetManifest', 'entityBindings'],
  }),

  makeContract('spatial.scene_request/1', 'SpatialLang', 'derived', {
    properties: {
      requestId: NON_EMPTY_STRING,
      bundleId: NON_EMPTY_STRING,
      bundleRevision: { type: 'integer', minimum: 1 },
      sceneId: NON_EMPTY_STRING,
      neutralBindings: { type: 'array', items: { type: 'object' } },
    },
    required: ['requestId', 'bundleId', 'bundleRevision', 'sceneId'],
  }),

  makeContract('spatial.check_report/1', 'SpatialLang', 'operational', {
    properties: {
      reportId: NON_EMPTY_STRING,
      sceneRevision: { type: 'integer', minimum: 1 },
      policyVersion: NON_EMPTY_STRING,
      completedStages: {
        type: 'array',
        items: { type: 'string', enum: ['static', 'sampled_state', 'rendered'] },
      },
      checks: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            checkId: NON_EMPTY_STRING,
            stage: { type: 'string', enum: ['static', 'sampled_state', 'rendered'] },
            result: { type: 'string', enum: ['passed', 'failed', 'not_run', 'unsupported', 'inconclusive'] },
            detail: { type: 'string' },
          },
          required: ['checkId', 'stage', 'result'],
        },
      },
    },
    required: ['reportId', 'sceneRevision', 'policyVersion', 'completedStages', 'checks'],
  }),

  makeContract('spatial.capture_request/1', 'SpatialLang', 'operational', {
    properties: {
      captureId: NON_EMPTY_STRING,
      bundleRevision: { type: 'integer', minimum: 1 },
      passes: {
        type: 'array',
        items: { type: 'string', enum: ['clean_color', 'callout_color', 'depth', 'normal', 'object_id', 'camera_pose', 'tag_legend'] },
      },
      fpsNumerator: { type: 'integer', minimum: 1 },
      fpsDenominator: { type: 'integer', minimum: 1 },
      timestamps: { type: 'array', items: { type: 'number', minimum: 0 } },
    },
    required: ['captureId', 'bundleRevision', 'passes', 'fpsNumerator', 'fpsDenominator', 'timestamps'],
  }),

  makeContract('spatial.capture_receipt/1', 'SpatialLang', 'operational', {
    properties: {
      captureId: NON_EMPTY_STRING,
      planDigest: SHA256_TYPE,
      terminalStatus: { type: 'string', enum: ['complete', 'incomplete', 'failed'] },
      artifacts: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            artifactId: NON_EMPTY_STRING,
            pass: NON_EMPTY_STRING,
            sha256: SHA256_TYPE,
            byteLength: { type: 'integer', minimum: 1 },
          },
          required: ['artifactId', 'pass', 'sha256', 'byteLength'],
        },
      },
    },
    required: ['captureId', 'planDigest', 'terminalStatus', 'artifacts'],
  }),

  // =========================================================================
  // 5. STUDIO (4)
  // =========================================================================
  makeContract('studio.session/1', 'cloud-studio', 'authored', {
    properties: {
      sessionId: NON_EMPTY_STRING,
      projectId: NON_EMPTY_STRING,
      conversationId: NON_EMPTY_STRING,
      selectedDestination: { type: 'string', enum: ['overview', 'story', 'scenes', 'references', 'production', 'delivery', 'activity'] },
    },
    required: ['sessionId', 'projectId', 'conversationId'],
  }),

  makeContract('studio.preference/1', 'cloud-studio', 'authored', {
    properties: {
      ownerAuthId: { type: 'string', format: 'uuid' },
      accountSelectionMode: { type: 'string', enum: ['byo_key', 'higgsfield_connector', 'cli_subscription'] },
      reducedMotion: { type: 'boolean' },
    },
    required: ['ownerAuthId', 'accountSelectionMode'],
  }),

  makeContract('studio.project_location/1', 'cloud-studio', 'authored', {
    properties: {
      projectId: NON_EMPTY_STRING,
      destination: { type: 'string', enum: ['overview', 'story', 'scenes', 'references', 'production', 'delivery', 'activity'] },
      outputWorkspaceId: { type: ['string', 'null'] },
      storySceneId: { type: ['string', 'null'] },
      shotId: { type: ['string', 'null'] },
      entityId: { type: ['string', 'null'] },
      assetId: { type: ['string', 'null'] },
      runId: { type: ['string', 'null'] },
      lens: { type: ['string', 'null'], enum: ['focused', 'detailed', 'narrative', 'list', 'timeline', null] },
      conversationId: { type: ['string', 'null'] },
    },
    required: ['projectId', 'destination'],
  }),

  // 100% BYO masked status projection ONLY — ZERO wallet/credit-ledger/pricing-ceiling/plaintext-secret fields!
  makeContract('studio.user_connection/1', 'cloud-studio', 'authored', {
    properties: {
      connection_id: NON_EMPTY_STRING,
      owner_auth_id: { type: 'string', format: 'uuid' },
      provider: { type: 'string', enum: BYO_PROVIDER_ENUM },
      auth_mode: { type: 'string', enum: ['api_key', 'oauth_connector', 'cli_subscription'] },
      connected: { type: 'boolean' },
      key_hint_last4: { type: ['string', 'null'], minLength: 1, maxLength: 4, pattern: '^[A-Za-z0-9]{1,4}$' },
      cli_command_ref: { type: ['string', 'null'] },
      status: { type: 'string', enum: ['connected', 'disconnected', 'expired', 'error', 'unverified'] },
      last_verified_at: { type: ['string', 'null'], format: 'date-time' },
      label: { type: 'string' },
    },
    required: ['connection_id', 'owner_auth_id', 'provider', 'auth_mode', 'connected', 'key_hint_last4', 'cli_command_ref', 'status', 'last_verified_at'],
  }),

  // =========================================================================
  // 6. SKILLS (4)
  // =========================================================================
  makeContract('skills.catalog/1', 'morpheus-skills', 'static', {
    properties: {
      catalogVersion: NON_EMPTY_STRING,
      entries: {
        type: 'array',
        items: {
          type: 'object',
          additionalProperties: false,
          properties: {
            skillId: NON_EMPTY_STRING,
            releaseDigest: SHA256_TYPE,
            role: { type: 'string', enum: ['concierge', 'orchestrator', 'worker', 'engine'] },
          },
          required: ['skillId', 'releaseDigest', 'role'],
        },
      },
    },
    required: ['catalogVersion', 'entries'],
  }),

  makeContract('skills.release/1', 'morpheus-skills', 'static', {
    properties: {
      skillId: NON_EMPTY_STRING,
      version: NON_EMPTY_STRING,
      releaseDigest: SHA256_TYPE,
      role: { type: 'string', enum: ['concierge', 'orchestrator', 'worker', 'engine'] },
      status: { type: 'string', enum: ['active', 'superseded', 'revoked'] },
    },
    required: ['skillId', 'version', 'releaseDigest', 'role', 'status'],
  }),

  makeContract('skills.prompt_template/1', 'morpheus-skills', 'static', {
    properties: {
      templateId: NON_EMPTY_STRING,
      version: NON_EMPTY_STRING,
      role: { type: 'string', enum: ['concierge', 'orchestrator', 'worker', 'engine'] },
      blocks: {
        type: 'array',
        items: { type: 'string', enum: ['ROLE', 'CONTRACT', 'BOUNDARY', 'INPUTS', 'OUTPUT'] },
      },
      variables: { type: 'array', items: NON_EMPTY_STRING },
    },
    required: ['templateId', 'version', 'role', 'blocks', 'variables'],
  }),

  makeContract('skills.binding/1', 'morpheus-skills', 'static', {
    properties: {
      bindingId: NON_EMPTY_STRING,
      releaseDigest: SHA256_TYPE,
      compatibleContracts: { type: 'array', items: NON_EMPTY_STRING },
      applicableOperation: NON_EMPTY_STRING,
      maxInstructionTokens: { type: 'integer', minimum: 1 },
    },
    required: ['bindingId', 'releaseDigest', 'compatibleContracts', 'applicableOperation', 'maxInstructionTokens'],
  }),
];

export const CONTRACT_BY_ID = Object.freeze(
  Object.fromEntries(CONTRACT_DEFINITIONS.map((def) => [def.contractId, def])),
);
