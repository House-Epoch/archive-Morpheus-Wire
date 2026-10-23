// Named variants. A variant is an ORDER of Stage 2 passes plus the prompt/evidence options each pass gets.
// Steps: ['sweep'] Story Atom's own cleanup+L5 windows | ['living'] Story Atom's living stage | ['finish'] close the
// cursor | ['slice', kind, opts] horizontal slice | ['relationships', opts] wider-branch relationships.
const CH = v => ['slice', 'characters', { prompt: `slice_characters_${v}.md`, max: 4, radius: 1 }];
const LOC = ['slice', 'locations', { prompt: 'slice_locations_v1.md', max: 3, radius: 1 }];
const PROP = ['slice', 'props', { prompt: 'slice_props_v1.md', max: 3, radius: 1 }];
const WHOLE_L13 = ['whole', { label: 'foundations', prompt: 'whole_story_v1.md', kinds: ['time', 'space', 'genre', 'theme', 'setting', 'era', 'principles', 'tone', 'story_time', 'world', 'culture', 'existence', 'advancements', 'events'] }];
const WHOLE_L5 = ['whole', { label: 'l5', prompt: 'whole_story_v1.md', kinds: ['goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'motifs', 'character_interior'] }];
const REL = ['relationships', { prompt: 'relationships_v1.md', batch: 12, max: 12, radius: 1 }];
const LOC2 = ['slice', 'locations', { prompt: 'slice_locations_v2.md', max: 3, radius: 1 }];
const PROP2 = ['slice', 'props', { prompt: 'slice_props_v2.md', max: 3, radius: 1 }];
const SPK = ['speakers', { prompt: 'speakers_v1.md', span: 40 }];
const REL2 = ['relationships', { prompt: 'relationships_v2.md', batch: 12, max: 8, radius: 1, inView: true }];

export const VARIANTS = {
  // --- the current order, as built ---
  asbuilt: { desc: 'Current Stage 2 order as built: cleanup -> L5 per 30-time-point window, then living. One tool-free call per Story Atom job.',
    steps: [['sweep'], ['living']] },

  // --- identity probes: the character slice alone (fast, one call) ---
  'charslice-v1': { desc: 'Character slice only, Story Atom cleanup SAME IDENTITY text verbatim, whole cast at once.', steps: [CH('v1')] },
  'charslice-v2': { desc: 'Character slice only, explicit procedure (name parts, split-cue fragments, address/nicknames, ages/forms).', steps: [CH('v2')] },
  'charslice-v3': { desc: 'Character slice only, analysis-first: model lists identities with evidence, then the forms.', steps: [CH('v3')] },

  'charslice-v4': { desc: 'v2 procedure, no "empty lists are valid" line, read-whole-list-first, invented-name example of the reply shape.', steps: [CH('v4')] },
  'charslice-v5': { desc: 'v1 (Story Atom text verbatim) minus the "empty lists are valid" line, plus read-the-whole-list-first.', steps: [CH('v5')] },
  'charslice-v4-wide': { desc: 'v4 with more evidence per node: up to 8 excerpts, radius 2 time points.', steps: [['slice', 'characters', { prompt: 'slice_characters_v4.md', max: 8, radius: 2 }]] },
  'charslice-v4-lean': { desc: 'v4 with less evidence per node: up to 2 excerpts, radius 1.', steps: [['slice', 'characters', { prompt: 'slice_characters_v4.md', max: 2, radius: 1 }]] },
  'charslice-v4-batch40': { desc: 'v4 in name-sorted batches of 40 nodes, each batch with the full name roster.', steps: [['slice', 'characters', { prompt: 'slice_characters_v4.md', max: 4, radius: 1, batch: 40 }]] },
  'charslice-v6': { desc: 'v4 + analysis first: the reply lists identities (canonical, members, why) before the forms.', steps: [CH('v6')] },
  'charslice-v4x2': { desc: 'v4 slice run twice: the second call sees the identity parents the first wrote and adds what is missing.', steps: [CH('v4'), CH('v4')] },

  'charslice-v6x3': { desc: 'v6 slice run three times (each call sees the identity parents already written).', steps: [CH('v6'), CH('v6'), CH('v6')] },
  'charslice-v6x2': { desc: 'v6 slice run twice (second call sees the identity parents already written).', steps: [CH('v6'), CH('v6')] },
  'locslice-v2': { desc: 'Locations slice alone (nesting over the whole story), explicit reply shape.', steps: [LOC2] },
  'locslice-v2x2': { desc: 'Locations slice run twice (the second call sees the nesting already written).', steps: [LOC2, LOC2] },
  'propslice-v2': { desc: 'Props slice alone (owners over the whole story), explicit reply shape.', steps: [PROP2] },
  'rel-v2': { desc: 'Relationships pass alone, with in_view nodes per excerpt.', steps: [REL2] },

  // --- the experimental order (Nik, directive 14) ---
  'slices-rel-sweep-living': { desc: 'Experimental: slices (characters x2 with v6, props, locations) -> relationships -> 30-point sweep -> living last.',
    steps: [CH('v6'), CH('v6'), PROP, LOC, REL, ['sweep'], ['living']] },
  'slices-rel-living-sweep': { desc: 'Experimental, living before the sweep: slices -> relationships -> living -> 30-point sweep.',
    steps: [CH('v6'), CH('v6'), PROP, LOC, REL, ['living'], ['sweep'], ['finish']] },
  'slices2-rel2-sweep-living': { desc: 'Experimental v2: char slice v6 x2, props v2, locations v2, relationships v2 (in_view) -> 30-point sweep -> living last.',
    steps: [CH('v6'), CH('v6'), PROP2, LOC2, REL2, ['sweep'], ['living']] },
  'slices2-rel2-living-sweep': { desc: 'Experimental v2 with living before the sweep.',
    steps: [CH('v6'), CH('v6'), PROP2, LOC2, REL2, ['living'], ['sweep'], ['finish']] },
  'slices2-rel2-only': { desc: 'Experimental v2 without the time sweep or living: slices + relationships only.',
    steps: [CH('v6'), CH('v6'), PROP2, LOC2, REL2] },
  'asbuilt-plus-charslice': { desc: 'Current order, then the character slice (v6 x2) at the end.', steps: [['sweep'], ['living'], CH('v6'), CH('v6')] },
  'whole-foundations': { desc: 'Whole-story pass for L1-L3 (time, space, genre, theme, setting, era, principles, tone, story time, world, culture, existence, advancements, events) with the entire source.', steps: [WHOLE_L13] },
  'whole-l5': { desc: 'Whole-story pass for L5 (goals, conflicts, arcs, plot, perspective, narrator, motifs, character interior) with the entire source.', steps: [WHOLE_L5] },

  // --- proposed pipelines: everything horizontal / whole-story, with and without Story Atom's 30-point sweep ---
  'proposed-nosweep': { desc: 'Characters v6 x2 -> props -> locations -> relationships (in_view) -> whole-story foundations -> whole-story L5. No window sweep, no living call.',
    steps: [CH('v6'), CH('v6'), PROP2, LOC2, REL2, WHOLE_L13, WHOLE_L5] },
  'proposed-sweep': { desc: 'proposed-nosweep, then Story Atom 30-point sweep (cleanup + L5), then living.',
    steps: [CH('v6'), CH('v6'), PROP2, LOC2, REL2, WHOLE_L13, WHOLE_L5, ['sweep'], ['living']] },
  'proposed2-nosweep': { desc: 'proposed-nosweep with the character slice run three times (v6 x3).',
    steps: [CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, REL2, WHOLE_L13, WHOLE_L5] },
  'proposed3-nosweep': { desc: 'Recommended candidate: characters v6 x3 -> props -> locations x2 -> relationships (in_view) -> whole-story L1-L3 -> whole-story L5.',
    steps: [CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, WHOLE_L13, WHOLE_L5] },

  'speakers-v1': { desc: 'Speaker pass alone: the source in chunks of 40 time points with the dialogue and characters there; writes spoken_by only.', steps: [SPK] },
  'proposed4-nosweep': { desc: 'proposed3-nosweep plus the speaker pass after relationships.',
    steps: [CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, SPK, WHOLE_L13, WHOLE_L5] },

  // --- Stage 1 (use with --script power-rangers-s1 / julie-s1): the first 120 time points ---
  's1-asbuilt': { desc: 'Stage 1 as the app runs it: Story Atom extract per time point, tool-free single calls, 10 at a time (first 120 time points).', steps: [['extract', { limit: 120, concurrency: 10 }]] },
  's1-context1': { desc: 'Stage 1 + the neighbouring time point before and after as read-only context (to read cut-off names and cues).', steps: [['extract', { limit: 120, concurrency: 10, context: 1 }]] },
  's1-context1-strict': { desc: 'Stage 1 + neighbour context, with a stricter note: never copy neighbour text into any field; dialogue only from this time point.',
    steps: [['extract', { limit: 120, concurrency: 10, context: 1, contextNote: 'Never copy words from the context into any field: dialogue text, action text and every quote come only from source, exactly as written there, even when a line continues into the next time point. A name may be completed from the context only to name a character or speaker.' }]] },
  's1-kindline': { desc: 'Stage 1 (first 120 points) + one added line: what a character is (Q29, research only).',
    steps: [['extract', { limit: 120, concurrency: 10, note: 'CHARACTERS: a character is a person, creature or group that acts, speaks or is spoken to. Objects, places, ideas, feelings, powers and events are never characters; file them as props, locations or action, or leave them out.' }]] },

  // Stage 1 batching (run the harness with SA_EXTRACT_WINDOW=N): Story Atom's own extract window, N time points per job,
  // prompt and forms unchanged. The fixed part of a job (prompt ~2k + forms ~3.3k tokens) is shared by N time points.
  's1-w4': { desc: 'Stage 1 (first 120 points), Story Atom extract window 4: one job per 4 time points (SA_EXTRACT_WINDOW=4).', steps: [['extract', { limit: 120, concurrency: 10, window: 4 }]] },
  's1-w2': { desc: 'Stage 1 (first 120 points), Story Atom extract window 2 (SA_EXTRACT_WINDOW=2).', steps: [['extract', { limit: 120, concurrency: 10, window: 2 }]] },
  's1-w8': { desc: 'Stage 1 (first 120 points), Story Atom extract window 8 (SA_EXTRACT_WINDOW=8).', steps: [['extract', { limit: 120, concurrency: 10, window: 8 }]] },
  's1-w16': { desc: 'Stage 1 (first 120 points), Story Atom extract window 16 (SA_EXTRACT_WINDOW=16).', steps: [['extract', { limit: 120, concurrency: 10, window: 16 }]] },

  // --- end to end (use with --script power-rangers-s1 / julie-s1): the whole pre-graph on one model ---
  'e2e-proposed3': { desc: 'Whole pre-graph: Stage 1 as the app runs it on every time point, then proposed3-nosweep.',
    steps: [['extract', { concurrency: 10 }], CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, WHOLE_L13, WHOLE_L5] },
  'e2e-w4-proposed3': { desc: 'Whole pre-graph: Stage 1 with Story Atom extract window 4 (SA_EXTRACT_WINDOW=4) on every time point, then proposed3-nosweep.',
    steps: [['extract', { concurrency: 10, window: 4 }], CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, WHOLE_L13, WHOLE_L5] },
  'e2e-w2-proposed4': { desc: 'Whole pre-graph: Stage 1 with extract window 2 (SA_EXTRACT_WINDOW=2), then proposed4-nosweep (proposed3 + speaker pass).',
    steps: [['extract', { concurrency: 10, window: 2 }], CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, SPK, WHOLE_L13, WHOLE_L5] },
  'e2e-w4-proposed4': { desc: 'Whole pre-graph: Stage 1 with extract window 4 (SA_EXTRACT_WINDOW=4), then proposed4-nosweep.',
    steps: [['extract', { concurrency: 10, window: 4 }], CH('v6'), CH('v6'), CH('v6'), PROP2, LOC2, LOC2, REL2, SPK, WHOLE_L13, WHOLE_L5] },
  'e2e-asbuilt': { desc: 'Whole pre-graph as built: Stage 1 on every time point, then Story Atom sweep and living.',
    steps: [['extract', { concurrency: 10 }], ['sweep'], ['living']] },
};

/** Variants can be extended without code: research/variants.local.json {name: {desc, steps}}. */
export async function loadVariants() {
  const fs = await import('node:fs');
  const f = new URL('./variants.local.json', import.meta.url);
  if (fs.existsSync(f)) Object.assign(VARIANTS, JSON.parse(fs.readFileSync(f, 'utf8')));
  return VARIANTS;
}
