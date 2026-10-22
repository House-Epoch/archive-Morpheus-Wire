// Offline host fixtures test renderer scheduling; no provider execution claimed.
import { act, cleanup, render, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DirectorChat } from './DirectorChat';
import { queueFirstTurn } from './directorTurns';
import { useChatModel } from '../../store/chatModel';

afterEach(() => { cleanup(); delete (window as { electronAPI?: unknown }).electronAPI; });

it('waits for reopen pickup before consuming a new-project first message', async () => {
  let finishOpen!: (value: { ok: boolean; messages: never[] }) => void;
  const chatOpen = vi.fn(() => new Promise(resolve => { finishOpen = resolve; }));
  const chatSend = vi.fn().mockResolvedValue({ ok: true, actions: [] });
  Object.assign(window, { electronAPI: {
    chatOpen, chatSend, chatHistory: vi.fn().mockResolvedValue({ ok: true, messages: [] }),
  } });
  useChatModel.setState({ loaded: true, providers: [], selection: { provider: 'codex', model: 'fixture', effort: 'low' } });
  queueFirstTurn('fixture-project', { text: 'First fixture message', files: [] });
  render(<DirectorChat projectDir="fixture-project" />);
  await waitFor(() => expect(chatOpen).toHaveBeenCalledTimes(1));
  expect(chatSend).not.toHaveBeenCalled();
  await act(async () => finishOpen({ ok: true, messages: [] }));
  await waitFor(() => expect(chatSend).toHaveBeenCalledTimes(1));
  expect(chatSend.mock.calls[0][0].text).toBe('First fixture message');
});
