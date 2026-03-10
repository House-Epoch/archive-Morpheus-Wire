/**
 * Discover Pipeline — Text Normalization → Entity Roster
 * ========================================================
 * The first pass over raw source text. Discovers:
 *   1. A cleaned/normalized script (spelling fixes, quote normalization)
 *   2. An entity roster discovered from the text vocabulary
 *   3. A merge blocklist (LLM-verified) that prevents false dedup merges
 *
 * Pipeline:
 *   lint (free) → verify (LLM, ~$0.005) → apply fixes → re-lint clean
 *   → extract entity roster from vocabulary → save all artifacts
 *
 * The entity roster becomes the BASE for downstream phases (Resolve, Enrich).
 */

import { readFileSync, writeFileSync, mkdirSync } from 'fs';
import { resolve, basename, extname } from 'path';
import { lintScript, applyAutoFixes, formatLintReport } from './script-linter.js';
import type { LintReport, VocabularyProfile } from './script-linter.js';
import { verifyLintSuggestions, formatVerificationReport } from './lint-verifier.js';
import type { VerifiedLintReport } from './lint-verifier.js';
import { findOccurrences } from '../extraction/context-grabber.js';
import {
  TITLE_PREFIX_REGEX,
  ACTION_VERB_REGEX,
  LOCATION_KEYWORD_REGEX,
  LOCATION_PREP_REGEX,
  FACTION_KEYWORD_REGEX,
} from '../patterns.js';

// ─── File Reading ─────────────────────────────────────────

/**
 * Read source text from a file. Supports .txt, .md, and .pdf.
 * PDF files are extracted to plain text via pdf-parse.
 */
async function readSourceText(filePath: string): Promise<string> {
  const ext = extname(filePath).toLowerCase();
  if (ext === '.pdf') {
    const pdfParse = (await import('pdf-parse')).default;
    const buffer = readFileSync(filePath);
    const data = await pdfParse(buffer);
    return data.text;
  }
  return readFileSync(filePath, 'utf-8');
}

// ─── Types ─────────────────────────────────────────────────

export interface EntityCandidate {
  name: string;
  mentionCount: number;
  confidence: number;       // how confident we are this is a real entity
  type: 'character' | 'location' | 'faction' | 'prop' | 'unknown';
  evidence: string;         // why we think this is an entity
}

/** @deprecated Use DiscoverResult instead */
export type WashResult = DiscoverResult;

export interface DiscoverResult {
  /** Path to the cleaned script file */
  cleanScriptPath: string;
  /** The cleaned script text */
  cleanText: string;
  /** Entity roster discovered from vocabulary */
  roster: EntityCandidate[];
  /** Merge blocklist for dedup */
  blockList: Array<{ termA: string; termB: string; reason: string }>;
  /** Confirmed merges for dedup */
  mergeList: Array<{ from: string; to: string; confidence: number }>;
  /** Full lint report from clean script */
  cleanLintReport: LintReport;
  /** Verification report */
  verificationReport: VerifiedLintReport;
  /** Total API tokens used */
  totalTokens: number;
  /** Estimated cost */
  estimatedCost: number;
}

// ─── Entity Type Detection ─────────────────────────────────

/** Pronoun patterns that suggest character context */
const PRONOUN_SIGNALS = /\b(?:he|she|they|his|her|their|him|them)\b/i;

/**
 * Guess entity type from the name and its surrounding context.
 * Uses centralized patterns from patterns.ts for consistency.
 */
function guessEntityType(
  name: string,
  contexts: string[]
): 'character' | 'location' | 'faction' | 'prop' | 'unknown' {
  const nameLower = name.toLowerCase();

  // Check faction signals on name itself
  if (FACTION_KEYWORD_REGEX.test(nameLower)) return 'faction';

  // Check location signals on name itself
  if (LOCATION_KEYWORD_REGEX.test(nameLower)) return 'location';

  // Check context for character signals (dialogue attribution, pronouns, action verbs)
  let charScore = 0;
  let locScore = 0;
  for (const ctx of contexts) {
    if (ACTION_VERB_REGEX.test(ctx)) charScore++;
    if (PRONOUN_SIGNALS.test(ctx)) charScore++;
    if (LOCATION_PREP_REGEX.test(ctx)) locScore++;
    if (LOCATION_KEYWORD_REGEX.test(ctx)) locScore++;
  }

  if (charScore > locScore && charScore >= 2) return 'character';
  if (locScore > charScore && locScore >= 2) return 'location';

  // If name has a title prefix, it's likely a character
  if (TITLE_PREFIX_REGEX.test(name)) {
    return 'character';
  }

  // If name is 1-2 words and capitalized, likely character
  const words = name.split(' ');
  if (words.length <= 2 && /^[A-Z]/.test(name) && !FACTION_KEYWORD_REGEX.test(nameLower)) {
    return 'character';
  }

  return 'unknown';
}

// ─── Roster Building ───────────────────────────────────────

/**
 * Build entity roster from the linter's vocabulary profile.
 * Uses frequency, context patterns, and name structure to identify entities.
 */
function buildRosterFromVocabulary(
  text: string,
  vocabulary: VocabularyProfile,
  minMentions = 2
): EntityCandidate[] {
  const candidates: EntityCandidate[] = [];

  for (const [_key, entry] of vocabulary.properNouns) {
    if (entry.count < minMentions) continue;

    const name = entry.canonical;

    // Skip pronouns and basic function words (keep noise — LLM sorts it later)
    if (/^(And|But|Not|Now|Just|Here|Then|Well|Could|Would|Should|Does|Did|Has|Had|His|Her|Its|Our|Your|They|Them|What|When|Where|Which|While|With|Into|From|Over|Under|Back|Down|Away|Off|Out|Still|Even|Very|Much|Too|Also|Already|Always|Never|Every|Each|Only|More|Most|Some|Many|Such|Than|Other|Another|Both|Few|Several|All|Any|After|Before|Between|Through|During|Above|Below|Along|Around|About|Against|Among|Without|Beyond|She|He|It|You|We|Let|An|Of|So|At|On|In|To|As|Or|If|No|Do|Up|Go|My|Am|Be|By|Oh|One|Two|Three|For|Who|How|Why)$/i.test(name)) {
      continue;
    }

    // Grab context windows for type detection
    const offsets = findOccurrences(text, name).slice(0, 5);
    const contexts = offsets.map(o => {
      const start = Math.max(0, o - 100);
      const end = Math.min(text.length, o + name.length + 100);
      return text.slice(start, end);
    });

    const type = guessEntityType(name, contexts);

    const confidence = Math.min(1.0,
      0.3 +
      Math.min(0.4, entry.count / 50) +
      (type !== 'unknown' ? 0.2 : 0) +
      (entry.variants.length === 1 ? 0.1 : 0)
    );

    candidates.push({
      name,
      mentionCount: entry.count,
      confidence,
      type,
      evidence: `${entry.count} mentions, ${entry.variants.length} form(s)`,
    });
  }

  return candidates.sort((a, b) => b.mentionCount - a.mentionCount);
}

// ─── Main Pipeline ─────────────────────────────────────────

/**
 * Run the full Discover pipeline:
 *   1. Lint raw script (free)
 *   2. Verify variant groups with LLM (~$0.005)
 *   3. Apply auto-fixes + verified merges → clean script
 *   4. Re-lint clean script
 *   5. Build entity roster from clean vocabulary
 *   6. CAPS-tag entity references
 */
export async function runDiscoverPipeline(
  scriptPath: string,
  outputDir: string,
  options: {
    concurrency?: number;
    minMentions?: number;
    skipVerify?: boolean;  // skip LLM verification (use free-only mode)
  } = {}
): Promise<DiscoverResult> {
  const {
    concurrency = 5,
    minMentions = 2,
    skipVerify = false,
  } = options;

  mkdirSync(outputDir, { recursive: true });
  const rawText = await readSourceText(scriptPath);
  const scriptName = basename(scriptPath).replace(/\.[^.]+$/, '');

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`DISCOVER PIPELINE: ${basename(scriptPath)}`);
  console.log(`${'═'.repeat(60)}\n`);

  // ─── Step 1: Lint raw script ───────────────────────────
  console.log('[1/6] Linting raw script...');
  const rawReport = lintScript(rawText);
  console.log(`  Vocabulary: ${rawReport.vocabulary.properNouns.size} proper nouns`);
  console.log(`  Variants: ${rawReport.vocabulary.variantGroups.length} groups`);
  console.log(`  Issues: ${rawReport.totalIssues} (${rawReport.suggestions.filter(s => s.autoFixable).length} auto-fixable)`);
  console.log();

  // ─── Step 2: LLM verification ─────────────────────────
  let verificationReport: VerifiedLintReport;
  if (!skipVerify && rawReport.vocabulary.variantGroups.length > 0) {
    console.log('[2/6] LLM verification of variant groups...');
    verificationReport = await verifyLintSuggestions(
      rawText,
      rawReport.vocabulary.variantGroups,
      concurrency
    );
    console.log(`  Confirmed merges: ${verificationReport.mergeList.length}`);
    console.log(`  Blocked merges: ${verificationReport.blockList.length}`);
    console.log(`  Needs review: ${verificationReport.reviewList.length}`);
    console.log(`  Cost: ~$${verificationReport.estimatedCost.toFixed(4)}`);
    console.log();
  } else {
    console.log('[2/6] Skipping LLM verification (--skip-verify or no variants)');
    verificationReport = {
      verified: [],
      mergeList: [],
      blockList: [],
      reviewList: [],
      totalTokens: 0,
      estimatedCost: 0,
    };
    console.log();
  }

  // ─── Step 3: Apply fixes → clean script ────────────────
  console.log('[3/6] Applying corrections...');

  // Start with auto-fixes from linter
  let { text: cleanText, applied } = applyAutoFixes(rawText, rawReport.suggestions);
  console.log(`  Auto-fixes applied: ${applied.length}`);

  // Apply verified merge corrections (replace misspelled forms with canonical)
  let verifiedFixes = 0;
  for (const merge of verificationReport.mergeList) {
    // Replace all occurrences of the incorrect form with the correct one
    const escaped = merge.from.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pattern = new RegExp(`\\b${escaped}\\b`, 'g');
    const before = cleanText;
    cleanText = cleanText.replace(pattern, merge.to);
    if (cleanText !== before) verifiedFixes++;
  }
  console.log(`  LLM-verified fixes applied: ${verifiedFixes}`);

  // Save clean script
  const cleanScriptPath = resolve(outputDir, `${scriptName}.clean.txt`);
  writeFileSync(cleanScriptPath, cleanText, 'utf-8');
  console.log(`  Clean script: ${cleanScriptPath}`);
  console.log();

  // ─── Step 4: Re-lint clean script ──────────────────────
  console.log('[4/6] Re-linting clean script...');
  const cleanReport = lintScript(cleanText);
  console.log(`  Remaining issues: ${cleanReport.totalIssues}`);
  console.log(`  Remaining variants: ${cleanReport.vocabulary.variantGroups.length}`);
  console.log();

  // ─── Step 5: Build entity roster ───────────────────────
  console.log('[5/6] Building entity roster from clean vocabulary...');
  const roster = buildRosterFromVocabulary(cleanText, cleanReport.vocabulary, minMentions);

  // Group by type
  const byType = new Map<string, EntityCandidate[]>();
  for (const c of roster) {
    if (!byType.has(c.type)) byType.set(c.type, []);
    byType.get(c.type)!.push(c);
  }

  console.log(`\n  ENTITY ROSTER (${roster.length} candidates):`);
  for (const [type, entities] of byType) {
    console.log(`  ┌─ ${type.toUpperCase()} (${entities.length})`);
    for (const e of entities.slice(0, 15)) {
      const conf = (e.confidence * 100).toFixed(0);
      console.log(`  │  ${e.name.padEnd(30)} ${e.mentionCount.toString().padStart(4)}x  conf=${conf}%`);
    }
    if (entities.length > 15) {
      console.log(`  │  ... and ${entities.length - 15} more`);
    }
    console.log(`  └─`);
  }

  // ─── Step 6: CAPS-tag entities in clean script ──────────
  // Replace confirmed entity names with UPPER CASE versions.
  // This makes entity references machine-distinguishable from:
  //   - Regular adjectives: "Lyran fleet" stays lowercase
  //   - Possessives: "LYRON's ship" → entity LYRON + possessive
  //   - Pronouns: "she" stays lowercase → resolve to nearest CAPS entity
  console.log('[6/6] CAPS-tagging entity references...');

  // Use roster entries with confidence > 0.5 and mention count >= 3
  // Sort by name length descending to avoid partial replacements
  // (e.g., replace "Dr. Watanabe" before "Watanabe")
  const capsEntities = roster
    .filter(e => e.confidence >= 0.5 && e.mentionCount >= 3)
    .sort((a, b) => b.name.length - a.name.length);

  let taggedText = cleanText;
  let capsCount = 0;

  for (const entity of capsEntities) {
    const name = entity.name;
    const upper = name.toUpperCase();

    // Skip if name is already all-caps or too short
    if (name === upper || name.length < 2) continue;

    // Use word boundary matching to avoid partial word replacements
    // Match exact case of the canonical form only
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pattern = new RegExp(`(?<![A-Z])\\b${escaped}\\b(?!'s\\b[A-Z])`, 'g');

    const before = taggedText;
    taggedText = taggedText.replace(pattern, upper);
    if (taggedText !== before) capsCount++;
  }

  const taggedScriptPath = resolve(outputDir, `${scriptName}.tagged.txt`);
  writeFileSync(taggedScriptPath, taggedText, 'utf-8');
  console.log(`  Tagged ${capsCount} entity names → CAPS`);
  console.log(`  Tagged script: ${taggedScriptPath}`);
  console.log();

  // Save roster
  const rosterPath = resolve(outputDir, `${scriptName}.roster.json`);
  writeFileSync(rosterPath, JSON.stringify({
    roster,
    blockList: verificationReport.blockList,
    mergeList: verificationReport.mergeList,
    stats: {
      totalCandidates: roster.length,
      byType: Object.fromEntries(
        Array.from(byType.entries()).map(([k, v]) => [k, v.length])
      ),
      totalTokens: verificationReport.totalTokens,
      estimatedCost: verificationReport.estimatedCost,
    },
  }, null, 2));
  console.log(`\n  Roster saved: ${rosterPath}`);

  // Save verification report
  const verifyPath = resolve(outputDir, `${scriptName}.verification.json`);
  writeFileSync(verifyPath, JSON.stringify({
    mergeList: verificationReport.mergeList,
    blockList: verificationReport.blockList,
    reviewList: verificationReport.reviewList,
    verified: verificationReport.verified.map(v => ({
      termA: v.termA,
      termB: v.termB,
      verdict: v.verdict,
      confidence: v.confidence,
      reasoning: v.reasoning,
      canonicalForm: v.canonicalForm,
    })),
  }, null, 2));

  console.log(`\n${'═'.repeat(60)}`);
  console.log(`DISCOVER COMPLETE`);
  console.log(`  Clean script:  ${cleanScriptPath}`);
  console.log(`  Tagged script: ${taggedScriptPath}`);
  console.log(`  Entity roster: ${rosterPath}`);
  console.log(`  Verification:  ${verifyPath}`);
  console.log(`  API cost: ~$${verificationReport.estimatedCost.toFixed(4)}`);
  console.log(`${'═'.repeat(60)}\n`);

  return {
    cleanScriptPath,
    cleanText,
    roster,
    blockList: verificationReport.blockList,
    mergeList: verificationReport.mergeList,
    cleanLintReport: cleanReport,
    verificationReport,
    totalTokens: verificationReport.totalTokens,
    estimatedCost: verificationReport.estimatedCost,
  };
}
