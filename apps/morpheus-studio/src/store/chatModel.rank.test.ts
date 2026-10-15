import { describe, expect, it } from 'vitest';
import { rankProviders } from './chatModel';

const provider = (providerId: string, installed: boolean) =>
  ({ providerId, label: providerId, installed, models: [{ modelId: `${providerId}-m`, label: 'm' }], efforts: [] }) as unknown as DirectorChatProvider;

describe('rankProviders', () => {
  it('lists connected CLIs first and greys out the rest with a reason', () => {
    const ranked = rankProviders(
      [provider('grok', false), provider('claude', true), provider('kimi', true), provider('codex', true)],
      { claude: true, kimi: false, codex: null },
    );
    expect(ranked.map((r) => [r.provider.providerId, r.connected, r.reason])).toEqual([
      ['claude', true, ''],
      ['codex', true, ''], // sign-in unknown still counts as connected
      ['grok', false, 'Not installed'],
      ['kimi', false, 'Signed out'],
    ]);
  });
});
