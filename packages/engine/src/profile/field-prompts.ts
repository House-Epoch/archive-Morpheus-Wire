/**
 * Field Prompts — Potential Labels (Graph Context Staging)
 * =========================================================
 * These are POTENTIAL values — what the graph patterns suggest.
 * NOT prose. NOT confirmed. Concise labels for context staging.
 *
 * Two states of knowledge:
 *   POTENTIAL — auto-generated, graph-inferred, disposable
 *   EXPOSED  — user-initialized, confirmed prose, unlimited (future)
 *
 * Two graph phases:
 *   FUZZY    — inferred from source text patterns (what we do now)
 *   CONCRETE — built from confirmed end product (future)
 *
 * Wave ordering (for batched API execution):
 *   Wave 1 — foundational fields (role, race, age, physiology, psychology)
 *   Wave 2 — derived fields (appearance, arcs) enriched by wave 1 results
 *
 * Full context stack: world_params + graph signals + story text + roster
 * No hard character cap — LLM decides appropriate length.
 * Token budget: 64-128 per field.
 */

// ─── Types ─────────────────────────────────────────────────

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

export interface FieldPromptContext {
  entityName: string;
  entityType: 'character' | 'location' | 'faction' | 'prop';
  fieldName: string;
  evidenceBlock: string;
  worldSummary: string;
  graphSignals: {
    pagerank?: number;
    community?: string;
    importance?: number;
    betweenness?: number;
  };
  temporal: {
    firstSegment?: string;
    presenceRatio?: number;
  };
  existingFields: Record<string, string>;
  relationships: Array<{ target: string; type: string; description?: string }>;
  aliases: string[];
}

// ─── Field Definitions Per Type ────────────────────────────

export interface FieldDef {
  name: string;
  /** Short question for the LLM */
  prompt: string;
  /** Format instruction */
  rubric: string;
  required: boolean;
  /** Max tokens for LLM generation */
  maxTokens: number;
  /** Min chars */
  minChars: number;
  /** Soft max chars (for cleanup only, not a hard cap) */
  maxChars: number;
  /** Execution wave: 1 = foundational, 2 = derived (needs wave 1 context) */
  wave: number;
}

/** Soft max for cleanup — no hard truncation */
const MAX_POTENTIAL = 2000;

export function getProfileFields(entityType: string): FieldDef[] {
  switch (entityType) {
    case 'character': return CHARACTER_FIELDS;
    case 'location': return LOCATION_FIELDS;
    case 'faction': return FACTION_FIELDS;
    case 'prop': return PROP_FIELDS;
    default: return [];
  }
}

/**
 * Get just the field names for a given entity type.
 * Used by template init to create empty schema rows.
 */
export function getFieldNames(entityType: string): string[] {
  return getProfileFields(entityType).map(f => f.name);
}

// ─── CHARACTER FIELDS ─────────────────────────────────────
// Wave 1: identity, race, age, physiology, psychology, skills
// Wave 2: appearance (enriched by race/age/physiology), arcs

const CHARACTER_FIELDS: FieldDef[] = [
  // ── Wave 1: Foundational ──────────────────────────────
  {
    name: 'role',
    prompt: 'Narrative role?',
    rubric: '1-3 words. e.g., Protagonist, Antagonist, Mentor',
    required: true, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'race',
    prompt: 'Race or ethnicity? Infer from context clues, setting, names, world if not explicit.',
    rubric: 'Short phrase. e.g., "Caucasian", "East Asian", "Lyran alien". Infer from world/name/context.',
    required: false, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'age',
    prompt: 'Age or life stage? Infer from role, relationships, dialogue style if not stated.',
    rubric: 'Short phrase. e.g., "late 20s", "elderly", "teen". Infer from context.',
    required: false, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'physiology',
    prompt: 'Build, height, physical traits? Infer from actions, species, role if not described.',
    rubric: 'Descriptive phrase. e.g., "tall, athletic build with broad shoulders and calloused hands"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'personality',
    prompt: 'Core personality traits? Infer from dialogue, actions, relationships.',
    rubric: 'Comma-separated traits with brief context. e.g., "stoic, loyal, guilt-ridden, protective of those he considers family"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'motivations',
    prompt: 'What drives them? Infer from actions, relationships, arc.',
    rubric: 'Short goals with context. e.g., "fight injustice rooted in childhood trauma, protect family at any cost"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'fears',
    prompt: 'What do they fear? Infer from vulnerabilities, reactions, flaws.',
    rubric: 'Fears with context. e.g., "losing loved ones, repeating past failures, being powerless"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'flaws',
    prompt: 'Key character flaws? Infer from mistakes, conflicts, arc tension.',
    rubric: 'Flaws with brief explanation. e.g., "reckless when emotionally triggered, guilt-driven to self-destruction"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'skills',
    prompt: 'Demonstrated or implied abilities?',
    rubric: 'Comma-separated skills. e.g., "expert hand-to-hand combat, stealth infiltration, engineering, tactical leadership"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'speech_pattern',
    prompt: 'How do they talk? Infer from dialogue style, role, personality.',
    rubric: 'Description of speech. e.g., "formal diction with sardonic undertones, rarely raises voice"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  // ── Wave 2: Derived (enriched by wave 1 results) ──────
  {
    name: 'appearance',
    prompt: 'Key visual details? Infer from race, age, build, role, world setting.',
    rubric: 'Visual description informed by profiled traits. e.g., "dark tailored suit, strong jawline, scarred knuckles, intense dark eyes"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 2,
  },
  {
    name: 'arc_start',
    prompt: 'Character state at story beginning? Infer from intro scenes, relationships.',
    rubric: 'Starting state description. e.g., "traumatized orphan haunted by parents\' murder, searching for purpose"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 2,
  },
  {
    name: 'arc_end',
    prompt: 'Character state at story end? Infer from climax, resolution, final scenes.',
    rubric: 'Ending state description. e.g., "embraced the symbol of Batman, found purpose through protecting Gotham"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 2,
  },
];

// ─── LOCATION FIELDS ──────────────────────────────────────
// All wave 1 (no inter-field dependencies)

const LOCATION_FIELDS: FieldDef[] = [
  {
    name: 'type',
    prompt: 'Location type? Infer from name, scene context, world setting.',
    rubric: '1-3 words. e.g., City, Mansion, Cave, Starship, Colony',
    required: true, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'visual',
    prompt: 'Key visual details? Infer from genre, type, world setting if not described.',
    rubric: 'Visual description. e.g., "dark Gothic architecture with rain-slicked cobblestone streets, flickering gaslamps"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'atmosphere',
    prompt: 'Mood and atmosphere? Infer from events, characters present, world tone.',
    rubric: 'Atmosphere description. e.g., "oppressive, corrupt, perpetually overcast with an undercurrent of violence"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'significance',
    prompt: 'Narrative function? Infer from who appears here and what happens.',
    rubric: 'Narrative significance. e.g., "central crime hub, site of protagonist\'s origin and recurring confrontations"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'inhabitants',
    prompt: 'Who appears here? Infer from scene copresence, dialogue.',
    rubric: 'Comma-separated names. e.g., "Bruce, Alfred, Rachel"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
];

// ─── FACTION FIELDS ───────────────────────────────────────
// All wave 1

const FACTION_FIELDS: FieldDef[] = [
  {
    name: 'type',
    prompt: 'Organization type? Infer from members, goals, world setting.',
    rubric: '1-3 words. e.g., Criminal syndicate, Military order, Corporate conglomerate',
    required: true, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'goals_public',
    prompt: 'Public-facing goal? Infer from actions, statements, reputation.',
    rubric: 'Public goals with context. e.g., "purge corruption from the city, restore order through strength"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'goals_hidden',
    prompt: 'Hidden agenda or true motive? Infer from conflicts, betrayals, subtext.',
    rubric: 'Hidden motives. e.g., "destroy Gotham to rebuild from ashes, consolidate global power through fear"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'structure',
    prompt: 'How is it organized? Infer from leadership, member relationships.',
    rubric: 'Organizational structure. e.g., "strict hierarchy under Ra\'s al Ghul, cell-based operatives across continents"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'members',
    prompt: 'Known or implied members? Infer from community clusters, alliances.',
    rubric: 'Comma-separated names. e.g., "Ra\'s, Ducard, Talia"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'territories',
    prompt: 'Controlled or associated locations? Infer from scenes, geography.',
    rubric: 'Comma-separated. e.g., "mountain monastery, the Narrows, docks"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
];

// ─── PROP FIELDS ──────────────────────────────────────────
// All wave 1

const PROP_FIELDS: FieldDef[] = [
  {
    name: 'type',
    prompt: 'Object type? Infer from usage, context, world technology level.',
    rubric: '1-3 words. e.g., Vehicle, Weapon, Suit, Tool, Artifact',
    required: true, maxTokens: 64, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'description',
    prompt: 'Key features? Infer from usage, tech level, who uses it.',
    rubric: 'Description with detail. e.g., "armored tank-car, matte black, heavily armed with grappling systems"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'significance',
    prompt: 'Story function? Infer from who uses it, when, and why it matters.',
    rubric: 'Narrative significance. e.g., "Batman\'s primary pursuit vehicle, symbol of technological fear"',
    required: true, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
  {
    name: 'history',
    prompt: 'Origin or backstory? Infer from world, creator, technology context.',
    rubric: 'Origin description. e.g., "Wayne Enterprises military prototype repurposed for vigilante operations"',
    required: false, maxTokens: 128, minChars: 3, maxChars: MAX_POTENTIAL, wave: 1,
  },
];

// ─── Prompt Builder ────────────────────────────────────────

/**
 * Build chat messages for a potential label prompt.
 * Ultra-compact: ~400 tokens total for max speed.
 */
export function buildFieldPrompt(context: FieldPromptContext): ChatMessage[] {
  const field = getProfileFields(context.entityType)
    .find(f => f.name === context.fieldName);

  if (!field) {
    throw new Error(`Unknown field "${context.fieldName}" for type "${context.entityType}"`);
  }

  return [
    { role: 'system', content: buildSystemPrompt(context, field) },
    { role: 'user', content: buildUserPrompt(context, field) },
  ];
}

function buildSystemPrompt(context: FieldPromptContext, field: FieldDef): string {
  const typeLabel: Record<string, string> = {
    character: 'a character',
    location: 'a location',
    faction: 'a faction/organization',
    prop: 'an object/prop',
  };

  return `You are a creative story analyst writing character profiles for a screenplay bible.

TASK: You are given structured evidence about ${typeLabel[context.entityType] ?? 'an entity'} — story excerpts, world details, graph analysis, and relationships. Use this evidence as INSPIRATION to write a natural-language profile description for one specific attribute. Do NOT echo the raw data back — synthesize it into prose that reads like a writer's character sheet.

RULES:
- Output ONLY the profile description. No labels, no preamble, no reasoning.
- Write in natural prose — as if describing this ${context.entityType} to another writer who needs to understand them.
- Be concise but vivid. Capture the essence in a few well-chosen phrases.
- NEVER output "unknown", "not evident", "none", or "n/a". Always produce a value.
- If evidence is thin, INFER creatively from the world, genre, role, tone, and narrative logic.
- Do NOT reference graph scores, pagerank, community IDs, or any technical metadata in your output — those are analysis tools, not prose content.

STYLE: ${field.rubric}`;
}

function buildUserPrompt(context: FieldPromptContext, field: FieldDef): string {
  const sections: string[] = [];

  // ── Entity Identity ──
  sections.push(`=== ENTITY ===`);
  sections.push(`Name: ${context.entityName}`);
  sections.push(`Type: ${context.entityType}`);
  if (context.aliases.length > 0) {
    sections.push(`Aliases: ${context.aliases.join(', ')}`);
  }

  // ── World Setting ──
  if (context.worldSummary && context.worldSummary.length > 0) {
    sections.push(`\n=== WORLD SETTING ===`);
    sections.push(context.worldSummary);
  }

  // ── Graph Analysis ──
  const hasGraph = context.graphSignals.importance !== undefined;
  const hasTemporal = !!context.temporal.firstSegment;
  if (hasGraph || hasTemporal) {
    sections.push(`\n=== GRAPH ANALYSIS ===`);
    if (hasGraph) {
      const gParts: string[] = [];
      gParts.push(`Narrative importance: ${context.graphSignals.importance!.toFixed(2)}/1.00`);
      if (context.graphSignals.community) gParts.push(`Community cluster: ${context.graphSignals.community}`);
      if (context.graphSignals.betweenness && context.graphSignals.betweenness > 0.01) {
        gParts.push(`Bridge score: ${context.graphSignals.betweenness.toFixed(3)} (connects different groups)`);
      }
      sections.push(gParts.join(' | '));
    }
    if (hasTemporal) {
      sections.push(`Timeline: first appears in ${context.temporal.firstSegment}, present for ${((context.temporal.presenceRatio ?? 0) * 100).toFixed(0)}% of story`);
    }
  }

  // ── Known Profile Fields ── (wave 2 gets wave 1 results)
  const seeds = Object.entries(context.existingFields)
    .filter(([, v]) => v && v.length > 0 && v !== 'unknown')
    .slice(0, 7);
  if (seeds.length > 0) {
    sections.push(`\n=== ALREADY PROFILED ===`);
    for (const [k, v] of seeds) {
      sections.push(`${k}: ${v.slice(0, 80)}`);
    }
  }

  // ── Relationships ──
  if (context.relationships.length > 0) {
    sections.push(`\n=== RELATIONSHIPS ===`);
    for (const r of context.relationships.slice(0, 5)) {
      const desc = r.description ? ` — ${r.description.slice(0, 40)}` : '';
      sections.push(`- ${r.target} (${r.type}${desc})`);
    }
  }

  // ── Story Evidence ──
  if (context.evidenceBlock && context.evidenceBlock.length > 0) {
    sections.push(`\n=== STORY EVIDENCE ===`);
    const trunc = context.evidenceBlock.length > 1200
      ? context.evidenceBlock.slice(0, 1200) + '\n[...]'
      : context.evidenceBlock;
    sections.push(trunc);
  }

  // ── The Question ──
  sections.push(`\n=== QUESTION ===`);
  sections.push(`For ${context.entityName}: ${field.prompt}`);

  return sections.join('\n');
}

// ─── World Summary Builder ─────────────────────────────────

/**
 * Build a compact world summary from all populated world_params fields.
 * Used as context seed for entity profile generation.
 * Prioritizes high-signal fields, caps output to ~200 chars.
 */
export function buildWorldSummary(worldParams: Record<string, unknown> | null): string {
  if (!worldParams) return '';

  // Priority order: most useful for entity profiling
  const fieldOrder = [
    'genre', 'tone', 'themes', 'current_period', 'central_conflict',
    'governance', 'social_structure', 'tech_level', 'species',
    'principles', 'geography', 'climate',
  ];

  const parts: string[] = [];
  for (const key of fieldOrder) {
    const val = worldParams[key];
    if (val && String(val).trim().length > 0 && String(val).trim() !== 'unknown') {
      parts.push(`${key}: ${String(val).trim()}`);
    }
  }

  // Cap at ~200 chars for prompt efficiency
  let summary = parts.join(' | ');
  if (summary.length > 200) {
    summary = summary.slice(0, 200);
    const lastPipe = summary.lastIndexOf(' | ');
    if (lastPipe > 100) summary = summary.slice(0, lastPipe);
  }

  return summary;
}

// ─── Output Cleaning ────────────────────────────────────────

/**
 * Clean LLM output for a profile field.
 * Strips preamble, markdown, quotes. No hard character cap.
 */
export function cleanFieldOutput(raw: string, field: FieldDef): string {
  let text = raw.trim();

  // Strip agent role headers (emoji + bold name + separator line)
  // These bleed in when Claude CLI inherits CLAUDE.md context
  text = text.replace(/^[💜🔴🟢🟡🔵🟠⚪🟣⚫📈]\s*\*{0,2}[A-Z][A-Z0-9_ -]*\*{0,2}\s*━*\s*\n?/gm, '');
  text = text.replace(/^━+\s*\n?/gm, '');
  text = text.trim();

  // Strip preamble patterns
  text = text.replace(/^(Based on (the )?evidence[,:]?\s*)/i, '');
  text = text.replace(/^(According to[^,]*[,:]?\s*)/i, '');
  text = text.replace(/^(The (character|location|faction|object|entity)\s+(is|has|appears)\s+)/i, '');
  text = text.replace(/^(Here (is|are)[^:]*:\s*)/i, '');
  text = text.replace(/^(In (the )?evidence[,:]?\s*)/i, '');
  text = text.replace(/^(Answer:\s*)/i, '');

  // Strip quotes
  if (text.startsWith('"') && text.endsWith('"')) text = text.slice(1, -1);
  if (text.startsWith("'") && text.endsWith("'")) text = text.slice(1, -1);

  // Strip markdown
  text = text.replace(/\*\*/g, '').replace(/\*/g, '');
  text = text.replace(/^#+\s*/, '');
  text = text.replace(/^\d+\.\s*/, '');
  text = text.replace(/^[-•]\s*/, '');

  // Strip entity name echo at start (LLMs often repeat the entity name)
  const namePattern = new RegExp(`^${field.name}[:\\\\s-]+`, 'i');
  text = text.replace(namePattern, '');

  // Take first line only (LLMs sometimes output multi-line)
  const firstLine = text.split('\n')[0].trim();
  text = firstLine;

  // Remove trailing punctuation artifacts
  text = text.replace(/[,;:\s]+$/, '');

  // Replace "unknown" with empty so profiler retries or marks as not determined
  if (/^(unknown|not evident|not described|none|n\/a)$/i.test(text)) {
    text = '';
  }

  return text;
}
