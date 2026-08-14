import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

describe('boot watchdog portal contract', () => {
  it('recognizes the intentional full-screen loader as a successful React render', () => {
    const root = join(__dirname, '..', '..');
    const html = readFileSync(join(root, 'index.html'), 'utf8');
    const loader = readFileSync(join(root, 'src', 'components', 'LoadingScreen.tsx'), 'utf8');

    expect(loader).toContain('data-morpheus-app-rendered="loading"');
    expect(html).toContain("document.querySelector('[data-morpheus-app-rendered]')");
  });
});
