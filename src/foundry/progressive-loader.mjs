import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  canonicalizeJcs,
  validateContract,
} from '@morpheus/contracts';
import { compilePromptEconomy } from '../prompt-economy/compiler.mjs';
import {
  CONFLICT_ALERT_CONTRACT,
  detectPromptAndWardrobeConflicts,
} from '../prompt-economy/conflict-alerts.mjs';
import {
  buildContractFragment,
  buildPromptTemplateContract,
  buildSkillBindingContract,
  buildSkillReleaseContract,
  buildSkillsCatalogContract,
} from './contracts-fragment.mjs';
import {
  PARTICIPATION_PROFILES,
  lintPlaybookCatalog,
} from './lexicon-linter.mjs';

export const PROGRESSIVE_LAYERS = Object.freeze([
  'entry',
  'task',
  'contract',
  'deep_context',
  'recovery',
]);

export const PARTICIPATION_POLICIES = Object.freeze({
  hands_on: Object.freeze({
    mode: 'hands_on',
    userBehavior: 'Directs and edits each important creative choice.',
    seatBehavior: 'Prepares concrete alternatives and keeps current cards and impacts visible.',
    checkpoints: 'User-selected creative checkpoints; direct edits preserved.',
    expandsSpendAuthorization: false,
    overridesNoGenerationInstruction: false,
    silenceIsPermission: false,
  }),
  collaborate: Object.freeze({
    mode: 'collaborate',
    userBehavior: 'Gives direction and responds on major choices.',
    seatBehavior: 'Develops details, offers useful choices, executes reversible scoped work.',
    checkpoints: 'Outcome, interpretation, and quality choices that matter.',
    expandsSpendAuthorization: false,
    overridesNoGenerationInstruction: false,
    silenceIsPermission: false,
  }),
  delegate: Object.freeze({
    mode: 'delegate',
    userBehavior: 'Requests end-to-end delivery within the brief.',
    seatBehavior: 'Infers details and continues toward the deliverable with concise updates.',
    checkpoints: 'Only unresolved owner decisions, agreed review points, and authorization limits.',
    expandsSpendAuthorization: false,
    overridesNoGenerationInstruction: false,
    silenceIsPermission: false,
  }),
});

const DEFAULT_CATALOG_PATH = fileURLToPath(new URL('../../catalog/playbooks.json', import.meta.url));
const DEFAULT_PLAYBOOKS_DIR = fileURLToPath(new URL('../../catalog/playbooks', import.meta.url));

function normalizeLineEndings(text) {
  // Git autocrlf checkouts on Windows rewrite LF to CRLF; a release digest
  // pins content, not the host's newline convention.
  return String(text ?? '').replace(/\r\n?/g, '\n');
}

/**
 * Computes a deterministic SHA-256 release digest for a skill/playbook entry
 * and its markdown body using RFC 8785 JCS canonicalization from `@morpheus/contracts`.
 * @param {Record<string, unknown>} entry
 * @param {string} markdownBody
 * @returns {string}
 */
export function computeSkillReleaseDigest(entry, markdownBody, options = {}) {
  const canonicalBody = normalizeLineEndings(markdownBody);
  const encodedBody = options.newline === 'crlf' ? canonicalBody.replace(/\n/g, '\r\n') : canonicalBody;
  const markdownSha256 = crypto
    .createHash('sha256')
    .update(encodedBody, 'utf8')
    .digest('hex');

  const { releaseDigest: ignoredDigest, archivedReleases: ignoredArchives, ...metadata } = entry;
  return crypto.createHash('sha256').update(canonicalizeJcs({
    metadata,
    markdownSha256,
  }), 'utf8').digest('hex');
}

/**
 * Verifies a recorded release digest against content independent of the
 * checkout's newline convention. Releases up to 1.0.1 were pinned over the
 * CRLF encoding of the same canonical body; those pins stay valid (they still
 * bind exact content) and are reported as `legacy_crlf`.
 * @returns {{ valid: boolean, encoding: 'lf' | 'legacy_crlf' | null, expected: string }}
 */
export function verifySkillReleaseDigest(entry, markdownBody) {
  const lf = computeSkillReleaseDigest(entry, markdownBody);
  if (entry.releaseDigest === lf) return { valid: true, encoding: 'lf', expected: lf };
  const crlf = computeSkillReleaseDigest(entry, markdownBody, { newline: 'crlf' });
  if (entry.releaseDigest === crlf) return { valid: true, encoding: 'legacy_crlf', expected: crlf };
  return { valid: false, encoding: null, expected: lf };
}

function normalizeParticipationMode(mode) {
  const normalized = typeof mode === 'string' ? mode.trim().toLowerCase() : 'collaborate';
  if (!PARTICIPATION_PROFILES.includes(normalized)) {
    throw new Error(`Invalid participation profile "${String(mode)}"; expected ${PARTICIPATION_PROFILES.join(' | ')}`);
  }
  return normalized;
}

/**
 * Switches the participation profile mid-run at a safe boundary without resetting
 * attempts, discarding progress, or expanding spend authorization.
 *
 * @param {{
 *   projectId: string,
 *   runId: string,
 *   currentMode?: string,
 *   nextMode: string,
 *   policyRevision?: number,
 *   currentAttempt?: number,
 *   safeBoundary?: string
 * }} params
 */
export function switchParticipationProfile(params) {
  if (!params || typeof params !== 'object') {
    throw new Error('switchParticipationProfile requires an options object');
  }
  const nextMode = normalizeParticipationMode(params.nextMode);
  const contractPayload = {
    contract: 'runtime.participation/1',
    projectId: params.projectId,
    runId: params.runId,
    mode: nextMode,
  };
  const validation = validateContract('runtime.participation/1', contractPayload);
  if (!validation.valid) {
    throw new Error(`Invalid runtime.participation/1 payload: ${validation.errors.map((e) => e.message).join('; ')}`);
  }

  return {
    ...contractPayload,
    previousMode: params.currentMode ?? null,
    policyRevision: Number(params.policyRevision ?? 1) + 1,
    effectiveAtSafeBoundary: params.safeBoundary ?? 'next_step_transition',
    preservedAttempt: Number(params.currentAttempt ?? 1),
    expandsSpendAuthorization: false,
    policy: PARTICIPATION_POLICIES[nextMode],
  };
}

/**
 * Creates a fail-closed progressive skill foundry registry backed by the
 * versioned playbook catalog, `@morpheus/contracts`, 5-block Prompt Economy
 * compiler, and gentle `whereToFix`/`howToFix` conflict alerts.
 *
 * @param {{
 *   catalogPath?: string,
 *   playbooksDir?: string,
 *   catalog?: { catalogVersion: string, entries: Array<Record<string, unknown>> },
 *   markdownBySkillId?: Record<string, string>,
 *   verifyDigests?: boolean
 * }} [options]
 */
export function createFoundryRegistry(options = {}) {
  const catalogPath = options.catalogPath ?? DEFAULT_CATALOG_PATH;
  const playbooksDir = options.playbooksDir ?? DEFAULT_PLAYBOOKS_DIR;
  const catalog = options.catalog ?? JSON.parse(fs.readFileSync(catalogPath, 'utf8'));

  const markdownBySkillId = { ...(options.markdownBySkillId ?? {}) };
  for (const entry of catalog.entries ?? []) {
    if (markdownBySkillId[entry.skillId] !== undefined) continue;
    const relPath = entry.path ?? `${entry.skillId.replace(/^storyhouse\//, '')}.md`;
    const candidate = path.isAbsolute(relPath)
      ? relPath
      : path.resolve(path.dirname(catalogPath), relPath);
    const fallback = path.resolve(playbooksDir, path.basename(relPath));
    const fileToRead = fs.existsSync(candidate) ? candidate : fallback;
    if (!fs.existsSync(fileToRead)) {
      throw new Error(`Missing playbook markdown file for "${entry.skillId}": ${fileToRead}`);
    }
    markdownBySkillId[entry.skillId] = normalizeLineEndings(fs.readFileSync(fileToRead, 'utf8'));
  }

  if (options.verifyDigests !== false) {
    for (const entry of catalog.entries ?? []) {
      const verdict = verifySkillReleaseDigest(entry, markdownBySkillId[entry.skillId]);
      if (!verdict.valid) {
        throw new Error(
          `Release digest mismatch for "${entry.skillId}" (expected ${verdict.expected}, got ${entry.releaseDigest})`,
        );
      }
    }
  }

  const lintResult = lintPlaybookCatalog(catalog, markdownBySkillId);
  if (!lintResult.valid) {
    const summary = lintResult.errors.map((e) => `${e.skillId || 'catalog'}.${e.field}: ${e.message}`).join('; ');
    throw new Error(`Skill foundry lexicon lint failed: ${summary}`);
  }

  // Validate top-level and per-entry contract projections against @morpheus/contracts
  const catalogContract = buildSkillsCatalogContract(catalog);
  const bySkillId = new Map();
  const aliasMap = new Map();

  for (const entry of catalog.entries ?? []) {
    buildSkillReleaseContract(entry);
    buildPromptTemplateContract(entry);
    buildSkillBindingContract(entry);

    bySkillId.set(entry.skillId, entry);
    const shortName = entry.skillId.replace(/^storyhouse\//, '');
    aliasMap.set(shortName, entry.skillId);
    if (Array.isArray(entry.aliases)) {
      for (const alias of entry.aliases) {
        aliasMap.set(alias, entry.skillId);
        aliasMap.set(`storyhouse/${alias}`, entry.skillId);
      }
    }
  }

  function resolveSkillId(skillIdOrAlias) {
    if (typeof skillIdOrAlias !== 'string' || !skillIdOrAlias.trim()) {
      throw new Error('Skill identifier must be a non-empty string');
    }
    const key = skillIdOrAlias.trim();
    if (bySkillId.has(key)) return key;
    if (aliasMap.has(key)) return aliasMap.get(key);
    throw new Error(`Unknown skill or playbook "${skillIdOrAlias}"`);
  }

  function getEntry(skillIdOrAlias, pinnedVersion) {
    const skillId = resolveSkillId(skillIdOrAlias);
    const entry = bySkillId.get(skillId);
    if (pinnedVersion && entry.version !== pinnedVersion) {
      const archived = Array.isArray(entry.archivedReleases)
        ? entry.archivedReleases.find((r) => r.version === pinnedVersion)
        : null;
      if (archived) {
        return { ...entry, ...archived, resumedFromPin: true };
      }
      throw new Error(
        `Requested pinned version "${pinnedVersion}" for "${skillId}" is unavailable (active: "${entry.version}")`,
      );
    }
    return entry;
  }

  /**
   * Layer 1 (Entry): tiny orientation, run status, participation policy, and
   * compact catalog descriptions without flooding context with playbook bodies.
   */
  function discoverEntry(params = {}) {
    const mode = normalizeParticipationMode(params.participationProfile ?? 'collaborate');
    const roleFilter = params.role ? String(params.role).trim().toLowerCase() : null;
    const mediumFilter = params.medium ? String(params.medium).trim().toLowerCase() : null;

    let filtered = [...bySkillId.values()];
    if (roleFilter) {
      filtered = filtered.filter((e) => e.role === roleFilter);
    }
    if (mediumFilter) {
      filtered = filtered.filter((e) => !Array.isArray(e.mediums) || e.mediums.includes(mediumFilter));
    }

    const offset = Math.max(0, Number(params.cursor ?? 0) || 0);
    const limit = Math.max(1, Number(params.limit ?? filtered.length) || filtered.length);
    const slice = filtered.slice(offset, offset + limit);
    const remainingItems = Math.max(0, filtered.length - (offset + slice.length));

    return {
      layer: 'entry',
      catalogVersion: catalog.catalogVersion,
      orientation: 'Morpheus Wire progressive skill foundry: discover compact catalog -> load one task playbook -> bind generated contract fragments -> fetch bounded deep context only if needed.',
      projectId: params.projectId ?? null,
      runStatus: params.runStatus ?? 'ready',
      participationPolicy: PARTICIPATION_POLICIES[mode],
      totalItems: filtered.length,
      returnedCount: slice.length,
      remainingItems,
      truncated: remainingItems > 0,
      continuationHandle: remainingItems > 0 ? `entry:offset:${offset + slice.length}` : null,
      items: slice.map((e) => ({
        skillId: e.skillId,
        version: e.version,
        releaseDigest: e.releaseDigest,
        role: e.role,
        lifecycleState: e.lifecycleState,
        purpose: e.purpose,
        mediums: [...(e.mediums ?? [])],
        next: e.next,
      })),
    };
  }

  /**
   * Layer 2 (Task): loads the single relevant playbook body, prerequisites,
   * participation checkpoint rules, and version-pinned release receipt.
   */
  function loadTask(skillIdOrAlias, params = {}) {
    const mode = normalizeParticipationMode(params.participationProfile ?? 'collaborate');
    const entry = getEntry(skillIdOrAlias, params.pinnedVersion);
    const releaseContract = buildSkillReleaseContract(entry);
    const markdownBody = markdownBySkillId[entry.skillId];

    return {
      layer: 'task',
      projectId: params.projectId ?? null,
      runId: params.runId ?? null,
      skillId: entry.skillId,
      version: entry.version,
      releaseDigest: entry.releaseDigest,
      resumedFromPin: Boolean(entry.resumedFromPin),
      role: entry.role,
      layerRoles: [...(entry.layerRoles ?? [entry.role])],
      purpose: entry.purpose,
      prerequisites: [...(entry.prerequisites ?? [])],
      reads: entry.reads,
      produces: entry.produces,
      sceneContext: params.sceneContext ?? null,
      participationPolicy: PARTICIPATION_POLICIES[mode],
      profileCheckpointRule: entry.participationProfiles[mode].checkpointRule,
      next: entry.next,
      releaseContract,
      playbookMarkdown: markdownBody,
    };
  }

  /**
   * Layer 3 (Contract): generates exact `worker_input` schemas, writable facets,
   * D12 job-scoped tools, `skills.binding/1`, and `skills.prompt_template/1`
   * directly from `@morpheus/contracts`.
   */
  function loadContract(skillIdOrAlias, params = {}) {
    const entry = getEntry(skillIdOrAlias, params.pinnedVersion);
    const targetContracts = Array.isArray(params.contractIds) && params.contractIds.length > 0
      ? params.contractIds
      : entry.compatibleContracts;

    for (const cid of targetContracts) {
      if (!entry.compatibleContracts.includes(cid)) {
        throw new Error(`Contract "${cid}" is not bound to skill "${entry.skillId}"`);
      }
    }

    const contractFragments = targetContracts.map((cid) =>
      buildContractFragment(cid, { audience: params.audience }),
    );
    const bindingContract = buildSkillBindingContract(entry, {
      applicableOperation: params.operation,
    });
    const promptTemplateContract = buildPromptTemplateContract(entry);

    return {
      layer: 'contract',
      skillId: entry.skillId,
      version: entry.version,
      releaseDigest: entry.releaseDigest,
      role: entry.role,
      d12Tools: entry.d12Tools.map((t) => ({ ...t })),
      ownedFacets: [...(entry.ownedFacets ?? [])],
      boundaryRules: [...(entry.boundaryRules ?? [])],
      readBudget: entry.readBudget ?? null,
      writeBudget: entry.writeBudget ?? null,
      bindingContract,
      promptTemplateContract,
      contractFragments,
    };
  }

  /**
   * Layer 4 (Deep Context): bounded handle retrieval with explicit truncation,
   * remaining counts, continuation handles, and provisional vs authored status.
   */
  function loadDeepContext(skillIdOrAlias, params = {}) {
    const entry = getEntry(skillIdOrAlias, params.pinnedVersion);
    const allowedHandles = new Set(entry.deepContextHandles ?? []);
    const requestedHandles = Array.isArray(params.handles) && params.handles.length > 0
      ? params.handles
      : [...allowedHandles];

    for (const h of requestedHandles) {
      if (allowedHandles.size > 0 && !allowedHandles.has(h)) {
        throw new Error(`Deep context handle "${h}" is outside scope for "${entry.skillId}"`);
      }
    }

    const offset = Math.max(0, Number(params.cursor ?? 0) || 0);
    const maxItems = Math.max(1, Number(params.maxItems ?? 2) || 2);
    const slice = requestedHandles.slice(offset, offset + maxItems);
    const remainingItems = Math.max(0, requestedHandles.length - (offset + slice.length));
    const availableContext = params.availableContext ?? {};

    const records = slice.map((handle) => {
      const value = availableContext[handle];
      const provenance = value?.provenance ?? (handle.includes('provisional') ? 'provisional' : 'authored');
      return {
        handle,
        provenance,
        data: value?.data ?? value ?? null,
      };
    });

    return {
      layer: 'deep_context',
      skillId: entry.skillId,
      version: entry.version,
      requestedHandles: slice,
      returnedCount: records.length,
      remainingItems,
      truncated: remainingItems > 0,
      continuationHandle: remainingItems > 0 ? `${entry.skillId}:deep:offset:${offset + slice.length}` : null,
      records,
    };
  }

  /**
   * Layer 5 (Recovery): attaches exact failed handoff, prior attempt receipt,
   * validated gentle `contract.conflict_alert/1` records (`whereToFix`/`howToFix`),
   * and smallest repair procedure.
   */
  function loadRecovery(skillIdOrAlias, params = {}) {
    const entry = getEntry(skillIdOrAlias, params.pinnedVersion);
    const detectedAlerts = params.cardInspectionInput
      ? detectPromptAndWardrobeConflicts(params.cardInspectionInput)
      : [];

    const providedAlerts = Array.isArray(params.conflictAlerts) ? params.conflictAlerts : [];
    const allAlerts = [...providedAlerts, ...detectedAlerts];

    for (const alert of allAlerts) {
      if (alert.contract !== CONFLICT_ALERT_CONTRACT || alert.blocking !== false) {
        throw new Error(`Recovery alerts must conform to gentle ${CONFLICT_ALERT_CONTRACT}`);
      }
      if (!alert.whereToFix?.primaryCardId || !alert.whereToFix?.primaryFacet || !alert.howToFix) {
        throw new Error('Recovery conflict alert missing mandatory whereToFix or howToFix fields');
      }
    }

    return {
      layer: 'recovery',
      skillId: entry.skillId,
      version: entry.version,
      role: entry.role,
      repairSummary: entry.repairSummary,
      failedHandoff: params.failedHandoff ?? null,
      priorAttempt: params.priorAttempt ?? null,
      contractErrors: [...(params.contractErrors ?? [])],
      conflictAlerts: allAlerts,
      nextAction: allAlerts.length > 0
        ? `Apply suggestedPatches on ${allAlerts[0].whereToFix.primaryCardId}.${allAlerts[0].whereToFix.primaryFacet}: ${allAlerts[0].howToFix}`
        : entry.repairSummary,
    };
  }

  /**
   * Compiles a 5-block Prompt Economy prompt (`ROLE`, `CONTRACT`, `BOUNDARY`,
   * `INPUTS`, `OUTPUT`) for the requested skill/playbook using `compilePromptEconomy`
   * and optional conflict detection.
   */
  function compilePlaybookPrompt(skillIdOrAlias, runtimeParams = {}) {
    const entry = getEntry(skillIdOrAlias, runtimeParams.pinnedVersion);
    const mode = normalizeParticipationMode(runtimeParams.participationProfile ?? 'collaborate');
    const primaryContractId = runtimeParams.contractId ?? entry.compatibleContracts[0];

    const compiled = compilePromptEconomy({
      role: {
        layer: entry.role,
        description: `${entry.purpose} (${mode} profile: ${entry.participationProfiles[mode].checkpointRule})`,
      },
      contract: {
        contractId: primaryContractId,
        objective: runtimeParams.objective ?? entry.purpose,
        tools: entry.d12Tools,
      },
      boundary: [
        ...(entry.boundaryRules ?? []),
        ...(Array.isArray(runtimeParams.extraBoundary) ? runtimeParams.extraBoundary : []),
      ],
      inputs: runtimeParams.inputs ?? {
        styleSheetApproved: true,
        participationMode: mode,
      },
      output: runtimeParams.output ?? entry.outputInstruction,
      shotProse: runtimeParams.shotProse ?? '',
      entityRefs: runtimeParams.entityRefs ?? [],
      softTokenWarn: runtimeParams.softTokenWarn,
    });

    const conflictAlerts = runtimeParams.cardInspectionInput
      ? detectPromptAndWardrobeConflicts(runtimeParams.cardInspectionInput)
      : [];

    return {
      ...compiled,
      skillId: entry.skillId,
      version: entry.version,
      releaseDigest: entry.releaseDigest,
      participationMode: mode,
      conflictAlerts,
    };
  }

  return {
    catalogVersion: catalog.catalogVersion,
    catalogContract,
    lintResult,
    listPlaybooks: () => [...bySkillId.values()],
    resolveSkillId,
    getPlaybook: (id, pinnedVersion) => getEntry(id, pinnedVersion),
    discoverEntry,
    loadTask,
    loadContract,
    loadDeepContext,
    loadRecovery,
    compilePlaybookPrompt,
  };
}
