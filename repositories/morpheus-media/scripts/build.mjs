import { access, mkdir, writeFile } from 'node:fs/promises';

// Build the inline workspace widget when this service includes one (morpheus-cloud-sdk).
const hasUi = await access('src/ui/widget.jsx').then(() => true, () => false);
if (hasUi) {
  const { build } = await import('esbuild');
  const result = await build({
    entryPoints: ['src/ui/widget.jsx'],
    bundle: true,
    write: false,
    format: 'iife',
    platform: 'browser',
    loader: { '.svg': 'dataurl' },
    minify: true,
    define: { 'process.env.NODE_ENV': '"production"' },
  });
  const js = result.outputFiles[0].text.replaceAll('</script', '<\\/script');
  await mkdir('dist', { recursive: true });
  await writeFile('dist/widget.html', '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Morpheus Wire</title></head><body><div id="root"></div><script>' + js + '</script></body></html>');
}
console.log('Build complete' + (hasUi ? '; built the inline workspace.' : '.'));
