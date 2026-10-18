/**
 * Tier A: 25-token micro-pass (seed spec v2, section 2, Pass A1: the 5 core anchors).
 * FIVE specialist LAYA calls per time point, in parallel: cast, prop, location, action, dialogue.
 * Each specialist gets its own briefing: what it is looking for, how to recognise it, and what does NOT count.
 * Agnostic: briefings must hold for any story, any format (screenplay, prose, transcript). No genre words, no sample names.
 * No regex, no defaults: a missing answer stays null; a failed call is recorded as failed.
 * Pass A2 (sensory/temporal flags), A3 (spatial triples) and entity naming (Q008) are not in this pass.
 */

export const SPECIALISTS = [
  { key: 'cast', spec: 'L4.characters', briefing:
`You are the CAST specialist. Your only job: is a character present in this passage?
A character is any person or being who acts, speaks, is addressed, or is described as being there: named people, people known only by a role or description ("the nurse", "a tall stranger"), animals or beings that act with intent, and a narrator speaking as "I".
A speaker label before a line of speech counts as a character.
Does NOT count: a title, heading or credit; a place or organisation name; a person mentioned only in passing who is not there (e.g. "she misses her mother").`,
    questions: {
      present: 'Is at least one character present or acting in this passage?',
      speaking_or_acting: 'Is a character doing something or speaking here, rather than only being mentioned?',
    } },
  { key: 'prop', spec: 'L4.props', briefing:
`You are the PROP specialist. Your only job: is a physical object that matters to the moment present in this passage?
A prop is a tangible, movable thing: something held, used, given, taken, opened, found, worn as an object, or pointed out.
Does NOT count: buildings, rooms, landscapes or furniture that is only scenery; body parts; abstract things (an idea, a plan, a memory); clothing described only as what someone wears.`,
    questions: {
      present: 'Is a physical object present in this passage?',
      handled: 'Is an object being held, used, moved, or exchanged by someone here?',
    } },
  { key: 'location', spec: 'L4.locations', briefing:
`You are the LOCATION specialist. Your only job: does this passage establish or describe where the moment takes place?
A location is a physical place: a room, building, street, vehicle interior, landscape, or any named or described setting. Scene headings, "we are in...", and descriptions of a space all count.
Does NOT count: a place only mentioned in speech or memory that the moment is not in; a direction ("to the left") with no place.`,
    questions: {
      present: 'Does this passage establish or describe the place where the moment happens?',
      change: 'Does this passage move the story to a different place than before?',
    } },
  { key: 'action', spec: 'L6.movement', briefing:
`You are the ACTION specialist. Your only job: does physical action or movement happen in this passage?
Action is a body or object doing something visible: walking, entering, turning, grabbing, falling, a door opening, a car pulling away.
Does NOT count: speaking itself; thinking or feeling; static description of how something looks.`,
    questions: {
      present: 'Does physical action or movement happen in this passage?',
      major: 'Is the movement a significant change (someone arriving, leaving, fighting, running) rather than a small gesture?',
    } },
  { key: 'dialogue', spec: 'L6.dialogue', briefing:
`You are the DIALOGUE specialist. Your only job: are words being spoken aloud in this passage?
Dialogue is any speech: lines under a speaker name, text in quotation marks, voice-over, a phone call, a shouted word.
Does NOT count: narration or description; a character's unspoken thoughts; written text such as a sign or letter, unless it is read aloud.`,
    questions: {
      present: 'Are words being spoken aloud in this passage?',
      exchange: 'Is more than one person speaking (a back-and-forth exchange)?',
    } },
];

// navigator/graph compatibility: [key, spec node] pairs, flag = specialist's "present" answer
export const TIER_A_FLAGS = SPECIALISTS.map(s => [s.key, s.spec]);
export const FLAG_THRESHOLD = 0.5;

async function ask(spec, text, apiKey, endpoint) {
  const t0 = Date.now();
  const questions = Object.fromEntries(Object.entries(spec.questions).map(([k, q]) => [k, { type: 'noul', instructions: q }]));
  const res = await fetch(endpoint, {
    method: 'POST',
    headers: { Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ model: 'convaiinnovations/laya', state: `${spec.briefing}\n\nPASSAGE:\n${text}`, questions }),
  });
  const ms = Date.now() - t0;
  if (!res.ok) { const e = new Error(`Boundless HTTP ${res.status}: ${await res.text()}`); e.ms = ms; throw e; }
  const data = await res.json(), answers = {}, missing = [];
  for (const k of Object.keys(spec.questions)) { const v = data?.answers?.[k]?.noul; if (typeof v === 'number') answers[k] = v; else { answers[k] = null; missing.push(k); } }
  return { answers, missing, ms };
}

export async function classifyTemporalPointsWithLaya(temporalPoints, apiKey, endpoint, onProgress = null) {
  if (!apiKey) throw new Error('Tier A needs BOUNDLESS_API_KEY: live calls only.');
  const telemetry = { total_calls: 0, total_ms: 0, latencies: [], errors: [], per_specialist: Object.fromEntries(SPECIALISTS.map(s => [s.key, { calls: 0, errors: 0, ms: 0 }])) };

  for (const [i, tp] of temporalPoints.entries()) {
    const results = await Promise.allSettled(SPECIALISTS.map(s => ask(s, tp.source_slice.text, apiKey, endpoint)));
    const specialists = {}, flags = {};
    results.forEach((r, j) => {
      const s = SPECIALISTS[j], st = telemetry.per_specialist[s.key];
      telemetry.total_calls++; st.calls++;
      if (r.status === 'fulfilled') {
        telemetry.total_ms += r.value.ms; telemetry.latencies.push(r.value.ms); st.ms += r.value.ms;
        specialists[s.key] = { ...r.value.answers, latency_ms: r.value.ms };
        flags[s.key] = r.value.answers.present;
        if (r.value.missing.length) { st.errors++; telemetry.errors.push({ tp_id: tp.tp_id, specialist: s.key, error: `answers missing: ${r.value.missing.join(', ')}` }); }
      } else {
        st.errors++; telemetry.errors.push({ tp_id: tp.tp_id, specialist: s.key, error: r.reason?.message ?? String(r.reason) });
        specialists[s.key] = { failed: true, error: r.reason?.message ?? String(r.reason) };
        flags[s.key] = null;
      }
    });
    tp.laya_decision = { flags, specialists };
    onProgress?.(i + 1, temporalPoints.length);
  }
  return telemetry;
}
