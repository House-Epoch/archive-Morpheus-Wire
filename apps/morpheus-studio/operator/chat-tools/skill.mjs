// Chat tool `skill`: a skill's steps (Tier 2) on first use, and the entry call of the six picture skills.
// load: studio/chat-skills/<name>.md, else the "When to use it" and "Conversation-driven operation" sections of
// studio/skills/<name>/SKILL.md, else (picture skills only) "not available yet". run: only the six picture skills, through
// their index.mjs, imported at call time. Nothing here imports tools.mjs or server.mjs (no cycle).
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { obj } from '../tool-helpers.mjs';

export const SKILL_NAMES = ['story-first', 'pre-graph', 'graph-note', 'graph-edit', 'add-source', 'create-cover', 'fill-media-fields', 'suggest-states',
  'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'build-storyboard',
  'review-references', 'review-storyboard', 'graph-enrichment'];

// The six picture skills: the entry function in their index.mjs, and the existing tool they run through while the folder is missing.
const PICTURE = {
  'generate-cast-references': { fn: 'generateCastReferences', use: 'wave references' },
  'generate-location-references': { fn: 'generateLocationReferences', use: 'wave references' },
  'generate-prop-references': { fn: 'generatePropReferences', use: 'wave references' },
  'make-references': { fn: 'makeReferences', use: 'wave references' },
  'suggest-states': { fn: 'suggestStates', use: 'states' },
  'build-storyboard': { fn: 'buildStoryboard', use: 'wave storyboards' },
};
// What the skill tool can run: the six picture skills, graph-edit (its entry in skills/graph-edit/index.mjs), graph-enrichment (start or status, entry in skills/graph-enrichment/index.mjs), and the review of a
// finished wave (the entries beside make-references and build-storyboard; `dir` is the folder that holds them).
const RUNNABLE = {
  ...PICTURE, 'graph-edit': { fn: 'graphEdit' }, 'graph-enrichment': { fn: 'graphEnrichment' },
  'review-references': { fn: 'reviewReferences', dir: 'make-references' },
  'review-storyboard': { fn: 'reviewStoryboard', dir: 'build-storyboard' },
};
export const STEPS_CAP = 6000;

/** A note or SKILL.md text without its YAML frontmatter, with CRLF normalized and trailing spaces removed. */
function plain(text) {
  return text.replace(/\r\n?/g, '\n').replace(/^---\n[\s\S]*?\n---\n/, '').replace(/[ \t]+$/gm, '').trim();
}

/** The named "## " sections of a SKILL.md, in document order, each from its heading to the next "## " heading. */
function sections(text, wanted) {
  const out = [];
  let on = false;
  for (const line of plain(text).split('\n')) {
    if (/^## /.test(line)) on = wanted.includes(line.slice(3).trim());
    if (on) out.push(line);
  }
  return out.join('\n').trim();
}

/** Tier 2 steps for one skill, or null when no source has them. */
function stepsOf(name, dirs) {
  const note = path.join(dirs.chatSkillsDir, name + '.md');
  if (existsSync(note)) return plain(readFileSync(note, 'utf8'));
  const md = path.join(dirs.skillsDir, name, 'SKILL.md');
  if (existsSync(md)) {
    const steps = sections(readFileSync(md, 'utf8'), ['When to use it', 'Conversation-driven operation']);
    if (steps) return steps;
  }
  return null;
}

const notYet = name => ({ available: false, use: PICTURE[name]?.use ?? null, tell: null });

/**
 * The `skill` tool. The folders are parameters so tests can point at temp dirs; the module's TOOLS uses the real ones.
 * Errors are thrown with a plain code (unknown_skill, not_runnable, no_entry), which runTool turns into a failed result.
 */
export function skillTool(dirs) {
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
      if (!existsSync(file)) return notYet(name);
      const mod = await import(pathToFileURL(file).href);
      if (typeof mod[spec.fn] !== 'function') throw new Error('no_entry');
      // ctx is set last, so the model's input can never replace the Studio's own context.
      return mod[spec.fn]({ ...(a.input ?? {}), ctx });
    },
  };
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const TOOLS = [skillTool({ chatSkillsDir: path.join(HERE, '..', 'chat-skills'), skillsDir: path.join(HERE, '..', 'skills') })];
