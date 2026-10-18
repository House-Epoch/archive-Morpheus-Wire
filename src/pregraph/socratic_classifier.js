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
    // Extract focused micro-window slice (~100-120 tokens) to ensure prompt + slice fits comfortably in encoder budget
    const microSlice = tp.source_slice.text.slice(0, 400);

    // UNPOISONED OMNIPOTENT STORY ATOM SCHEMA DIRECTIVE (Zero story-specific bias)
    const universalDirective = `[STORY ATOM DIRECTIVE: UNIVERSAL SIEVE]
TAXONOMY: CAST (characters), LOCATION (spaces), DIALOGUE (spoken lines), ACTION (movement), PROP (objects), SENSORY AMBIENCE (sound/lighting), FORENSIC CLUES (evidence).
Evaluate verbatim text strictly against these definitions with zero story assumptions.
[BEAT: ${tp.tp_id} | ${tp.scene_slugline}]`;

    const groundedState = `${universalDirective}\n${microSlice}`;

    const payload = {
      model: 'convaiinnovations/laya',
      state: groundedState,
      questions: {
        primary_domain: {
          type: 'choice',
          instructions: 'Which Story Atom taxonomic domain primarily characterizes the central focus of this beat?',
          criteria: {
            'CAST': 'Introducing, naming, or establishing an active character or persona',
            'LOCATION': 'Establishing the physical spatial arena, room, or setting environment',
            'DIALOGUE': 'Spoken character conversation, verbal exchange, or spoken lines',
            'ACTION': 'Physical movement, choreography, blocking, or non-verbal character behavior',
            'PROP': 'Manipulating, holding, examining, or discovering a tangible physical object'
          }
        },
        has_dialogue: {
          type: 'noul',
          instructions: 'Does this beat contain verbatim spoken character speech or verbal dialogue lines?'
        },
        is_forensic_clue: {
          type: 'noul',
          instructions: 'Does this beat reveal, discover, or anchor a physical anomaly, marker, evidence, or clue?'
        },
        spine_priority: {
          type: 'score',
          instructions: 'Score the structural priority of this beat to narrative timeline progression.',
          criteria: [
            'Routine surface action, filler movement, or transitional detail',
            'Contextual narrative texture, character interaction, or spatial setup',
            'Critical narrative turn, discovery, or pivotal causal anchor'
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
        primary_domain: data.answers.primary_domain?.choice || 'ACTION',
        domain_confidence: data.answers.primary_domain?.confidence ?? 0.0,
        has_dialogue: data.answers.has_dialogue?.noul ?? 0.0,
        has_physical_prop: data.answers.has_physical_prop?.noul ?? 0.0,
        is_forensic_clue: data.answers.is_forensic_clue?.noul ?? 0.0,
        has_ambient_texture: data.answers.has_ambient_texture?.noul ?? 0.0,
        spine_priority: data.answers.spine_priority?.score ?? 1.0,
        // Retain backward-compatible fields for manifest & downstream consumers
        level: data.answers.primary_domain?.choice === 'DIALOGUE' ? 'L6' : (data.answers.has_ambient_texture?.noul > 0.6 ? 'L3' : 'L4'),
        category: data.answers.primary_domain?.choice === 'DIALOGUE' ? 'CHAR' : (data.answers.primary_domain?.choice || 'CHAR'),
        is_clue_prob: data.answers.is_forensic_clue?.noul ?? 0.0,
        rail_score: data.answers.spine_priority?.score ?? 1.0,
        latency_ms: callLatency
      };
    } catch (err) {
      console.error(`[SOCRATIC CLASSIFIER ERROR on ${tp.tp_id}]:`, err.message);
      telemetry.errors.push({ tp_id: tp.tp_id, error: err.message });
      // Deterministic fallback if API fails
      tp.laya_decision = {
        primary_domain: 'ACTION',
        domain_confidence: 0.5,
        has_dialogue: 0.5,
        has_physical_prop: 0.5,
        is_forensic_clue: 0.5,
        has_ambient_texture: 0.5,
        spine_priority: 1.0,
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
