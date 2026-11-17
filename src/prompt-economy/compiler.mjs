export const ALLOWED_ROLES = Object.freeze([
  'concierge',
  'orchestrator',
  'worker',
  'engine',
]);

export const BLOCK_ORDER = Object.freeze([
  'ROLE',
  'CONTRACT',
  'BOUNDARY',
  'INPUTS',
  'OUTPUT',
]);

export const BANNED_RENDER_TOKEN_RE = /\b(?:render|rendering|renderer)\b/gi;

export const LEAKED_INTERNAL_ID_RE =
  /\b(?:ent_[0-9A-Za-z_-]+|tp_[0-9A-Za-z_-]+|(?:scn|shot|card|asset|job|run|proj|usr|patch|flip)_[0-9][0-9A-Za-z_-]{3,})\b|sha256:[0-9a-fA-F]+|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi;

const GENERIC_AGENT_ROLE_PHRASE_RE =
  /\b(?:role\s*:\s*(?:the\s+)?agent|you\s+are\s+(?:an?|the)\s+(?:ai\s+)?agent|act\s+as\s+(?:an?|the)\s+(?:generic\s+)?agent|generic\s+agent)\b/i;

const FORBIDDEN_UNSCOPED_TOOL_RE =
  /^(?:raw_sql|sql\.|pg\.|db\.raw|postgres\.|higgsfield\.dispatch|provider\.dispatch|unleased_provider)/i;

const STYLE_DUMP_PATTERNS = Object.freeze([
  { label: 'explicit_style_header', re: /\b(?:art\s+style|visual\s+style|style\s+sheet|color\s+palette|visual\s+aesthetic|render\s+style)\s*:/i },
  { label: 'style_medium_dump', re: /\b(?:oil\s+painting|watercolor|cel[- ]shaded|photorealistic|hyper[- ]?realistic|anime\s+style|noir\s+aesthetic|cyberpunk\s+aesthetic|35mm\s+film\s+grain\s+look|impasto\s+brushstrokes|chiaroscuro\s+style|octane\s+look|unreal\s+engine\s+look)\b/i },
  { label: 'style_palette_dump', re: /\b(?:pastel\s+color\s+palette|neon\s+color\s+scheme|muted\s+sepia\s+aesthetic|studio\s+lighting\s+setup|volumetric\s+god\s+rays)\b/i },
]);

const APPEARANCE_DUMP_PATTERNS = Object.freeze([
  { label: 'explicit_appearance_header', re: /\b(?:base_appearance|appearance|character\s+description|physical\s+description|looks\s+like)\s*:/i },
  { label: 'eye_color_descriptor', re: /\b(?:piercing\s+|bright\s+|deep\s+)?(?:blue|green|brown|hazel|amber|grey|gray|emerald|violet|crimson|golden)\s+eyes\b/i },
  { label: 'hair_descriptor', re: /\b(?:long|short|shoulder[- ]length|waist[- ]length|cropped|curly|wavy|straight|braided|thick|messy)\s+(?:black|brown|blonde|blond|auburn|raven|silver|chestnut|red|white|grey|gray|dark)\s+(?:hair|locks|braids|curls|bob)\b|\b(?:blonde|brunette|auburn|raven|chestnut)\s+(?:hair|locks|braids|curls|bob)\b/i },
  { label: 'skin_complexion_descriptor', re: /\b(?:pale|olive|fair|porcelain|freckled|bronzed|alabaster|sun[- ]kissed)\s+(?:skin|complexion)\b/i },
  { label: 'stature_build_descriptor', re: /\b(?:tall|short|slender|muscular|stocky|petite|lean|broad[- ]shouldered)\s+(?:man|woman|person|figure|build|frame|stature)\b|\b[4-7]\s*(?:ft|feet|')\s*\d{0,2}\b/i },
  { label: 'facial_trait_descriptor', re: /\b(?:sharp\s+jawline|high\s+cheekbones|aquiline\s+nose|bushy\s+eyebrows|scar\s+(?:across|on|over)\s+(?:his|her|their)\s+(?:cheek|brow|jaw|face|lip))\b/i },
  { label: 'static_wardrobe_descriptor', re: /\b(?:wearing|dressed\s+in)\s+(?:a|an)\s+(?:red|blue|green|black|white|crimson|navy|emerald|tailored|silk|leather|wool|velvet|sleeveless|strapless)\b/i },
]);

const DEFAULT_SOFT_TOKEN_WARN = 1800;

/**
 * Normalizes a reference role label to canonical snake_case.
 * @param {string} rawRole
 * @returns {string}
 */
export function normalizeReferenceRole(rawRole) {
  if (typeof rawRole !== 'string') return '';
  const normalized = rawRole.trim().toLowerCase().replace(/[\s-]+/g, '_');
  if (normalized === 'prop_identity') return 'identity';
  return normalized;
}

/**
 * Strips quoted verbatim dialogue segments so prose-level look/style checks
 * never inspect or alter character dialogue.
 * @param {string} text
 * @returns {string}
 */
function stripQuotedDialogueForProseCheck(text) {
  if (typeof text !== 'string') return '';
  return text.replace(/"[^"\n]*"/g, ' ');
}

/**
 * Inspects prose for Image-Over-Text violations:
 * - Baseline style dumps after an approved Style Sheet
 * - Baseline appearance descriptor dumps in shot prose
 * Permits active story-moment directing prose (e.g., "rain hitting a coat", "torn hem snagging a chair").
 * @param {string} shotProse
 * @param {{ styleSheetApproved?: boolean }} [options]
 * @returns {Array<{ kind: 'style_dump' | 'appearance_dump', label: string, match: string }>}
 */
export function inspectImageOverTextProse(shotProse, options = {}) {
  if (typeof shotProse !== 'string' || !shotProse.trim()) {
    return [];
  }
  const findings = [];
  const checkableProse = stripQuotedDialogueForProseCheck(shotProse);
  const styleSheetApproved = options.styleSheetApproved !== false;

  if (styleSheetApproved) {
    for (const { label, re } of STYLE_DUMP_PATTERNS) {
      const m = checkableProse.match(re);
      if (m) {
        findings.push({ kind: 'style_dump', label, match: m[0] });
      }
    }
  }

  for (const { label, re } of APPEARANCE_DUMP_PATTERNS) {
    const m = checkableProse.match(re);
    if (m) {
      findings.push({ kind: 'appearance_dump', label, match: m[0] });
    }
  }

  return findings;
}

function validateAndFormatRole(role) {
  const errors = [];
  let roleLayer = '';
  let roleDescription = '';

  if (typeof role === 'string') {
    roleLayer = role.trim().toLowerCase();
    roleDescription = roleLayer;
  } else if (role && typeof role === 'object' && !Array.isArray(role)) {
    const candidate = role.layer ?? role.role ?? role.name ?? '';
    roleLayer = typeof candidate === 'string' ? candidate.trim().toLowerCase() : '';
    const detail = role.description ?? role.instructions ?? role.summary ?? '';
    roleDescription = typeof detail === 'string' && detail.trim()
      ? `${roleLayer}: ${detail.trim()}`
      : roleLayer;
  }

  if (!ALLOWED_ROLES.includes(roleLayer)) {
    const isGenericAgent = roleLayer === 'agent' || roleLayer === 'the agent' || roleLayer === 'ai agent';
    errors.push({
      code: 'invalid_role',
      block: 'ROLE',
      field: 'role',
      match: roleLayer || String(role ?? ''),
      message: isGenericAgent
        ? 'Generic "agent" role labels are forbidden; use one of concierge | orchestrator | worker | engine'
        : `Role must be one of ${ALLOWED_ROLES.join(' | ')}; received "${roleLayer || String(role ?? '')}"`,
    });
  } else if (GENERIC_AGENT_ROLE_PHRASE_RE.test(roleDescription)) {
    errors.push({
      code: 'invalid_role',
      block: 'ROLE',
      field: 'role',
      match: roleDescription.match(GENERIC_AGENT_ROLE_PHRASE_RE)[0],
      message: 'Generic "agent" role phrasing is forbidden in ROLE block; use explicit 4-layer role terminology',
    });
  }

  return {
    roleLayer,
    blockText: `Role Layer: ${roleDescription}`,
    errors,
  };
}

function normalizeToolsList(contract) {
  if (!contract || typeof contract !== 'object' || Array.isArray(contract)) {
    return null;
  }
  const rawTools = contract.d12Tools ?? contract.tools ?? contract.allowedTools;
  if (rawTools === undefined) return [];
  if (!Array.isArray(rawTools)) return null;
  return rawTools.map((tool) => {
    if (typeof tool === 'string') {
      return { name: tool.trim(), scope: 'job' };
    }
    if (tool && typeof tool === 'object') {
      return {
        name: String(tool.name ?? tool.id ?? '').trim(),
        scope: String(tool.scope ?? 'job').trim().toLowerCase(),
      };
    }
    return { name: '', scope: 'unknown' };
  });
}

function validateAndFormatContract(contract) {
  const errors = [];
  if (contract === undefined || contract === null || contract === '') {
    errors.push({
      code: 'missing_required_block',
      block: 'CONTRACT',
      field: 'contract',
      message: 'CONTRACT block is required',
    });
    return { blockText: '', errors };
  }

  if (typeof contract === 'string') {
    const text = contract.trim();
    const lines = [text];
    if (!/\bD12\b/i.test(text)) {
      lines.push('D12 Job-Scoped Tools: none (bounded context only)');
    }
    return { blockText: lines.join('\n'), errors };
  }

  if (typeof contract !== 'object' || Array.isArray(contract)) {
    errors.push({
      code: 'invalid_block_shape',
      block: 'CONTRACT',
      field: 'contract',
      message: 'CONTRACT must be a string or structured object',
    });
    return { blockText: '', errors };
  }

  const tools = normalizeToolsList(contract);
  if (tools === null) {
    errors.push({
      code: 'invalid_d12_tools',
      block: 'CONTRACT',
      field: 'contract.tools',
      message: 'D12 tools in CONTRACT must be an array of job-scoped tool names or descriptors',
    });
  } else {
    for (const tool of tools) {
      if (!tool.name) {
        errors.push({
          code: 'invalid_d12_tools',
          block: 'CONTRACT',
          field: 'contract.tools',
          message: 'D12 tool entry must declare a non-empty tool name',
        });
        continue;
      }
      if (FORBIDDEN_UNSCOPED_TOOL_RE.test(tool.name) || (tool.scope && tool.scope !== 'job' && tool.scope !== 'job_scoped')) {
        errors.push({
          code: 'forbidden_unscoped_tool',
          block: 'CONTRACT',
          field: 'contract.tools',
          match: tool.name,
          message: `Tool "${tool.name}" violates D12 job-scoped access (raw SQL and un-leased provider dispatch are forbidden)`,
        });
      }
    }
  }

  const lines = [];
  if (contract.contractId || contract.name) {
    lines.push(`Contract: ${contract.contractId ?? contract.name}`);
  }
  if (contract.objective || contract.task || contract.summary) {
    lines.push(`Objective: ${contract.objective ?? contract.task ?? contract.summary}`);
  }
  const formattedTools = Array.isArray(tools) && tools.length > 0
    ? tools.map((t) => `${t.name} [${t.scope || 'job'}]`).join(', ')
    : 'none (read-only bounded context)';
  lines.push(`D12 Job-Scoped Tools: ${formattedTools}`);

  return { blockText: lines.join('\n'), errors };
}

function formatSimpleBlock(blockName, value) {
  const errors = [];
  if (value === undefined || value === null || value === '') {
    errors.push({
      code: 'missing_required_block',
      block: blockName,
      field: blockName.toLowerCase(),
      message: `${blockName} block is required`,
    });
    return { blockText: '', errors };
  }
  if (typeof value === 'string') {
    return { blockText: value.trim(), errors };
  }
  if (Array.isArray(value)) {
    return { blockText: value.map((item) => `- ${String(item)}`).join('\n'), errors };
  }
  if (typeof value === 'object') {
    const lines = Object.entries(value)
      .filter(([, v]) => v !== undefined && v !== null)
      .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : String(v)}`);
    return { blockText: lines.join('\n'), errors };
  }
  return { blockText: String(value), errors };
}

function validateEntityReferences(entityRefs) {
  const errors = [];
  if (entityRefs === undefined || entityRefs === null) {
    return { sanitizedLines: [], errors };
  }
  if (!Array.isArray(entityRefs)) {
    errors.push({
      code: 'invalid_entity_refs',
      block: 'INPUTS',
      field: 'entityRefs',
      message: 'entityRefs must be an array',
    });
    return { sanitizedLines: [], errors };
  }

  const sanitizedLines = [];
  for (const ref of entityRefs) {
    if (!ref || typeof ref !== 'object') continue;
    const displayLabel = ref.label ?? ref.name ?? ref.slotLabel ?? 'Entity';
    const entityKind = String(ref.entityKind ?? ref.kind ?? ref.type ?? 'character').trim().toLowerCase();
    const hasStateChange = ref.hasStateChange !== undefined
      ? Boolean(ref.hasStateChange)
      : Boolean(ref.hasAlteredState || ref.progressionActive || ref.stateCardId || ref.wardrobeOverride);
    const roleUsed = normalizeReferenceRole(
      ref.referenceType ?? ref.referenceRole ?? ref.referenceRoleUsed ?? '',
    );

    if (hasStateChange) {
      if (roleUsed !== 'state_reference' || ref.stateReferenceId === null) {
        errors.push({
          code: 'missing_state_reference',
          block: 'INPUTS',
          field: 'entityRefs',
          match: roleUsed || 'missing',
          message: `Entity "${displayLabel}" has hasStateChange=true and MUST bind "State reference" (fallback to "${roleUsed || 'none'}" is hard-blocked)`,
        });
      }
    } else if (entityKind === 'prop') {
      if (!['identity', 'state_reference'].includes(roleUsed)) {
        errors.push({
          code: 'invalid_baseline_reference_role',
          block: 'INPUTS',
          field: 'entityRefs',
          match: roleUsed || 'missing',
          message: `Unchanged prop "${displayLabel}" must bind "Identity" (received "${roleUsed || 'none'}")`,
        });
      }
    } else if (!['character_sheet', 'identity', 'state_reference'].includes(roleUsed)) {
      errors.push({
        code: 'invalid_baseline_reference_role',
        block: 'INPUTS',
        field: 'entityRefs',
        match: roleUsed || 'missing',
        message: `Unchanged entity "${displayLabel}" must bind "Character sheet" (received "${roleUsed || 'none'}")`,
      });
    }

    const humanRefType = roleUsed === 'state_reference'
      ? 'State reference'
      : roleUsed === 'character_sheet'
        ? 'Character sheet'
        : roleUsed === 'identity'
          ? 'Identity'
          : roleUsed || 'unspecified';
    sanitizedLines.push(`- ${displayLabel} (${entityKind}): ${humanRefType}`);
  }

  return { sanitizedLines, errors };
}

function extractVerbatimDialogue(inputs) {
  if (!inputs || typeof inputs !== 'object') return [];
  const raw = inputs.dialogue ?? inputs.verbatimDialogue ?? inputs.dialogueLines;
  if (raw === undefined || raw === null) return [];
  if (typeof raw === 'string') return raw ? [raw] : [];
  if (Array.isArray(raw)) return raw.map((line) => String(line));
  return [String(raw)];
}

function isStyleSheetApproved(inputs, entityRefs) {
  if (inputs && typeof inputs === 'object') {
    if (inputs.styleSheetApproved === true || inputs.hasApprovedStyleSheet === true) return true;
    if (inputs.styleSheet && typeof inputs.styleSheet === 'object' && inputs.styleSheet.approved !== false) return true;
    if (typeof inputs.styleSheet === 'string' && inputs.styleSheet.trim()) return true;
    if (inputs.styleSheetApproved === false) return false;
  }
  if (Array.isArray(entityRefs)) {
    return entityRefs.some((ref) => {
      const kind = String(ref?.entityKind ?? ref?.kind ?? ref?.type ?? '').toLowerCase();
      return kind === 'style_sheet' && ref?.approved !== false;
    });
  }
  return false;
}

function validateAndFormatInputs(inputs, shotProse, entityRefs) {
  const errors = [];
  if (inputs === undefined || inputs === null || inputs === '') {
    errors.push({
      code: 'missing_required_block',
      block: 'INPUTS',
      field: 'inputs',
      message: 'INPUTS block is required',
    });
    return { blockText: '', preservedDialogue: [], errors };
  }

  const styleApproved = isStyleSheetApproved(inputs, entityRefs);
  const preservedDialogue = extractVerbatimDialogue(inputs);
  const { sanitizedLines: refLines, errors: refErrors } = validateEntityReferences(entityRefs);
  errors.push(...refErrors);

  if (typeof inputs === 'object' && !Array.isArray(inputs)) {
    const baselineStyleField = inputs.styleProse ?? inputs.visualStyle ?? inputs.styleAdjectives ?? inputs.baselineStyleDump;
    if (styleApproved && typeof baselineStyleField === 'string' && baselineStyleField.trim()) {
      errors.push({
        code: 'image_over_text_violation',
        block: 'INPUTS',
        field: 'inputs.styleProse',
        match: baselineStyleField.trim(),
        message: 'Baseline style prose dump is rejected once an approved Style Sheet is attached (Image Over Text)',
      });
    }

    const baselineAppearanceField = inputs.baseAppearance ?? inputs.appearanceDump;
    if (typeof baselineAppearanceField === 'string' && baselineAppearanceField.trim() && refLines.length > 0) {
      errors.push({
        code: 'image_over_text_violation',
        block: 'INPUTS',
        field: 'inputs.baseAppearance',
        match: baselineAppearanceField.trim(),
        message: 'Baseline appearance descriptor dump is rejected when entity visual references are bound (Image Over Text)',
      });
    }
  }

  if (typeof shotProse === 'string' && shotProse.trim()) {
    const proseFindings = inspectImageOverTextProse(shotProse, { styleSheetApproved: styleApproved });
    for (const finding of proseFindings) {
      errors.push({
        code: 'image_over_text_violation',
        block: 'INPUTS',
        field: 'shotProse',
        match: finding.match,
        message: finding.kind === 'style_dump'
          ? `Shot prose contains baseline style dump ("${finding.match}") after approved Style Sheet`
          : `Shot prose contains baseline appearance descriptor dump ("${finding.match}"); keep only active story-moment directing prose`,
      });
    }
  }

  const lines = [];
  if (typeof inputs === 'string') {
    lines.push(inputs.trim());
  } else if (typeof inputs === 'object' && !Array.isArray(inputs)) {
    const reserved = new Set([
      'dialogue',
      'verbatimDialogue',
      'dialogueLines',
      'styleSheetApproved',
      'hasApprovedStyleSheet',
      'styleSheet',
      'styleProse',
      'visualStyle',
      'styleAdjectives',
      'baselineStyleDump',
      'baseAppearance',
      'appearanceDump',
    ]);
    if (styleApproved) {
      lines.push('Style Sheet: approved visual reference bound (last slot)');
    }
    for (const [k, v] of Object.entries(inputs)) {
      if (reserved.has(k) || v === undefined || v === null) continue;
      lines.push(`${k}: ${Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : String(v)}`);
    }
  }

  if (refLines.length > 0) {
    lines.push('Entity References:');
    lines.push(...refLines);
  }
  if (typeof shotProse === 'string' && shotProse.trim()) {
    lines.push(`Shot Directing: ${shotProse.trim()}`);
  }
  if (preservedDialogue.length > 0) {
    lines.push('Verbatim Dialogue:');
    for (const line of preservedDialogue) {
      lines.push(line);
    }
  }

  return {
    blockText: lines.join('\n'),
    preservedDialogue,
    errors,
  };
}

function scanSafetyGate(assembledText) {
  const errors = [];
  const renderMatches = [...assembledText.matchAll(new RegExp(BANNED_RENDER_TOKEN_RE.source, 'gi'))];
  if (renderMatches.length > 0) {
    errors.push({
      code: 'banned_prompt_token',
      field: 'compiledText',
      match: renderMatches[0][0],
      message: `Banned token "${renderMatches[0][0]}" detected in compiled prompt (render/rendering/renderer are forbidden)`,
    });
  }

  const idMatches = [...assembledText.matchAll(new RegExp(LEAKED_INTERNAL_ID_RE.source, 'gi'))];
  if (idMatches.length > 0) {
    errors.push({
      code: 'raw_id_leak',
      field: 'compiledText',
      match: idMatches[0][0],
      message: `Leaked internal ID "${idMatches[0][0]}" detected in compiled prompt`,
    });
  }

  return errors;
}

/**
 * Compiles the deterministic 5-block prompt economy package and enforces
 * 4-layer roles, D12 job-scoped tools, Image-Over-Text delineation,
 * Smart Baseline Reuse, and deterministic regex safety gates.
 * @param {{
 *   role: string | { layer?: string, role?: string, name?: string, description?: string },
 *   contract: string | Record<string, unknown>,
 *   boundary: string | string[] | Record<string, unknown>,
 *   inputs: string | Record<string, unknown>,
 *   output: string | Record<string, unknown>,
 *   shotProse?: string,
 *   entityRefs?: Array<Record<string, unknown>>,
 *   softTokenWarn?: number
 * }} params
 */
export function compilePromptEconomy(params = {}) {
  const {
    role,
    contract,
    boundary,
    inputs,
    output,
    shotProse = '',
    entityRefs = [],
    softTokenWarn = DEFAULT_SOFT_TOKEN_WARN,
  } = params ?? {};

  const errors = [];
  const warnings = [];

  const roleResult = validateAndFormatRole(role);
  const contractResult = validateAndFormatContract(contract);
  const boundaryResult = formatSimpleBlock('BOUNDARY', boundary);
  const inputsResult = validateAndFormatInputs(inputs, shotProse, entityRefs);
  const outputResult = formatSimpleBlock('OUTPUT', output);

  errors.push(
    ...roleResult.errors,
    ...contractResult.errors,
    ...boundaryResult.errors,
    ...inputsResult.errors,
    ...outputResult.errors,
  );

  const blocks = {
    ROLE: roleResult.blockText,
    CONTRACT: contractResult.blockText,
    BOUNDARY: boundaryResult.blockText,
    INPUTS: inputsResult.blockText,
    OUTPUT: outputResult.blockText,
  };

  const assembled = BLOCK_ORDER
    .map((name) => `[${name}]\n${blocks[name]}`)
    .join('\n\n');

  errors.push(...scanSafetyGate(assembled));

  const warnThreshold =
    Number.isFinite(softTokenWarn) && softTokenWarn > 0
      ? softTokenWarn
      : DEFAULT_SOFT_TOKEN_WARN;
  const estimatedTokens = Math.ceil(assembled.length / 4);
  const exceedsSoftWarn = estimatedTokens > warnThreshold;

  if (exceedsSoftWarn) {
    warnings.push({
      code: 'soft_token_warn',
      blocking: false,
      estimatedTokens,
      softTokenWarn: warnThreshold,
      message: `Compiled prompt estimate (${estimatedTokens} tokens) exceeds softTokenWarn (${warnThreshold})`,
    });
  }

  const ok = errors.length === 0;
  return {
    ok,
    valid: ok,
    role: roleResult.roleLayer,
    blockOrder: [...BLOCK_ORDER],
    blocks,
    compiledText: ok ? assembled : null,
    preservedDialogue: inputsResult.preservedDialogue,
    tokenEstimate: {
      chars: assembled.length,
      estimatedTokens,
      softTokenWarn: warnThreshold,
      exceedsSoftWarn,
    },
    warnings,
    errors,
  };
}
