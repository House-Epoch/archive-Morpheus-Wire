/**
 * Story Atom 6-Level Semantic Taxonomies & Logical Rubrics for LAYA
 * Each level defines:
 * 1. Pinned System Directive (Contextual reasoning & logical traits)
 * 2. Exact Schema Enums (Typed choices for LAYA's heads)
 * 3. Distinctive Characteristics & Boundary Rules (How LAYA differentiates edge cases)
 * 4. NLI Proposition Templates (for binary/guardrail `noul` decisions)
 */

export const STORY_ATOM_LAYA_LEVEL_TAXONOMIES = {
  L1: {
    level: 1,
    name: 'CORE_STORY_ATOM',
    directive: `[STORY ATOM LEVEL 1 DIRECTIVE: CORE ROOT ATOM]
LOGICAL TRAITS: The irreducible macro-spine of the story. Only TIME, GENRE, and THEME exist here.
- TIME: Temporal spine, Master Chronological Anchor (TP_0001..TP_N), duration, pacing clock.
- GENRE: Conventions, trope expectations, pacing rules (e.g. Psychological Thriller, Neo-Noir, Romance).
- THEME: The underlying philosophical tension or moral thesis (e.g. Control vs Manufactured Reality).
BOUNDARY RULE: Only Genre and Theme can be timeless. All other story elements MUST anchor to a Time point.`,
    enums: {
      'TIME_SPINE': 'Primary timeline anchors, beat progression, time jumps, and chronological cursor shifts',
      'GENRE_FRAME': 'Trope boundaries, narrative conventions, and structural genre expectations',
      'THEMATIC_CORE': 'Philosophical arguments, existential motifs, and central moral conflicts'
    },
    noul_templates: {
      is_spine_anchor: 'Does this text establish or alter the fundamental chronological timeline spine?'
    }
  },

  L2: {
    level: 2,
    name: 'STORY_FOUNDATIONS',
    directive: `[STORY ATOM LEVEL 2 DIRECTIVE: MACRO FOUNDATIONS & CANON INVARIANTS]
LOGICAL TRAITS: The unshakeable macro constraints of the story world.
- SETTING: The macro physical/cosmological arena (e.g. Jersey Shore coastal town).
- ERA: Visual, cultural, and historical epoch anchor (e.g. Contemporary 2026, 1930s jazz era).
- TONE: The emotional register and dramatic/comedic balance (e.g. grounded, tense, darkly comedic).
- PRINCIPLES: Immutable world laws, physics rules, and canon unit-tests (e.g. "All anomalies have a human paper trail; no supernatural magic").
BOUNDARY RULE: L2 Principles are hard gates. Any proposed beat that breaks L2 principles must be rejected.`,
    enums: {
      'SETTING_ARENA': 'Physical geographical region, cosmological landscape, and macro environment',
      'ERA_EPOCH': 'Historical period, cultural era, technological epoch, or period-specific aesthetics',
      'TONAL_REGISTER': 'Atmospheric mood, emotional delivery, humor/gravity balance, and tension scale',
      'WORLD_PRINCIPLE': 'Immutable physical world laws, canon invariants, and absolute logic constraints'
    },
    noul_templates: {
      obeys_principles: 'Does this proposed beat strictly adhere to all established physical world principles without supernatural rule-breaks?'
    }
  },

  L3: {
    level: 3,
    name: 'WORLD_AND_ENVIRONMENT',
    directive: `[STORY ATOM LEVEL 3 DIRECTIVE: WORLD & ENVIRONMENT (CACHE CUTOFF)]
LOGICAL TRAITS: The living backdrop that shapes entities and beats before characters act.
- WORLD & CULTURE: Societal civics, customs, community norms, municipal ordinances.
- EXISTENCE: Organics (species, dog breeds, biological constraints, human physical limits).
- ADVANCEMENTS: Inorganics (technology level, tools, phone models, police bodycams, infrastructure).
- AMBIENCE: Sensory acoustic, olfactory, and lighting texture (fluorescent hum, desert rain, foghorn).
- EVENTS: Macro timeline occurrences, historical backstories, or community occurrences.
BOUNDARY RULE: Levels 1–3 form the Warm World Trunk. They remain constant across scenes.`,
    enums: {
      'CULTURE_CUSTOMS': 'Societal civics, local ordinances, community behaviors, and unwritten cultural laws',
      'ORGANIC_BIOLOGY': 'Species, physical anatomy, fatigue limits, animal presence, and natural biomes',
      'TECH_INFRASTRUCTURE': 'Tools, hardware, communications technology, vehicles, and physical infrastructure',
      'SENSORY_AMBIENCE': 'Lighting temperature, weather conditions, background soundscapes, and olfactory notes',
      'MACRO_EVENT': 'Historical occurrences, prior community events, or off-screen background developments'
    },
    noul_templates: {
      is_ambient_texture: 'Does this text establish background sensory ambience (lighting, weather, smell, acoustics) rather than character actions?'
    }
  },

  L4: {
    level: 4,
    name: 'ENTITIES_AND_STRUCTURE',
    directive: `[STORY ATOM LEVEL 4 DIRECTIVE: ENTITIES & PHYSICAL STRUCTURE]
LOGICAL TRAITS: The tangible nouns of the universe that persist across multiple temporal beats.
- CHARACTERS: Named agents, speaking roles, or distinct human personas.
- LOCATIONS: Specific spatial rooms, set-pieces, buildings, or street intersections.
- PROPS: Physical items, weapons, documents, keys, containers, and interactive forensic evidence.
- FACTIONS: Organizations, alliances, departments (police precinct, hospital staff, store owners).
- NARRATIVES: Distinct timeline threads or parallel storylines.
BOUNDARY RULE: Entities MUST be minted with deterministic Specificity Ranks (Rank 1: Full Name down to Rank 4: Visual Stub).`,
    enums: {
      'CHARACTER_NODE': 'Human agents, speaking roles, distinct named individuals, or identified personas',
      'LOCATION_NODE': 'Specific interior rooms, exterior locations, architectural set pieces, and spatial bounds',
      'PROP_NODE': 'Tangible physical items, weapons, documents, keys, evidence, and interactive tools',
      'FACTION_NODE': 'Organizations, social alliances, police departments, and institutional hierarchies',
      'NARRATIVE_THREAD': 'Sub-plot threads, parallel character investigations, or flashback timelines'
    },
    noul_templates: {
      is_new_entity: 'Does this text introduce a brand new character, specific location, or persistent physical prop into the story?'
    }
  },

  L5: {
    level: 5,
    name: 'NARRATIVE_DEVELOPMENT',
    directive: `[STORY ATOM LEVEL 5 DIRECTIVE: NARRATIVE DEVELOPMENT & PERSPECTIVE]
LOGICAL TRAITS: The internal motivations, conflicts, wardrobe states, and viewer filters that give meaning to action.
- GOALS & MOTIVES: What an entity wants, desires, or is desperately trying to prevent.
- CONFLICTS & ARCS: Internal psychological struggles, interpersonal friction, and character transformations.
- WARDROBE & PHYSICAL STATES: Outfits, injuries, wet clothes, disguises, scars, and prop wear.
- PERSPECTIVES:
  * Character POV: What that specific character knows, suspects, or misinterprets.
  * Viewer Mode: [background] | [unknowing] | [knowing] | [subjective]
BOUNDARY RULE: If Viewer Mode is 'unknowing', secret knowledge must be masked to prevent premature exposition.`,
    enums: {
      'GOAL_AND_MOTIVE': 'Entity desires, active objectives, stakes, and psychological drives',
      'INTERPERSONAL_CONFLICT': 'Friction between characters, opposing objectives, and confrontation beats',
      'WARDROBE_AND_STATE': 'Specific clothing, disguises, physical damage, fatigue, or emotional state changes',
      'RELATIONSHIP_DYNAMIC': 'Romantic bonds, professional loyalties, betrayal, or shifts in trust between entities',
      'PERSPECTIVE_FILTER': 'What is known vs hidden from the audience, point-of-view locks, and epistemic filters'
    },
    noul_templates: {
      is_state_change: 'Does this text establish or mutate a character state, relationship dynamic, or active emotional goal?'
    }
  },

  L6: {
    level: 6,
    name: 'EXPRESSION_SURFACE',
    directive: `[STORY ATOM LEVEL 6 DIRECTIVE: TERMINAL EXPRESSION & MEDIA OUTPUT]
LOGICAL TRAITS: The final execution layer rendered to the audience or media generation engine.
- VISUALS & FRAMING: Camera lens choice, focal length, angle, blocking, and compositional layout.
- MEDIA STYLE & COLOR: Color palette, lighting rig, film grain, and visual aspect ratio.
- MOVEMENT & ACTION: Physical choreography, pacing tempo, gestures, and sub-actions.
- SOUND & FOLEY: Specific acoustic cues, score melodies, sound effects, and auditory timing.
- DIALOGUE: Verbatim spoken lines, subtext, vocal cadence, and character speech delivery.
BOUNDARY RULE: Dialogue and sub-actions are terminal leaves strictly bound to a single speaker and temporal point.`,
    enums: {
      'DIALOGUE_LINE': 'Verbatim character speech, spoken lines, banter, or vocal exchanges',
      'ACTION_CHOREOGRAPHY': 'Physical gestures, movement vectors, micro-actions, and blocking transitions',
      'VISUAL_FRAMING': 'Camera placement, shot composition, lighting direction, and lens focal choices',
      'AUDIO_FOLEY': 'Direct sound effects, footsteps, musical cues, and acoustic background triggers'
    },
    noul_templates: {
      is_dialogue_or_action: 'Does this text represent immediate dialogue delivery, character movement, or camera framing?'
    }
  }
};

/**
 * Builds the complete in-context LAYA prompt payload for any target Story Atom level.
 */
export function buildLayaLevelPayload(targetLevel, beatText, options = {}) {
  const tax = STORY_ATOM_LAYA_LEVEL_TAXONOMIES[targetLevel] || STORY_ATOM_LAYA_LEVEL_TAXONOMIES.L4;
  
  const state = `${tax.directive}

[STORY CANON CONTEXT: ${options.storyTitle || "There's Something About Julie"}]
[TIME POINT: ${options.tpId || 'TP_0001'} | SCENE: ${options.sceneSlug || 'UNKNOWN'}]
[BEAT TEXT SLICE]:
${beatText.slice(0, 1000)}`;

  const questions = {
    category_classification: {
      type: 'choice',
      instructions: `Which ${tax.name} category does this beat primarily establish or mutate?`,
      criteria: tax.enums
    },
    is_level_mutation: {
      type: 'noul',
      instructions: tax.noul_templates[Object.keys(tax.noul_templates)[0]]
    },
    priority_score: {
      type: 'score',
      instructions: `Score the significance of this beat to the story's ${tax.name} layer.`,
      criteria: [
        'Transitional filler or routine surface detail',
        'Meaningful supporting context and character/world texture',
        'Critical canon mutation, pivotal turn, or essential reveal'
      ]
    }
  };

  return {
    model: 'convaiinnovations/laya',
    state,
    questions
  };
}
