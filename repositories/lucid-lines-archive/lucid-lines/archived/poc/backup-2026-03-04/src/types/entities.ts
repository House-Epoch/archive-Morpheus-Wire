import { z } from 'zod';

// ─── World Parameters ──────────────────────────────────────────────
export const WorldParamsSchema = z.object({
  principles: z.array(z.string()).describe('Core rules/laws governing the world'),
  technology: z.object({
    level: z.string().describe('Tech level description (e.g., "near-future", "medieval")'),
    notable: z.array(z.string()).describe('Notable technologies or inventions'),
  }),
  customs: z.object({
    clothing: z.array(z.string()).describe('Clothing styles and norms'),
    traditions: z.array(z.string()).describe('Cultural traditions and customs'),
    socialNorms: z.array(z.string()).describe('Social behavior norms'),
  }),
  events: z.array(z.object({
    name: z.string(),
    description: z.string(),
    impact: z.string().describe('How this event shapes the current world'),
  })).describe('Key historical or ongoing events'),
  civics: z.object({
    governance: z.string().describe('Political/governance system'),
    laws: z.array(z.string()).describe('Notable laws or rules'),
    socialStructure: z.string().describe('Class/caste/social hierarchy'),
  }),
  geography: z.object({
    description: z.string().describe('Overall geographic context'),
    regions: z.array(z.string()).describe('Named regions or areas'),
    climate: z.string().describe('Climate and weather patterns'),
  }),
  calendar: z.object({
    system: z.string().describe('Calendar or timekeeping system'),
    currentPeriod: z.string().describe('When the story takes place'),
  }),
  conflictLandscape: z.object({
    centralConflict: z.string(),
    factions: z.array(z.string()).describe('Major sides or factions in conflict'),
    stakes: z.string(),
  }),
  toneAndGenre: z.object({
    genre: z.array(z.string()),
    tone: z.string(),
    themes: z.array(z.string()),
  }),
  physiology: z.object({
    species: z.array(z.object({
      name: z.string(),
      traits: z.array(z.string()).describe('Physical/biological traits'),
      abilities: z.array(z.string()).optional(),
    })).describe('Species or races present in the world'),
  }).optional().describe('Biological rules — bounds character appearance'),
  phenology: z.object({
    agingRules: z.string().optional(),
    lifespans: z.string().optional(),
    growthPatterns: z.string().optional(),
  }).optional().describe('How organisms develop/age in this world'),
});
export type WorldParams = z.infer<typeof WorldParamsSchema>;

// ─── Character ─────────────────────────────────────────────────────
export const CharacterSchema = z.object({
  id: z.string(),
  identity: z.object({
    name: z.string(),
    aliases: z.array(z.string()).optional(),
    role: z.string().describe('Protagonist, Antagonist, Supporting, etc.'),
    species: z.string().optional().describe('Must match world physiology'),
    age: z.string().optional(),
    gender: z.string().optional(),
  }),
  appearance: z.object({
    description: z.string(),
    distinguishingFeatures: z.array(z.string()).optional(),
    clothing: z.string().optional().describe('Must align with world customs'),
  }),
  psychology: z.object({
    personality: z.string(),
    motivations: z.array(z.string()),
    fears: z.array(z.string()).optional(),
    flaws: z.array(z.string()).optional(),
  }),
  tendencies: z.object({
    habits: z.array(z.string()).optional(),
    skills: z.array(z.string()).optional(),
    weaknesses: z.array(z.string()).optional(),
  }),
  relationships: z.array(z.object({
    target: z.string().describe('Name of other character'),
    type: z.string().describe('Friend, rival, parent, mentor, etc.'),
    description: z.string().optional(),
  })).optional(),
  language: z.object({
    speechPattern: z.string().optional(),
    vocabulary: z.string().optional().describe('Formal, slang, technical, etc.'),
    catchphrases: z.array(z.string()).optional(),
  }).optional(),
  arc: z.object({
    startState: z.string().optional(),
    endState: z.string().optional(),
    keyTransformations: z.array(z.string()).optional(),
  }).optional(),
  freeform: z.string().optional().describe('Additional notes'),
});
export type Character = z.infer<typeof CharacterSchema>;

// ─── Location ──────────────────────────────────────────────────────
export const LocationSchema = z.object({
  id: z.string(),
  identity: z.object({
    name: z.string(),
    type: z.string().describe('City, room, planet, building, etc.'),
  }),
  description: z.object({
    visual: z.string(),
    auditory: z.string().optional(),
    atmosphere: z.string().optional(),
  }),
  significance: z.string().describe('Why this location matters to the story'),
  inhabitants: z.array(z.string()).optional().describe('Characters or groups found here'),
  rules: z.array(z.string()).optional().describe('Special rules or properties of this place'),
  stateChanges: z.array(z.object({
    trigger: z.string(),
    before: z.string(),
    after: z.string(),
  })).optional(),
});
export type Location = z.infer<typeof LocationSchema>;

// ─── Faction ───────────────────────────────────────────────────────
export const FactionSchema = z.object({
  id: z.string(),
  identity: z.object({
    name: z.string(),
    type: z.string().describe('Organization, gang, government, species group, etc.'),
  }),
  goals: z.object({
    public: z.string(),
    hidden: z.string().optional(),
  }),
  hierarchy: z.object({
    structure: z.string().describe('How the faction is organized'),
    leader: z.string().optional(),
  }),
  members: z.array(z.string()).optional().describe('Named characters in this faction'),
  territories: z.array(z.string()).optional().describe('Locations controlled or claimed'),
  relationships: z.array(z.object({
    target: z.string().describe('Other faction name'),
    type: z.string().describe('Ally, enemy, neutral, vassal, etc.'),
    description: z.string().optional(),
  })).optional(),
  resources: z.array(z.string()).optional(),
  theme: z.string().optional().describe('Visual or thematic identity'),
});
export type Faction = z.infer<typeof FactionSchema>;

// ─── Prop ──────────────────────────────────────────────────────────
export const PropSchema = z.object({
  id: z.string(),
  identity: z.object({
    name: z.string(),
    type: z.string().describe('Weapon, vehicle, artifact, document, etc.'),
  }),
  description: z.string(),
  significance: z.string().describe('Story importance'),
  history: z.string().optional().describe('Origin or backstory'),
  stateTracking: z.array(z.object({
    state: z.string(),
    condition: z.string(),
  })).optional(),
});
export type Prop = z.infer<typeof PropSchema>;

// ─── Narrative ─────────────────────────────────────────────────────
export const NarrativeSchema = z.object({
  id: z.string(),
  name: z.string().describe('Narrative thread name'),
  description: z.string(),
  type: z.enum(['main', 'subplot', 'thematic']),
  plotPoints: z.array(z.object({
    index: z.number(),
    summary: z.string(),
    characters: z.array(z.string()).optional(),
    locations: z.array(z.string()).optional(),
  })),
  status: z.enum(['open', 'resolved', 'abandoned']).optional(),
});
export type Narrative = z.infer<typeof NarrativeSchema>;

// ─── Structure ─────────────────────────────────────────────────────
export const StructureNodeSchema = z.object({
  id: z.string(),
  type: z.enum(['series', 'season', 'episode', 'act', 'scene']),
  title: z.string(),
  index: z.number(),
  parentId: z.string().optional(),
  summary: z.string().optional(),
  narratives: z.array(z.string()).optional().describe('Narrative IDs active in this node'),
  characters: z.array(z.string()).optional().describe('Character IDs present'),
  locations: z.array(z.string()).optional().describe('Location IDs used'),
});
export type StructureNode = z.infer<typeof StructureNodeSchema>;

// ─── All entity schemas for validation ─────────────────────────────
export const EntitySchemas = {
  worldParams: WorldParamsSchema,
  character: CharacterSchema,
  location: LocationSchema,
  faction: FactionSchema,
  prop: PropSchema,
  narrative: NarrativeSchema,
  structure: StructureNodeSchema,
} as const;
