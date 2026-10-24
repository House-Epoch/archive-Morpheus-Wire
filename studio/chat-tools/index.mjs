// Discovers the per-skill chat tool modules in this folder. Each module (name.mjs) exports TOOLS in the same shape as the entries
// in studio/tools.mjs: [{ name, description, params, handler(ctx, args) }]. Files are read in name order; index.mjs and the
// *.test.mjs files are not tool modules. Nothing here imports studio/tools.mjs or studio/server.mjs (no cycle).
import { readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const files = readdirSync(HERE).filter(f => f.endsWith('.mjs') && f !== 'index.mjs' && !f.endsWith('.test.mjs')).sort();
const modules = await Promise.all(files.map(f => import(pathToFileURL(path.join(HERE, f)).href)));
modules.forEach((mod, i) => { if (!Array.isArray(mod.TOOLS)) throw new Error(files[i] + ' exports no TOOLS'); });

export const CHAT_SKILL_TOOLS = modules.flatMap(mod => mod.TOOLS);
