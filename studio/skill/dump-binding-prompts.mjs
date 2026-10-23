// Writes every binding system prompt, exactly as sent to the model, to the folder given as argv[2] (one .md per call type).
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { bindingPrompts } from './binding.mjs';

const dir = process.argv[2];
if (!dir) { console.error('usage: node dump-binding-prompts.mjs <folder>'); process.exit(1); }
mkdirSync(dir, { recursive: true });
const prompts = bindingPrompts();
for (const [name, text] of Object.entries(prompts)) writeFileSync(path.join(dir, name + '.md'), text + '\n');
console.log(`wrote ${Object.keys(prompts).length} prompts to ${path.resolve(dir)}`);
