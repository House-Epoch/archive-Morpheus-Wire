import { describe, expect, it } from 'vitest';
import {
  configureBackendBase,
  isGatewayEndpoint,
  resolveApiRequestUrl,
} from './api';

describe('gateway request routing', () => {
  it('treats /bridge and /api/feedback as gateway paths', () => {
    expect(isGatewayEndpoint('/bridge/projects/film/workspace')).toBe(true);
    expect(isGatewayEndpoint('/api/feedback/alpha')).toBe(true);
    expect(isGatewayEndpoint('/api/projects/film/workspace')).toBe(false);
  });

  it('does not prefix gateway workspace reads with the selected runtime', () => {
    configureBackendBase('/runtime/storyatomgraphfilm_abc');

    const gatewayUrl = resolveApiRequestUrl(
      '/bridge/projects/storyatomgraphfilm_abc/workspace',
    );
    const sidecarUrl = resolveApiRequestUrl(
      '/api/projects/storyatomgraphfilm_abc/workspace',
    );

    expect(gatewayUrl).not.toContain('/runtime/');
    expect(gatewayUrl).toContain('/bridge/projects/storyatomgraphfilm_abc/workspace');
    expect(sidecarUrl).toBe(
      '/runtime/storyatomgraphfilm_abc/api/projects/storyatomgraphfilm_abc/workspace',
    );
  });

  it('keeps project rename/delete on the gateway after select', () => {
    configureBackendBase('/runtime/tester_1');

    const url = resolveApiRequestUrl('/bridge/projects/tester_1');
    expect(url).not.toContain('/runtime/');
    expect(url).toContain('/bridge/projects/tester_1');
  });
});
