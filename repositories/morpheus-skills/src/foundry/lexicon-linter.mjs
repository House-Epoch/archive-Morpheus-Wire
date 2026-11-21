import {
  CONTRACT_BY_ID,
  ModelRegistry,
  ALLOWED_MODEL_IDS,
  RETIRED_PROVIDERS,
  validatePromptTextClean,
} from '@morpheus/contracts';
import {
  ALLOWED_ROLES,
  BANNED_RENDER_TOKEN_RE,
  LEAKED_INTERNAL_ID_RE,
} from '../prompt-economy/compiler.mjs';

export const PARTICIPATION_PROFILES = Object.freeze([
  'hands_on',
  'collaborate',
  'delegate',
]);

export const FOUNDRY_LIFECYCLE_STATES = Object.freeze([
  'draft',
  'contract-linked',
  'fixture-tested',
  'external-seat-qualified',
  'released',
  'superseded',
  'retired',
]);

export const MEDIUM_NAMES = Object.freeze([
  'comic_book',
  'storyboard',
  'film_cut',
  'trailer',
  'music_video',
  'animated_flipbook',
]);

const GENERIC_AGENT_TERM_RE =
  /\b(?:role\s*:\s*(?:the\s+)?agent|you\s+are\s+(?:an?|the)\s+(?:ai\s+)?agent|act\s+as\s+(?:an?|the)\s+(?:generic\s+)?agent|generic\s+agent|the\s+agent)\b/i;

const FORBIDDEN_UNSCOPED_TOOL_RE =
  /^(?:raw_sql|sql\.|pg\.|db\.raw|postgres\.|higgsfield\.dispatch|provider\.dispatch|unleased_provider)/i;

const TOK_MW_WALLET = ['morpheus', 'wallet'].join('_');
const TOK_ST_WALLETS = ['studio', 'wallets'].join('_');
const FORBIDDEN_WALLET_BUDGET_RE = new RegExp(
  `\\b(?:${TOK_MW_WALLET}|credit_budget|projected_credits|credit_ledger|${TOK_ST_WALLETS}|wallet_balance|billing_ceiling)\\b`,
  'i',
);

const RETIRED_MODEL_RE =
  /\b(?:nano_banana_v1|zimage|replicate_nano|seedance_v1)\b/i;

const SNAKE_CASE_FACET_RE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$/;

const CONTRACT_NAMESPACE_REF_RE = /\b(?:story|media|spatial|studio|runtime|skills|contract)\.[a-z0-9_]+\/\d+\b/g;
const TOOL_NAME_REF_RE = /\b(?:story|media|spatial|studio|runtime|skills|audio|review|room|session|connections|participation|context)\.[a-z0-9_.]+\b/g;

function scanTextForLexiconViolations(text, fieldPath, issues, options = {}) {
  if (typeof text !== 'string' || !text.trim()) return;

  const checkText = options.allowContractAndToolRefs
    ? text.replace(CONTRACT_NAMESPACE_REF_RE, ' ').replace(TOOL_NAME_REF_RE, ' ')
    : text;

  const contractCheck = validatePromptTextClean(checkText);
  for (const v of contractCheck.violations) {
    issues.push({
      code: v.code,
      field: fieldPath,
      match: v.match,
      message: v.detail,
    });
  }

  // Also check compiler's broader BANNED_RENDER_TOKEN_RE / LEAKED_INTERNAL_ID_RE
  const renderMatch = checkText.match(new RegExp(BANNED_RENDER_TOKEN_RE.source, 'i'));
  if (renderMatch && !contractCheck.violations.some((v) => v.code === 'banned_prompt_token')) {
    issues.push({
      code: 'banned_prompt_token',
      field: fieldPath,
      match: renderMatch[0],
      message: `Banned token "${renderMatch[0]}" detected in ${fieldPath}`,
    });
  }

  const leakMatch = checkText.match(new RegExp(LEAKED_INTERNAL_ID_RE.source, 'i'));
  if (leakMatch && !contractCheck.violations.some((v) => v.code === 'raw_id_leak')) {
    issues.push({
      code: 'raw_id_leak',
      field: fieldPath,
      match: leakMatch[0],
      message: `Leaked internal ID "${leakMatch[0]}" detected in ${fieldPath}`,
    });
  }

  const genericMatch = text.match(GENERIC_AGENT_TERM_RE);
  if (genericMatch) {
    issues.push({
      code: 'generic_agent_role_term',
      field: fieldPath,
      match: genericMatch[0],
      message: `Generic agent phrasing "${genericMatch[0]}" is forbidden in ${fieldPath}; use concierge | orchestrator | worker | engine`,
    });
  }

  for (const retired of RETIRED_PROVIDERS) {
    const rx = new RegExp(`\\b${retired}\\b`, 'i');
    const rm = text.match(rx);
    if (rm) {
      issues.push({
        code: 'retired_provider_reference',
        field: fieldPath,
        match: rm[0],
        message: `Retired provider "${rm[0]}" is forbidden in ${fieldPath}; use ${ModelRegistry.provider}`,
      });
    }
  }

  const retiredModel = text.match(RETIRED_MODEL_RE);
  if (retiredModel) {
    issues.push({
      code: 'retired_model_reference',
      field: fieldPath,
      match: retiredModel[0],
      message: `Retired model "${retiredModel[0]}" is forbidden in ${fieldPath}; allowed Higgsfield models: ${ALLOWED_MODEL_IDS.join(', ')}`,
    });
  }

  const walletMatch = text.match(FORBIDDEN_WALLET_BUDGET_RE);
  if (walletMatch) {
    issues.push({
      code: 'forbidden_wallet_or_budget_term',
      field: fieldPath,
      match: walletMatch[0],
      message: `Forbidden credit/wallet term "${walletMatch[0]}" detected in ${fieldPath} (Goal 9 is 100% BYO with zero credit tracking)`,
    });
  }
}

/**
 * Validates a single skill/playbook entry and optional markdown body against
 * Goal 9 ubiquitous lexicon, 4-layer roles, D12 tool scope, `@morpheus/contracts`
 * registry, Higgsfield ModelRegistry pins, and 3-profile participation rules.
 *
 * @param {Record<string, unknown>} skill
 * @param {{ markdownBody?: string }} [options]
 * @returns {{ valid: boolean, ok: boolean, skillId: string, errors: Array<Record<string, unknown>> }}
 */
export function lintSkillMetadata(skill, options = {}) {
  const errors = [];
  if (!skill || typeof skill !== 'object' || Array.isArray(skill)) {
    return {
      valid: false,
      ok: false,
      skillId: '',
      errors: [{ code: 'invalid_skill_entry', field: '$', message: 'Skill entry must be an object' }],
    };
  }

  const skillId = typeof skill.skillId === 'string' ? skill.skillId.trim() : '';
  if (!skillId) {
    errors.push({ code: 'missing_skill_id', field: 'skillId', message: 'skillId is required' });
  }

  const role = typeof skill.role === 'string' ? skill.role.trim().toLowerCase() : '';
  if (!ALLOWED_ROLES.includes(role)) {
    errors.push({
      code: 'invalid_role',
      field: 'role',
      match: String(skill.role ?? ''),
      message: `Role must be one of ${ALLOWED_ROLES.join(' | ')}; received "${String(skill.role ?? '')}"`,
    });
  }

  if (Array.isArray(skill.layerRoles)) {
    for (const lr of skill.layerRoles) {
      if (!ALLOWED_ROLES.includes(lr)) {
        errors.push({
          code: 'invalid_role',
          field: 'layerRoles',
          match: String(lr),
          message: `layerRoles entry "${String(lr)}" must be one of ${ALLOWED_ROLES.join(' | ')}`,
        });
      }
    }
  }

  if (skill.lifecycleState !== undefined && !FOUNDRY_LIFECYCLE_STATES.includes(skill.lifecycleState)) {
    errors.push({
      code: 'invalid_lifecycle_state',
      field: 'lifecycleState',
      match: String(skill.lifecycleState),
      message: `Invalid lifecycleState "${String(skill.lifecycleState)}"`,
    });
  }

  if (!Array.isArray(skill.compatibleContracts) || skill.compatibleContracts.length === 0) {
    errors.push({
      code: 'missing_compatible_contracts',
      field: 'compatibleContracts',
      message: 'Skill must declare at least one compatible contract from @morpheus/contracts',
    });
  } else {
    for (const contractId of skill.compatibleContracts) {
      if (!CONTRACT_BY_ID[contractId]) {
        errors.push({
          code: 'unknown_contract_ref',
          field: 'compatibleContracts',
          match: String(contractId),
          message: `Contract "${String(contractId)}" does not exist in @morpheus/contracts`,
        });
      }
    }
  }

  if (!Array.isArray(skill.d12Tools) || skill.d12Tools.length === 0) {
    errors.push({
      code: 'missing_d12_tools',
      field: 'd12Tools',
      message: 'Skill must declare D12 job-scoped tools',
    });
  } else {
    for (const tool of skill.d12Tools) {
      const name = typeof tool === 'string' ? tool.trim() : String(tool?.name ?? '').trim();
      const scope = typeof tool === 'string' ? 'job' : String(tool?.scope ?? 'job').trim().toLowerCase();
      if (!name) {
        errors.push({ code: 'invalid_d12_tools', field: 'd12Tools', message: 'D12 tool requires a name' });
        continue;
      }
      if (FORBIDDEN_UNSCOPED_TOOL_RE.test(name) || (scope !== 'job' && scope !== 'job_scoped')) {
        errors.push({
          code: 'forbidden_unscoped_tool',
          field: 'd12Tools',
          match: name,
          message: `D12 tool "${name}" (scope "${scope}") violates job-scoped access`,
        });
      }
    }
  }

  if (Array.isArray(skill.ownedFacets)) {
    for (const facet of skill.ownedFacets) {
      if (typeof facet !== 'string' || !SNAKE_CASE_FACET_RE.test(facet)) {
        errors.push({
          code: 'non_snake_case_facet',
          field: 'ownedFacets',
          match: String(facet),
          message: `Owned facet "${String(facet)}" must follow snake_case contract naming`,
        });
      }
    }
  }

  if (Array.isArray(skill.modelPins)) {
    for (const modelId of skill.modelPins) {
      if (!ALLOWED_MODEL_IDS.includes(modelId)) {
        errors.push({
          code: 'invalid_model_pin',
          field: 'modelPins',
          match: String(modelId),
          message: `Model pin "${String(modelId)}" is not in Higgsfield ModelRegistry (${ALLOWED_MODEL_IDS.join(', ')})`,
        });
      }
    }
  }

  if (!skill.participationProfiles || typeof skill.participationProfiles !== 'object') {
    errors.push({
      code: 'missing_participation_profiles',
      field: 'participationProfiles',
      message: 'Skill must declare explicit participationProfiles bindings for hands_on, collaborate, delegate',
    });
  } else {
    for (const profile of PARTICIPATION_PROFILES) {
      const cfg = skill.participationProfiles[profile];
      if (!cfg || typeof cfg !== 'object') {
        errors.push({
          code: 'missing_participation_profile',
          field: `participationProfiles.${profile}`,
          message: `Missing participation profile "${profile}" binding`,
        });
      } else {
        if (cfg.expandsSpendAuthorization === true) {
          errors.push({
            code: 'participation_widens_spend',
            field: `participationProfiles.${profile}.expandsSpendAuthorization`,
            message: `Participation profile "${profile}" must never expand spend authorization`,
          });
        }
        if (typeof cfg.checkpointRule === 'string') {
          scanTextForLexiconViolations(cfg.checkpointRule, `participationProfiles.${profile}.checkpointRule`, errors);
        }
      }
    }
    for (const key of Object.keys(skill.participationProfiles)) {
      if (!PARTICIPATION_PROFILES.includes(key)) {
        errors.push({
          code: 'unknown_participation_profile',
          field: `participationProfiles.${key}`,
          match: key,
          message: `Unknown participation profile "${key}"; allowed: ${PARTICIPATION_PROFILES.join(', ')}`,
        });
      }
    }
  }

  for (const textField of ['purpose', 'reads', 'produces', 'boundarySummary', 'outputInstruction', 'repairSummary']) {
    if (skill[textField] !== undefined) {
      scanTextForLexiconViolations(skill[textField], textField, errors);
    }
  }

  if (Array.isArray(skill.boundaryRules)) {
    skill.boundaryRules.forEach((rule, idx) => {
      scanTextForLexiconViolations(rule, `boundaryRules[${idx}]`, errors);
    });
  }

  if (typeof options.markdownBody === 'string') {
    scanTextForLexiconViolations(options.markdownBody, 'markdownBody', errors, {
      allowContractAndToolRefs: true,
    });
  }

  return {
    valid: errors.length === 0,
    ok: errors.length === 0,
    skillId,
    errors,
  };
}

/**
 * Lints an entire playbook catalog and its loaded markdown bodies.
 * @param {{ entries?: Array<Record<string, unknown>> }} catalog
 * @param {Record<string, string>} [markdownBySkillId]
 */
export function lintPlaybookCatalog(catalog, markdownBySkillId = {}) {
  const entries = Array.isArray(catalog?.entries) ? catalog.entries : [];
  const allErrors = [];
  const perSkill = [];
  const seenIds = new Set();

  for (const entry of entries) {
    const id = entry?.skillId ?? '';
    if (id && seenIds.has(id)) {
      allErrors.push({
        code: 'duplicate_skill_id',
        skillId: id,
        field: 'skillId',
        message: `Duplicate skillId "${id}" in catalog`,
      });
    }
    seenIds.add(id);

    const res = lintSkillMetadata(entry, {
      markdownBody: markdownBySkillId[id],
    });
    perSkill.push(res);
    for (const err of res.errors) {
      allErrors.push({ skillId: id, ...err });
    }
  }

  return {
    valid: allErrors.length === 0,
    ok: allErrors.length === 0,
    skillCount: entries.length,
    perSkill,
    errors: allErrors,
  };
}

/**
 * Convenience lint helper for arbitrary prompt/template strings.
 * @param {string} text
 * @param {string} [fieldPath='text']
 */
export function lintPromptText(text, fieldPath = 'text') {
  const errors = [];
  scanTextForLexiconViolations(text, fieldPath, errors);
  return {
    valid: errors.length === 0,
    ok: errors.length === 0,
    errors,
  };
}
