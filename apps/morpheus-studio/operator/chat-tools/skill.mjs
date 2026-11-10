// Chat tool `skill`: a skill's steps (Tier 2) on first use, and the entry call of the runnable skills.
// When studio/skills and studio/chat-skills are removed (MCP-backed mode), Default dirs serve MCP_SKILL_STEPS
// and dispatch runnable skills to ../graph-edit-mcp.mjs at call time. Nothing here imports tools.mjs or server.mjs.
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { obj } from '../tool-helpers.mjs';

export const SKILL_NAMES = ['story-first', 'pre-graph', 'graph-note', 'graph-edit', 'add-source', 'create-cover', 'fill-media-fields', 'suggest-states',
  'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'build-storyboard',
  'review-references', 'review-storyboard', 'graph-enrichment'];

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

const MCP_SKILL_STEPS = {
  'story-first': '# Story first\n\nWhen the story is thin (an idea, a mood, a few sentences), ask investigative questions before drafting or building. One question per reply.',
  'pre-graph': '# Build the graph (pre-graph)\n\n## When to use it\nBuild a story graph from a script or source text using build_graph (start, status, retry, resume).\n\n## Conversation-driven operation\nCall build_graph(action: "start", name, text or attachment_id). The person approves the build card.',
  'graph-note': '# Graph note (Studio chat)\n\n## When to use it\nRecord a story note or correction into the Story Atom graph using graph_note (note, receipt, status, start).\n\n## Conversation-driven operation\nCall graph_note(action: "note", kind: "note" | "correction", text) and report what changed.',
  'graph-edit': '## When to use it\nDirectly edit or author the Story Atom graph (name: graph-edit): rename, fold, nest, link, unlink, retire, move, place, alias, unalias, or write beats/nodes via story_atom_change forms.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "graph-edit", input: { op, node, target, name, relation, time_point, confirm }) or graph_note(path: "direct", forms: { ... }). For fold and retire, tell the plan first and confirm on the next turn.',
  'add-source': '# Add source (Studio chat)\n\n## When to use it\nAdd new scenes or pages to an existing story graph using add_source (suggest, submit, status, cancel).\n\n## Conversation-driven operation\nCall add_source(action: "suggest", text, name), tell the person where it fits, and call add_source(action: "submit") once confirmed.',
  'create-cover': '# Create cover\n\n## When to use it\nCreate or set the project cover and style reference image.\n\n## Conversation-driven operation\nUse cover(action: "status" | "explore" | "set" | "style_ref" | "hold" | "match").',
  'fill-media-fields': '## When to use it\nExplore or write visual look fields (appearance, outfit, atmosphere) for cast, places, props, or story world.\n\n## Conversation-driven operation\nUse fill_fields(action: "read" | "explore" | "write").',
  'suggest-states': '## When to use it\nList, suggest, accept, decline, confirm, drop, add, or swap character/prop/location states.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "suggest-states", input: { project_id, action, ... }).',
  'generate-cast-references': '## When to use it\nGenerate 7-angle cast reference turnarounds for chosen cast nodes.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-cast-references", input: { project_id, cast }). It runs at once; its cost comes back as cost_info (information only).',
  'generate-location-references': '## When to use it\nGenerate location reference plates (dollhouse, perspective icon, top-down).\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-location-references", input: { project_id, locations, grounding }). It runs at once; its cost comes back as cost_info (information only).',
  'generate-prop-references': '## When to use it\nGenerate isolated 1:1 prop reference images and state grids.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "generate-prop-references", input: { project_id, props }). It runs at once; its cost comes back as cost_info (information only).',
  'make-references': '## When to use it\nGenerate reference sheets for cast, locations, and props.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "make-references", input: { project_id, workspace_id, nodes, exclude, grounding }). It runs at once; its cost comes back as cost_info (information only).',
  'build-storyboard': '## When to use it\nGenerate storyboard frames or panels for workspace time points.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "build-storyboard", input: { project_id, workspace_id, time_points, exclude, grounding }). It runs at once; its cost comes back as cost_info (information only).',
  'review-references': '# Review references\n\nInspect finished reference wave results with wave(action: "results") or review(action: "list"), record decisions ("keep" | "redo") via review(action: "submit"), and request redo waves when needed. It runs at once; its cost comes back as cost_info (information only).',
  'review-storyboard': '# Review storyboard\n\nInspect finished storyboard wave results with wave(action: "results") or review(action: "list"), record decisions ("keep" | "redo") via review(action: "submit"), and request redo waves when needed. It runs at once; its cost comes back as cost_info (information only).',
  'graph-enrichment': '## When to use it\nEnrich character, location, and story fields across the graph via Story Atom MCP.\n\n## Conversation-driven operation\nCall skill(action: "run", name: "graph-enrichment", input: { action: "start" | "status", force }).',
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
