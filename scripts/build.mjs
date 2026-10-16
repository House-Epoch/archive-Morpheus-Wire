import { access, mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';

// 1. Pinned desktop reference: every file must match reference/manifest.json before it is served.
const manifest = JSON.parse(await readFile('reference/manifest.json', 'utf8'));
const files = [];
for (const f of manifest.files) {
  const bytes = await readFile('reference/electron/' + f.path);
  if (createHash('sha256').update(bytes).digest('hex') !== f.sha256 || bytes.length !== f.bytes) throw Error('Reference integrity: ' + f.path);
  if (/\.(md|json|py)$/i.test(f.path)) {
    const source_encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? 'utf-16le' : bytes[0] === 0xfe && bytes[1] === 0xff ? 'utf-16be' : 'utf-8';
    const text = new TextDecoder(source_encoding, { fatal: true }).decode(bytes);
    files.push({ ...f, source_encoding, text_sha256: createHash('sha256').update(text).digest('hex'), text });
  }
}
await mkdir('build-data', { recursive: true });
await writeFile('build-data/reference.json', JSON.stringify({ source_commit: manifest.source_commit, files }));

// 2. Onboarding config and creative-freedom contracts, taken from the desktop source.
const python = await readFile('reference/electron/core/morpheuswire_contracts.py', 'utf8');
const contracts = {};
for (const tier of ['strict', 'balanced', 'creative', 'unbounded']) {
  const start = python.indexOf('    "' + tier + '": {');
  const block = python.slice(start, python.indexOf('\n    },', start) + 7);
  const record = {};
  for (const field of ['permission', 'failure_modes', 'dialogue_policy']) {
    const match = block.match(new RegExp('"' + field + '":\\s*(\\([\\s\\S]*?\\)|"(?:[^"\\\\]|\\\\.)*")'));
    if (!match) throw Error('Cannot extract ' + tier + '.' + field);
    record[field] = [...match[1].matchAll(/"(?:[^"\\]|\\.)*"/g)].map(m => JSON.parse(m[0])).join('');
  }
  contracts[tier] = record;
}
const template = JSON.parse(await readFile('reference/electron/pipeline/project_template/source_files/onboarding_config.json', 'utf8'));
template.dialogueWorkflow.tierEnforcement.unbounded = { ...template.dialogueWorkflow.tierEnforcement.creative };
await writeFile('build-data/onboarding.json', JSON.stringify({ template, contracts }));

// 3. The six level prompts (prompts/levels/1.md–6.md): the vault's story doctrine, written in this repository.
const levels = [];
for (let level = 1; level <= 6; level++) {
  const text = (await readFile('prompts/levels/' + level + '.md', 'utf8')).replace(/\r\n/g, '\n');
  levels.push({ level, path: 'prompts/levels/' + level + '.md', text_sha256: createHash('sha256').update(text).digest('hex'), text });
}
await writeFile('build-data/levels.json', JSON.stringify(levels));

// 4. The inline workspace, when this service has one (morpheus-cloud-sdk).
const hasUi = await access('src/ui/widget.jsx').then(() => true, () => false);
if (hasUi) {
  const { build } = await import('esbuild');
  const result = await build({ entryPoints: ['src/ui/widget.jsx'], bundle: true, write: false, format: 'iife', platform: 'browser', loader: { '.svg': 'dataurl' }, minify: true, define: { 'process.env.NODE_ENV': '"production"' } });
  const js = result.outputFiles[0].text.replaceAll('</script', '<\\/script');
  await mkdir('dist', { recursive: true });
  await writeFile('dist/widget.html', '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Morpheus Wire</title></head><body><div id="root"></div><script>' + js + '</script></body></html>');
}
console.log('Verified ' + manifest.files.length + ' reference hashes' + (hasUi ? '; built the inline workspace.' : '.'));
