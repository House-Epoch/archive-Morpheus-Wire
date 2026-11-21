// TEST HARNESS entry point: the Story Atom service with the research harness attached.
// Embedding elsewhere: run story-atom/service/server.mjs directly (set SA_RUNS_DIR / SA_DATA_DIR / SA_BASE_DIR as needed).
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
process.env.SA_BASE_DIR ||= ROOT;
process.env.SA_RUNS_DIR ||= resolve(ROOT, 'records/loop');
process.env.SA_DATA_DIR ||= resolve(ROOT, 'data');
const { attach } = await import('./attach.mjs');
attach();
await import('../../story-atom/service/server.mjs');
