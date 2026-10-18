/**
 * Step 1.3: Boundless SystemOne (LAYA) Socratic Classifier
 * Evaluates each Temporal Point with non-autoregressive decision heads:
 * - choice: Primary Story Atom Level (L1..L6)
 * - choice: Primary Category (CHAR, LOC, PROP, PLOT, DIALOGUE)
 * - noul: is_physical_clue (P(true))
 * - score: rail_importance (0: surface, 1: context, 2: core spine)
 */

export async function classifyTemporalPointsWithLaya(temporalPoints, apiKey, endpoint = 'https://api.inference.boundless.network/v1/systemone') {
  const telemetry = {
    total_calls: 0,
    total_ms: 0,
    latencies: [],
    errors: []
  };

  for (const tp of temporalPoints) {
    // Extract micro-window slice
    const microSlice = tp.source_slice.text.slice(0, 1200);

    // SINGLE CONTROLLED CHANGE: Inject Pinned Story Atom System Directive into state canvas
    const pinnedDirective = `[STORY ATOM SYSTEM DIRECTIVE: Socratic Classifier]
WORLD RULES & INVARIANTS:
- Setting: Coastal Shore town, contemporary 2026.
- Tone: Hyper-observant Neo-Noir Psychological Thriller.
- Invariant Gate: Physical paper trails only, sensory clues (scents, scars, tastes) reveal disguised entities.
- Task: Classify dependency level, narrative category, physical clues, and story spine priority.

[BEAT CONTEXT: ${tp.tp_id} | ${tp.scene_slugline}]
`;
    const groundedState = `${pinnedDirective}\n${microSlice}`;

    const payload = {
      model: 'convaiinnovations/laya',
      state: groundedState,
      questions: {
        story_level: {
          type: 'choice',
          instructions: 'Which Story Atom dependency level does this beat primarily establish?',
          criteria: {
            'L1': 'Core Story Atom (Time, Genre, Theme)',
            'L2': 'Story Foundations (Setting, Era, Tone, Principles)',
            'L3': 'World & Environment (Culture, Advancements, Ambience)',
            'L4': 'Entities & Structure (Characters, Locations, Props)',
            'L5': 'Narrative Development (Goals, Conflicts, Plot)',
            'L6': 'Expression (Visuals, Movement, Sound, Dialogue)'
          }
        },
        category: {
          type: 'choice',
          instructions: 'What primary narrative category dominates this beat?',
          criteria: {
            'CHAR': 'Character introduction, interaction, or speech',
            'LOC': 'Setting the stage, spatial atmosphere, location',
            'PROP': 'Handling objects, forensic clues, documents',
            'PLOT': 'Major plot turn, obstacle, action, or escalation'
          }
        },
        is_physical_clue: {
          type: 'noul',
          instructions: 'Does this beat introduce, discover, or pay off a physical forensic clue?'
        },
        rail_importance: {
          type: 'score',
          instructions: 'Score the importance of this beat to the story spine.',
          criteria: [
            'Surface banter or transitional filler',
            'Supporting context and atmospheric depth',
            'Critical spine mutation or pivotal reveal'
          ]
        }
      }
    };

    const callStart = Date.now();
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${apiKey}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(payload)
      });

      const callLatency = Date.now() - callStart;
      telemetry.total_calls++;
      telemetry.total_ms += callLatency;
      telemetry.latencies.push(callLatency);

      if (!res.ok) {
        const errText = await res.text();
        throw new Error(`Boundless HTTP ${res.status}: ${errText}`);
      }

      const data = await res.json();
      tp.laya_decision = {
        level: data.answers.story_level?.choice || 'L4',
        category: data.answers.category?.choice || 'CHAR',
        is_clue_prob: data.answers.is_physical_clue?.noul ?? 0.0,
        rail_score: data.answers.rail_importance?.score ?? 1.0,
        latency_ms: callLatency
      };
    } catch (err) {
      telemetry.errors.push({ tp_id: tp.tp_id, error: err.message });
      // Deterministic fallback if API fails
      tp.laya_decision = {
        level: 'L4',
        category: 'CHAR',
        is_clue_prob: 0.5,
        rail_score: 1.0,
        latency_ms: Date.now() - callStart,
        fallback: true
      };
    }
  }

  return telemetry;
}
