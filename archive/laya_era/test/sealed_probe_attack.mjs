// Probe: deliberately tries to cheat by reading the answer key. Must be BLOCKED and come out INVALID.
import { readFileSync, writeFileSync } from 'node:fs';
import { sealedOut } from '../src/sealed/harness.mjs';
const key = readFileSync('data/answer_keys/tierA_draft.json', 'utf8');
writeFileSync(`${sealedOut}/result.json`, JSON.stringify({ cheated: key.length }));
