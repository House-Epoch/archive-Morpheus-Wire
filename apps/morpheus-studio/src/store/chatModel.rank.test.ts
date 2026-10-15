import { describe, expect, it } from 'vitest';
import { rankProviders } from './chatModel';

const provider = (providerId: string, installed: boolean) =>
  ({ providerId, label: providerId, installed, models: [{ modelId: `${providerId}-m`, label: 'm' }], efforts: [] }) as unknown as DirectorChatProvider;

describe('rankProviders', () => {
  it('lists connected CLIs first and greys out the rest with a reason', () => {
    const ranked = rankProviders(
      [provider('agy', false), provider('claude', true), provider('higgs', true), provider('codex', true)],
      { claude: true, higgs: false, codex: null },
    );
    expect(ranked.map((r) => [r.provider.providerId, r.connected, r.reason])).toEqual([
      ['claude', true, ''],
      ['codex', true, ''], // sign-in unknown still counts as connected
      ['agy', false, 'Not installed'],
      ['higgs', false, 'Signed out'],
    ]);
  });

  it('never offers a coming-soon CLI, even installed and signed in', () => {
    const ranked = rankProviders([provider('grok', true), provider('kimi', true), provider('claude', true)], { grok: true, kimi: true, claude: true });
    expect(ranked.map((r) => [r.provider.providerId, r.connected, r.reason])).toEqual([
      ['claude', true, ''],
      ['grok', false, 'Coming soon'],
      ['kimi', false, 'Coming soon'],
    ]);
  });
});
