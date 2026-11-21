// Chat tool `skill`: a skill's steps (Tier 2) on first use, and the entry call of the runnable skills.
// When studio/skills and studio/chat-skills are removed (MCP-backed mode), Default dirs serve MCP_SKILL_STEPS
// and dispatch runnable skills to ../graph-edit-mcp.mjs at call time. Nothing here imports tools.mjs or server.mjs.
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { obj } from '../tool-helpers.mjs';

export const SKILL_NAMES = ['story-first', 'pre-graph', 'graph-note', 'graph-edit', 'add-source', 'create-cover', 'fill-media-fields', 'suggest-states',
  'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'build-storyboard',
  'review-references', 'review-storyboard', 'graph-enrichment', 'directing-craft', 'intake', 'story-delta'];

const PICTURE = {
  'generate-cast-references': { fn: 'generateCastReferences', use: 'wave references' },
  'generate-location-references': { fn: 'generateLocationReferences', use: 'wave references' },
  'generate-prop-references': { fn: 'generatePropReferences', use: 'wave references' },
  'make-references': { fn: 'makeReferences', use: 'wave references' },
  'suggest-states': { fn: 'suggestStates', use: 'states' },
  'build-storyboard': { fn: 'buildStoryboard', use: 'wave storyboards' },
};

const RUNNABLE = {
  ...PICTURE, 'graph-edit': { fn: 'graphEdit' }, 'graph-enrichment': { fn: 'graphEnrichment' },
  'review-references': { fn: 'reviewReferences', dir: 'make-references' },
  'review-storyboard': { fn: 'reviewStoryboard', dir: 'build-storyboard' },
};
export const STEPS_CAP = 6000;
export const RUNNABLE_NAMES = Object.keys(RUNNABLE);

// Format of every step: tool(action: "a" | "b", key, key) for a tool with an action enum, tool(key, key) for one without,
// and skill(action: "run", name: "<skill>", input: { key, key }) for a skill run. Each name and action is checked against tools.mjs in skill.test.mjs.
const MCP_SKILL_STEPS = {
  'story-first': '# Story first\n\nWhen the story is thin (an idea, a mood, a few sentences), ask investigative questions before drafting or building. One question per reply.',
  'pre-graph': '# Build the graph (pre-graph)\n\n## When to use it\nBuild a story graph from a full script or an approved treatment. Story Atom runs the build; the Studio starts it and reports its progress.\n\n## Conversation-driven operation\nStart with build_graph(name, text, from_message, attached, attachment_id, project_id). Calling build_graph launches the build in a person turn - no card press is needed. A run the Studio itself resumed waits (its status says awaiting_approval) until the person says yes in words; then call build_graph(project_id, run_id) to start it. Do not start a second build. The build lands in a staging draft (staging_project_id): when its status says awaiting_review, review that draft (read it with the graph reads naming staging_project_id, correct it with graph-edit runs naming that project_id), then promote it with build_graph(run_id, promote: true) - or promote only the reviewed details with promote_nodes. Nothing counts as the story until it is promoted. Resume a stopped run with build_graph(project_id, run_id). Retry one failed task with build_graph(project_id, retry_task_key), using the key that build_graph_status gives. Check progress with build_graph_status(run_id), only when the person asks. While it builds, hold story writes.',
  'graph-note': '# Graph note (Studio chat)\n\n## When to use it\nRecord a story detail or a correction once the graph is built. Several details can go in one call.\n\n## Conversation-driven operation\nCall graph_note(action: "note", kind, text) with kind "note" for a detail or "correction" for something wrong, and report what changed from its result. For structured forms, call graph_note(action: "note", path, forms) with path "direct" (into the graph) or "inbox" (queued). Check progress with graph_note(action: "status"). Start the update loop with graph_note(action: "start") when status says it has not started. Check one note with graph_note(action: "receipt", id), where id is the note id.',
  'graph-edit': '## When to use it\nChange the Story Atom graph (name: graph-edit) once it is built: rename, merge (op fold), nest, link, unlink, retire, move, place, alias, unalias, persona or unpersona a character, place or prop, or write beats and nodes as direct forms (graph_note(action: "note", path, forms) with path "direct"). persona links an on-screen identity (node) to its performer (target): both nodes stay; give physical ("same_body" or "transformed") and revealed_at (a time point or null) when known. unpersona removes that link.\n\n## Conversation-driven operation\nRun one change at a time: skill(action: "run", name: "graph-edit", input: { op, node, target, name, relation, time_point, time_points, physical, revealed_at, reason, forms, confirm, choice, project_id }). project_id names another owned graph to edit (a staging draft under review); omit it for the open project. op is one of rename, fold, nest, link, unlink, retire, move, place, alias, unalias, persona, unpersona. For fold and retire, tell the person the plan first, and run again with confirm set to true only after their yes in the next message. If the result asks which one they mean, ask in plain words, then run again with choice set to their answer. For a shape that is not one op, call graph_note(action: "note", path, forms) with path "direct".',
  'add-source': '# Add source (Studio chat)\n\n## When to use it\nAdd new pages or a new scene to a built story graph.\n\n## Conversation-driven operation\nCall add_source(action: "suggest", text, name, attached, attachment_id) with the new pages only. suggest writes nothing: tell the person where it fits. Once they have explicitly agreed, call add_source(action: "confirm", after) with the time point they confirmed as after. Check progress with add_source(action: "status"), and stop with add_source(action: "cancel").',
  'intake': '# Intake (questionnaire)\n\n## When to use it\nA new project, or a new output for a story: before anything is built, lock the four pillars the workspace stands on — what we make (a video, a comic, a trailer, a music video), its shape (aspect), its scope (the whole story or one scene; a target length), and its style (the medium and look family). This is the questionnaire the frozen intake ran, as a conversation.\n\n## Conversation-driven operation\nRead the selected workspace first (workspace(action: "select") shows what is already set); never re-ask a pillar the person already supplied. In build-with-me mode, take one pillar per reply: propose one named option for the missing pillar and ask to confirm or change it, then save the confirmed value at once (workspace(action: "create") for what we make, workspace(action: "aspect") for the shape, workspace(action: "style") for the style). In just-make-it mode, lock the pillars from what the person already said, choose plain defaults for the rest (the full story, the usual shape for the format, the style their words point to), save them the same way, and say what you locked in the reply. Changing a pillar on a set workspace starts a new workspace: say so before you change it.',
  'story-delta': '# Story delta (propose a change)\n\n## When to use it\nThe person wants a built story changed: a scene added, a detail corrected, a character folded into another, a place moved. Treat the change as one delta: what is added or changed, and where it lands in the story.\n\n## Conversation-driven operation\nState the delta in plain words first: the change, the place it lands, and what it touches. For new pages or a new scene, run the delta through add_source(action: "suggest", text, name): suggest writes nothing and says where it fits. For a rename, fold, retire or move, run it through the graph-edit skill (the op, the node it lands on, the reason) without confirm: the plan comes back first. For a detail or a correction, graph_note(action: "note", kind, text) is the delta itself. In build-with-me mode, wait for the person to agree, then apply: add_source(action: "confirm", after) with the confirmed time point, or the graph-edit run again with confirm set to true. In just-make-it mode, apply the delta in the same turn and report it as done, naming what changed. A correction stale-marks the media made from the old state: say which pictures or frames went stale, in story words.',
  'create-cover': '# Create cover\n\n## When to use it\nGather the look settings, lock the Style Reference, then make the project cover.\n\n## Conversation-driven operation\nUse cover(action: "plan" | "hold" | "held" | "progress" | "match" | "sketch" | "set" | "style_ref", name, fields, text, choices, media_id, explore_id, role). plan: the gaps still open. hold: park an answer while the story builds; held lists the parked answers, and match pairs them with the fields they answer. progress: new names. sketch: cover options; set: the one the person picked. style_ref: lock a picked look (explore_id) as the Style Reference.',
  'fill-media-fields': '## When to use it\nFill the picture details a character, place or prop needs before its picture: appearance, outfit, atmosphere.\n\n## Conversation-driven operation\nCall fill_fields(action: "check" | "explore" | "write" | "receipt", node, fields, options, explore_id, note_id). check: what is still missing. explore: sketches of the node from the story, one picked with explore_id. write: the details the person confirmed, saved through Graph Note. receipt: the outcome of a write, by note_id.',
  'suggest-states': '## When to use it\nSuggest, accept, decline, confirm, drop, add or swap the looks (states) of characters, props and places once the graph is complete. The person chooses in plain words; never read ids aloud.\n\n## Conversation-driven operation\nFor direct calls use states(action: "list" | "suggest" | "accept" | "decline" | "confirm" | "drop" | "add" | "swap", project_id, suggestions, decide, states, state, of_node, differences, time_points). Through the skill: skill(action: "run", name: "suggest-states", input: { project_id, action, suggestions, decide, states, state, of_node, differences, time_points }). accept and decline take suggestions; confirm and drop take states; add takes of_node, differences and time_points; swap takes state and differences.',
  'generate-cast-references': '## When to use it\nGenerate the 7-angle cast reference turnarounds for the chosen cast nodes.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-cast-references", input: { project_id, cast }). The wave runs at once, on the provider selected in the person\'s account. Read its results with review(action: "results", project_id, wave_id).',
  'generate-location-references': '## When to use it\nGenerate reference plates for places: dollhouse, perspective and top-down views.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-location-references", input: { project_id, locations, grounding }). grounding is optional: one entry per place with its top_down, left or right media ids. The wave runs at once, on the provider selected in the person\'s account. Read its results with review(action: "results", project_id, wave_id).',
  'generate-prop-references': '## When to use it\nGenerate isolated 1:1 prop reference images and their state grids.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-prop-references", input: { project_id, props }). The wave runs at once, on the provider selected in the person\'s account. Read its results with review(action: "results", project_id, wave_id).',
  'make-references': '## When to use it\nGenerate the reference sheets for cast, locations and props in one pass, once the look is set.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "make-references", input: { project_id, workspace_id, nodes, exclude, grounding }). nodes limits the pass and exclude skips named items. grounding is optional: one entry per node with its top_down, left or right media ids. The wave runs at once, on the provider selected in the person\'s account. Read its results with review(action: "results", project_id, wave_id).\nFor craft, load skill directing-craft.',
  'build-storyboard': '## When to use it\nMake a board\'s storyboard frames. A board is the unit a clip is made from and holds 1 to 6 frames (no fixed size). Its frames are made one at a time, each in continuity with the last kept frame.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "build-storyboard", input: { project_id, workspace_id, time_points, exclude, grounding }). grounding is optional: one entry per time point with a media_id. The wave runs at once, on the provider selected in the person\'s account. Review each frame with the person (review-storyboard) as it lands; the next frame follows the last kept one.\nFor craft, load skill directing-craft.',
  'review-references': '# Review references\n\n## When to use it\nJudge a finished reference wave with the person: keep or redo each item.\n\n## Conversation-driven operation\nRead the finished results with review(action: "results", project_id, wave_id). Record the person\'s decisions with skill(action: "run", name: "review-references", input: { project_id, action: "submit", wave_id, decisions }), where each decision is { item, decision: "keep" | "redo", note }. Rejected items are redone in a wave that runs at once.',
  'review-storyboard': '# Review storyboard\n\n## When to use it\nJudge the finished storyboard frames with the person: keep or redo each one. Video follows only once the frames are kept.\n\n## Conversation-driven operation\nRead the finished results with review(action: "results", project_id, wave_id). Record the person\'s decisions with skill(action: "run", name: "review-storyboard", input: { project_id, action: "submit", wave_id, decisions }), where each decision is { item, decision: "keep" | "redo", note }. A rejected frame is made again in a wave that runs at once, continuing from the last kept frame.\nFor craft, load skill directing-craft.',
  'graph-enrichment': '## When to use it\nEnrich character, location and story fields across the graph through Story Atom.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "graph-enrichment", input: { action, force, project_id }). action is "start" to begin the enrichment or "status" to report its run. Use force only when the person asks to run a finished enrichment again.',
  'directing-craft': '# Directing craft\n\n## When to use it\nBefore a frame, a reference or a picture prompt is made, and when reviewing one with the person. This is advice to shape the picture, not a checklist.\n\n## Craft\n- Candid stills: prefer moments inside the world over posed, camera-facing portraits or symmetrical poster shots, unless the story breaks the fourth wall. Three-quarter, profile, over-the-shoulder, low or high oblique and environmental views work best when eyelines, posture and weight engage the other people, the props and the space.\n- Choreography: give each character an entry, a path across the space and contact with a prop or the ground. Keep each camera placed so screen direction holds across cuts: stay on one side of the 180-degree axis unless a cut crosses it on purpose.\n- Depth and light: layer foreground, midground and background. Motivate the light from a real source in the scene, with its direction, colour temperature, weather and how surfaces answer it (rain on oilskin, neon on wet stone, dust in a shaft of sun). Light and palette belong to the scene.\n- Physicality over adjectives: show a feeling as body mechanics: parted lips from laboured breath, a planted boot turning a weight shift, fingers tightening on a parcel, a glance held before a line.\n- A clip is one contained scene: aim for about 30 seconds, never under about 4, ending at a narrative seam such as a new place, a time jump, a turn of the arc or a musical section. Place every story beat that fits inside its timeline, with timecodes.\n- Six visual anchors across that span: establishing (a wide or oblique view that fixes geography, light and first movement); approach (a medium or tracking view along the character\'s path); exchange (an over-the-shoulder or close view of the first key line or effort); escalation (a low, high or rear three-quarter angle at the turn, the prop or the shift in tension); climax (a high oblique, reverse or close view of the decisive weight transfer or line); landing (a close or resolving frame holding the exit posture and gaze that hands to the next clip).\n- Dialogue on and off screen: when a speaker\'s face or mouth is visible, give the exact line and its delivery so the lips match it. For a cutaway, an insert or a narrator over picture, mark the sound off-screen and keep on-screen mouths closed.\n- Music: cut clips and camera moves on musical bars, drops and section changes. Mute native sound on performance or montage clips when the music track carries the audio.\n- Style words first: open every picture prompt with the style\'s power words. Live action opens with "live action, real life", then lens, film stock and texture. 3D opens with "3D computer generated graphic art, unreal video game asset render". Anime opens with "anime", then its sub-genre and tone. 2D animation, claymation and western comic open with their own names. Lighting, palette and time of day come after, in the scene.\n- Fix one window, not the whole clip: when a rendered clip is right except one moment (an actor swap, a prop, a gesture or a line), find its exact start and end seconds, re-render only that window with the replacement reference and splice it back. Re-rendering the whole clip can change what already works.',
};

function plain(text) {
  return text.replace(/\r\n?/g, '\n').replace(/^---\n[\s\S]*?\n---\n/, '').replace(/[ \t]+$/gm, '').trim();
}

function sections(text, wanted) {
  const out = [];
  let on = false;
  for (const line of plain(text).split('\n')) {
    if (/^## /.test(line)) on = wanted.includes(line.slice(3).trim());
    if (on) out.push(line);
  }
  return out.join('\n').trim();
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_DIRS = { chatSkillsDir: path.join(HERE, '..', 'chat-skills'), skillsDir: path.join(HERE, '..', 'skills') };

function isDefaultDirs(dirs) {
  return dirs === DEFAULT_DIRS || (dirs?.chatSkillsDir === DEFAULT_DIRS.chatSkillsDir && dirs?.skillsDir === DEFAULT_DIRS.skillsDir);
}

function stepsOf(name, dirs) {
  const note = path.join(dirs.chatSkillsDir, name + '.md');
  if (existsSync(note)) return plain(readFileSync(note, 'utf8'));
  const md = path.join(dirs.skillsDir, name, 'SKILL.md');
  if (existsSync(md)) {
    const steps = sections(readFileSync(md, 'utf8'), ['When to use it', 'Conversation-driven operation']);
    if (steps) return steps;
  }
  if (isDefaultDirs(dirs) || dirs?.skillsDir === DEFAULT_DIRS.skillsDir) return MCP_SKILL_STEPS[name] ?? null;
  return null;
}

const notYet = name => ({ available: false, use: PICTURE[name]?.use ?? null, tell: null });

export function skillTool(dirs = DEFAULT_DIRS) {
  return {
    name: 'skill',
    description: 'Skill steps: load before a skill\'s first use, then follow them. run: picture skills, graph-edit, graph-enrichment, review-references, review-storyboard.',
    params: obj({
      action: { type: 'string', enum: ['load', 'run'] },
      name: { type: 'string', maxLength: 60 },
      input: { type: 'object' },
    }, ['action', 'name']),
    async handler(ctx, a) {
      const name = a.name;
      if (a.action === 'load') {
        if (!SKILL_NAMES.includes(name)) throw new Error('unknown_skill');
        const steps = stepsOf(name, dirs);
        if (steps === null) return notYet(name);
        return { name, steps: steps.slice(0, STEPS_CAP), tell: null };
      }
      const spec = RUNNABLE[name];
      if (!spec) throw new Error('not_runnable');
      const file = path.join(dirs.skillsDir, spec.dir ?? name, 'index.mjs');
      if (existsSync(file)) {
        const mod = await import(pathToFileURL(file).href);
        if (typeof mod[spec.fn] !== 'function') throw new Error('no_entry');
        return mod[spec.fn]({ ...(a.input ?? {}), ctx });
      }
      if (isDefaultDirs(dirs)) {
        const mod = await import('../graph-edit-mcp.mjs');
        if (typeof mod[spec.fn] !== 'function') throw new Error('no_entry');
        return mod[spec.fn]({ ...(a.input ?? {}), ctx });
      }
      return notYet(name);
    },
  };
}

export const TOOLS = [skillTool(DEFAULT_DIRS)];
