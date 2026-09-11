/** @vitest-environment jsdom */
import { afterEach, expect, it, vi } from 'vitest';
import API, { configureBackendBase, setApiAccessToken } from './api';
import type { WorkspaceSnapshot } from '../types';

afterEach(() => { API.ws.disconnect(); setApiAccessToken(null); configureBackendBase(''); vi.unstubAllGlobals(); });

it('rejects a stale workspace message within the same connection', async () => {
  const sockets: Socket[] = [];
  class Socket {
    static CLOSED = 3;
    readyState = 1;
    onmessage?: (message: {data: string}) => void;
    constructor() { sockets.push(this); }
    close() { this.readyState = 3; }
  }
  vi.stubGlobal('WebSocket', Socket);
  configureBackendBase('https://studio.test/runtime/fixture');
  const received: WorkspaceSnapshot[] = [];
  const off = API.ws.on<WorkspaceSnapshot>('workspace_update', snapshot => received.push(snapshot));
  API.ws.connect('fixture');
  const snapshot = {project: {id: 'fixture', name: 'Fixture', createdAt: '2026-09-01', updatedAt: '2026-09-01', status: 'complete'},
    entities: [], storyboardFrames: [], timelineFrames: [], dialogueBlocks: [], scriptText: '', workers: [], messages: []};
  sockets[0].onmessage!({data: JSON.stringify({type: 'workspace_update', seq: 2, data: snapshot})});
  await vi.waitFor(() => expect(received).toHaveLength(1));
  sockets[0].onmessage!({data: JSON.stringify({type: 'workspace_update', seq: 1, data: {...snapshot, scriptText: 'stale'}})});
  await new Promise(resolve => setTimeout(resolve, 20));
  expect(received).toHaveLength(1);
  expect(received[0].scriptText).toBe('');
  off();
});
