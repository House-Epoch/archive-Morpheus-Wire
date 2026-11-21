import { readFile } from 'node:fs/promises';

// Built by scripts/build.mjs from the pinned desktop reference (hash-checked against reference/manifest.json)
// and the six level prompts in prompts/levels/.
const load = name => readFile(new URL('../../../build-data/' + name, import.meta.url), 'utf8').then(JSON.parse);
export const reference = await load('reference.json');
export const onboarding = await load('onboarding.json');
export const levels = await load('levels.json');
