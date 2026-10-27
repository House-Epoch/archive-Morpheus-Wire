// Writes the chat agent's full prompt (system message, opening prompt, Now line per phase, final-reply instruction, tools) to
// .data-loop/CHAT-PROMPT.md. node handoff/scripts/render-prompt.mjs [--watch]  (--watch re-renders when the chat files change)
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const OUT = path.join(root, '.data-loop', 'CHAT-PROMPT.md');
const PHASES = ['STORY', 'GRAPH_WAIT', 'GRAPH_BUILD', 'UNFINISHED', 'FINISHED', 'COVER'];

async function render() {
  const bust = '?t=' + Date.now();
  const chat = await import(pathToFileURL(path.join(root, 'studio/chat.mjs')).href + bust);
  const tools = await import(pathToFileURL(path.join(root, 'studio/tools.mjs')).href + bust);
  const sys = chat.SYSTEM('project_example', Object.keys(tools.SKILLS), '', { now: chat.phaseOf({ project: 'project_example', timePoints: 0 }) });
  const lines = [`# Studio chat agent prompt (${chat.PROMPT_VERSION})`, '', `_Rendered ${new Date().toLocaleString()} from studio/chat.mjs and studio/tools.mjs._`, ''];
  lines.push('## System message (open project, STORY phase)', '', '```text', sys, '```', '');
  if (chat.OPEN_SYSTEM) lines.push('## Opening message prompt', '', '```text', chat.OPEN_SYSTEM, '```', '');
  lines.push('## The Now line by phase', '', '| Phase | Now line | Tools |', '|---|---|---|');
  const states = { STORY: { project: 'p', timePoints: 0 }, GRAPH_WAIT: { project: 'p', build: { project: 'p', status: 'awaiting_approval' } }, GRAPH_BUILD: { project: 'p', build: { project: 'p', status: 'running' } }, UNFINISHED: { project: 'p', unfinished: true }, FINISHED: { project: 'p', finished: true }, COVER: { project: 'p', timePoints: 10 } };
  for (const k of PHASES) {
    let line = '?', names = '(all)';
    try { line = chat.phaseOf(states[k]); } catch { /* shown as ? */ }
    try { names = tools.toolsFor(k).map(t => t.name).join(', '); } catch { /* all tools */ }
    lines.push(`| ${k} | ${String(line).replace(/\|/g, '/')} | ${names} |`);
  }
  lines.push('', '## Final-reply instruction', '', '```text', chat.FINAL_REPLY, '```', '', '## Tools', '');
  for (const t of tools.modelTools()) {
    const f = t.function;
    lines.push(`### ${f.name}`, '', f.description ?? '', '', '```json', JSON.stringify(f.parameters ?? {}, null, 1), '```', '');
  }
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, lines.join('\n'));
  console.log('rendered', OUT, new Date().toLocaleTimeString());
}

await render();
if (process.argv.includes('--watch')) {
  let timer = null;
  const again = () => { clearTimeout(timer); timer = setTimeout(() => render().catch(e => console.error('render failed', e.message)), 300); };
  for (const p of ['studio/chat.mjs', 'studio/tools.mjs', 'studio/chat-tools', 'studio/chat-skills', 'studio/skills']) fs.watch(path.join(root, p), { recursive: true }, again);
}
