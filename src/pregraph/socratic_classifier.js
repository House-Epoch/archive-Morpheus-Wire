/**
 * Tier A: 25-token micro-pass (seed spec v2, section 2).
 * Every time point gets ONE live LAYA call asking the spec's Pass A1 + A2 flags as yes/no (noul) questions.
 * Agnostic: no story-specific wording, no genre assumptions, no regex, no defaults.
 * A missing answer stays null (never filled in); a failed call is recorded as failed (never fabricated).
 * Pass A3 (spatial triples) and entity naming are open questions (Q008), not implemented here.
 */

// [flag key, spec node it seeds, question]. Wording is generic on purpose.
export const TIER_A_FLAGS = [
  // Pass A1: 5 core anchors
  ['characters', 'L4.characters', 'Does this text name or refer to a person or character?'],
  ['locations',  'L4.locations',  'Does this text name or describe a place or location?'],
  ['props',      'L4.props',      'Does this text mention a physical object?'],
  ['utterance',  'L6.dialogue',   'Does this text contain spoken words from a character?'],
  ['movement',   'L6.movement',   'Does this text describe a physical action or movement?'],
  // Pass A2: sensory and temporal flags
  ['sound',      'L6.sound',      'Does this text describe a sound?'],
  ['wardrobe',   'L6.wardrobe',   'Does this text describe clothing or what someone wears?'],
  ['color',      'L6.color',      'Does this text mention a colour or lighting?'],
  ['ambience',   'L6.ambience',   'Does this text describe the atmosphere, weather or time of day?'],
  ['camera',     'L6.camera',     'Does this text give a camera or shot direction?'],
  ['factions',   'L4.factions',   'Does this text mention a group, organisation or faction?'],
  ['story_time', 'L2.story_time', 'Does this text mark a jump in time, such as a flashback, later or meanwhile?'],
];
export const FLAG_THRESHOLD = 0.5;

export async function classifyTemporalPointsWithLaya(temporalPoints, apiKey, endpoint, onProgress = null) {
  if (!apiKey) throw new Error('Tier A needs BOUNDLESS_API_KEY: live calls only.');
  const telemetry = { total_calls: 0, total_ms: 0, latencies: [], errors: [] };
  const questions = Object.fromEntries(TIER_A_FLAGS.map(([k, , q]) => [k, { type: 'noul', instructions: q }]));

  for (const [i, tp] of temporalPoints.entries()) {
    const callStart = Date.now();
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: 'convaiinnovations/laya', state: tp.source_slice.text, questions }),
      });
      const ms = Date.now() - callStart;
      telemetry.total_calls++; telemetry.total_ms += ms; telemetry.latencies.push(ms);
      if (!res.ok) throw new Error(`Boundless HTTP ${res.status}: ${await res.text()}`);
      const data = await res.json();
      const flags = {}, missing = [];
      for (const [k] of TIER_A_FLAGS) {
        const v = data?.answers?.[k]?.noul;
        if (typeof v === 'number') flags[k] = v; else { flags[k] = null; missing.push(k); }
      }
      tp.laya_decision = { flags, missing, latency_ms: ms };
      if (missing.length) telemetry.errors.push({ tp_id: tp.tp_id, error: `answers missing: ${missing.join(', ')}` });
    } catch (err) {
      telemetry.errors.push({ tp_id: tp.tp_id, error: err.message });
      tp.laya_decision = { failed: true, error: err.message, latency_ms: Date.now() - callStart };
    }
    onProgress?.(i + 1, temporalPoints.length);
  }
  return telemetry;
}
