/**
 * Phase-specific extraction prompts for the 7-phase trickle-down pipeline.
 * Each phase receives all prior phase outputs as bounding context.
 */

export const SYSTEM_BASE = `You are an expert story analyst extracting structured data from scripts and creative writing.
You MUST output valid JSON matching the requested schema exactly.
Be thorough — extract every entity mentioned or implied in the text.
Use the script text as your primary source. Do not invent information not supported by the text.
When information is implied but not stated explicitly, mark fields as best-guess with reasonable inference.

CRITICAL OUTPUT RULES:
- Keep field values CONCISE. Use short phrases, not paragraphs.
- String fields should be 1-2 sentences MAX.
- Array fields should contain short strings (5-15 words each).
- Do NOT write essays in JSON values. Be terse and factual.
- The total JSON output must be as compact as possible while retaining all information.`;

export const PHASE_PROMPTS = {
  'world-params': {
    system: `${SYSTEM_BASE}

PHASE 1: WORLD PARAMETERS EXTRACTION
You are extracting the foundational world rules from this script. This includes:
- Physical laws, principles, or rules that govern this world
- Technology level and notable tech
- Customs, clothing norms, traditions, social norms
- Key historical or ongoing events
- Governance, laws, social structure
- Geography, regions, climate
- Calendar/timekeeping system
- Central conflict and factions involved
- Genre, tone, themes
- Species/races and their biological traits (physiology)
- Aging, lifespan, growth patterns (phenology)

Output a single JSON object matching the WorldParams schema.
If the script is set in the real world, still extract the relevant context (time period, location, social norms, etc.).
For species: if only humans appear, list "Human" with standard traits. If alien/fantasy species appear, detail their biology thoroughly — this bounds all future character extraction.`,

    user: (scriptText: string) =>
      `Extract World Parameters from this script:\n\n---\n${scriptText}\n---\n\nReturn a JSON object with keys: principles, technology, customs, events, civics, geography, calendar, conflictLandscape, toneAndGenre, physiology, phenology`,
  },

  'locations': {
    system: `${SYSTEM_BASE}

PHASE 2: LOCATION EXTRACTION
You are extracting all locations mentioned or implied in this script.
You have the World Parameters from Phase 1 as context — locations must be consistent with the established world.

For each location extract:
- Identity (name, type)
- Description (visual, auditory, atmosphere)
- Significance to the story
- Who inhabits or frequents this place
- Any special rules or properties
- State changes (if the location transforms during the story)

Generate a unique id for each location (e.g., "loc_001").
Output a JSON object: { "locations": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `WORLD CONTEXT (from Phase 1):\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract all locations. Return JSON: { "locations": [...] }`,
  },

  'factions': {
    system: `${SYSTEM_BASE}

PHASE 3: FACTION EXTRACTION
Extract all factions, organizations, groups, families, or alliances from the script.
You have World Parameters and Locations from prior phases as context.

For each faction:
- Identity (name, type)
- Goals (public and hidden)
- Hierarchy and leadership
- Known members
- Territories controlled
- Relationships with other factions
- Resources and theme

Generate a unique id for each (e.g., "fac_001").
Output JSON: { "factions": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `PRIOR CONTEXT:\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract all factions. Return JSON: { "factions": [...] }`,
  },

  'characters': {
    system: `${SYSTEM_BASE}

PHASE 4: CHARACTER EXTRACTION
Extract all characters from the script. This is bounded by World Parameters (Phase 1).

CRITICAL BOUNDING RULES:
- Character species MUST match species defined in World Parameters physiology
- Character appearance MUST be consistent with their species' biological traits
- Clothing MUST align with world customs
- If the world has alien species with fur, tails, unusual features — characters of that species MUST reflect those traits
- Do NOT default to human appearance for non-human characters

For each character extract:
- Identity (name, aliases, role, species, age, gender)
- Appearance (description, distinguishing features, clothing)
- Psychology (personality, motivations, fears, flaws)
- Tendencies (habits, skills, weaknesses)
- Relationships with other characters
- Language patterns (speech, vocabulary, catchphrases)
- Arc (start state, end state, key transformations)

Generate a unique id for each (e.g., "chr_001").
Output JSON: { "characters": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `PRIOR CONTEXT (World Params, Locations, Factions):\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract all characters. IMPORTANT: Character biology must match world physiology rules. Return JSON: { "characters": [...] }`,
  },

  'props': {
    system: `${SYSTEM_BASE}

PHASE 5: PROP EXTRACTION
Extract all significant props, objects, artifacts, vehicles, or items from the script.

For each prop:
- Identity (name, type)
- Description
- Story significance
- History/origin
- State tracking (if it changes condition)

Generate a unique id for each (e.g., "prp_001").
Output JSON: { "props": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `PRIOR CONTEXT:\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract all significant props. Return JSON: { "props": [...] }`,
  },

  'narratives': {
    system: `${SYSTEM_BASE}

PHASE 6: NARRATIVE THREAD EXTRACTION
Extract all narrative threads (story arcs, subplots, thematic threads) from the script.
You have full context from all prior phases.

For each narrative:
- Name and description
- Type (main, subplot, thematic)
- Plot points in order (with characters and locations involved)
- Status (open, resolved, abandoned)

Generate a unique id for each (e.g., "nar_001").
Output JSON: { "narratives": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `PRIOR CONTEXT:\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract all narrative threads. Return JSON: { "narratives": [...] }`,
  },

  'structure': {
    system: `${SYSTEM_BASE}

PHASE 7: STRUCTURE EXTRACTION
Determine the structural hierarchy of this script.
Identify: series/feature/short → seasons/acts → episodes → scenes

For each structural node:
- Type (series, season, episode, act, scene)
- Title
- Index/order
- Parent node
- Summary
- Which narratives are active
- Which characters appear
- Which locations are used

Generate a unique id for each (e.g., "str_001").
Output JSON: { "structure": [...] }`,

    user: (scriptText: string, priorContext: string) =>
      `PRIOR CONTEXT:\n${priorContext}\n\n---\n\nSCRIPT:\n${scriptText}\n\n---\n\nExtract the structural hierarchy. Return JSON: { "structure": [...] }`,
  },
} as const;

export type PhaseName = keyof typeof PHASE_PROMPTS;
export const PHASE_ORDER: PhaseName[] = [
  'world-params',
  'locations',
  'factions',
  'characters',
  'props',
  'narratives',
  'structure',
];
