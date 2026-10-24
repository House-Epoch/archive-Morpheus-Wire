// Directive 72b: the raw answer of every model call, one JSON line per call, appended to answers.jsonl so later gate and prompt
// comparisons can REPLAY the same answers with no new model call. Logging only: nothing here changes a prompt, a parse or a write.
// A run's config carries `answersLog` ({stage, job, model, answer} => void); the call sites (tieredCall in skill/schema.mjs and the
// direct asks in pregraph.mjs, stage2-modes.mjs) call it right after the raw answer arrives, before any parsing.
import { appendFileSync, mkdirSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import path from 'node:path';

/** Appends one line {at, run, call_id, stage, job, model, answer}. answer is the raw text as the model returned it. Never throws. */
export function appendAnswer(file, { run = null, call_id = randomUUID(), stage, job = null, model = null, answer }) {
  try {
    mkdirSync(path.dirname(file), { recursive: true });
    appendFileSync(file, JSON.stringify({ at: new Date().toISOString(), run, call_id, stage, job, model, answer }) + '\n', 'utf8');
  } catch (error) {
    console.warn('answers.jsonl not written (' + String(error?.message ?? error) + ')');
  }
}

/** The logger a run's config carries: config.answersLog(entry) appends the entry to `file` for `run` (the project id). */
export const answersLogFor = (file, run) => entry => appendAnswer(file, { run, ...entry });

/** Binding CLI runs: the records file's own prefix, .records.jsonl -> .answers.jsonl (same directory). */
export const answersFileOf = recordsFile => recordsFile.replace(/\.records\.jsonl$/, '.answers.jsonl');

/** Server-run stages: one file per project inside the answers directory (ANSWERS_LOG_DIR, else FILE_DIR/answers). */
export const answersFileForProject = (project, dir) => path.join(dir, `${project}.answers.jsonl`);

/** Graph Note stage names as the answers file names them: graph_note_postman -> postman, graph_note_L3 -> specialist_L3. */
export const answerStage = s => s === 'graph_note_postman' ? 'postman' : String(s).replace(/^graph_note_(L[1-6])$/, 'specialist_$1');
