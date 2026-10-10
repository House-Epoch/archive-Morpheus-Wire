// @vitest-environment jsdom

import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('./MorpheusLogo', () => ({ AnimatedLogo: () => <span /> }));
vi.mock('./ChatVisualAttachments', () => ({ ChatVisualAttachments: () => null }));
vi.mock('./MorpheusAgreementForm', () => ({ MorpheusAgreementForm: () => null }));

import API from '../services/api';
import { useMorpheusStore } from '../store';
import type { AgentMessage, Project } from '../types';
import { AgentChat } from './AgentChat';
import { MobileAgentChat } from './MobileAgentChat';

const BASE_STATE = useMorpheusStore.getState();
const SHARED_ID = 'project_01j00000000000000000000000';
const cloudProject = {
  id: SHARED_ID, name: 'One project on either surface', description: '',
  status: 'timeline_review', progress: 72,
  createdAt: new Date('2026-10-08T00:00:00Z'), updatedAt: new Date('2026-10-08T00:00:00Z'),
} as Project;
const localProject = {
  ...cloudProject, localPath: String.raw`C:\MorpheusFixtures\project_01j00000000000000000000000`,
};
const localMessages = [{
  id: 'local-saved-message', role: 'agent', content: 'Saved local conversation',
  timestamp: new Date('2026-10-08T00:00:00Z'),
}] as AgentMessage[];
const cloudMessages = [{
  id: 'late-cloud-message', role: 'agent', content: 'Late cloud conversation',
  timestamp: new Date('2026-10-08T01:00:00Z'),
}] as AgentMessage[];
const conversation = {
  id: 'cloud-conversation', title: 'Cloud conversation', created_at: '2026-10-08T00:00:00Z',
  updated_at: '2026-10-08T00:00:00Z', message_count: 1, preview: 'Cloud message',
};
const fetchMock = vi.fn();
const scrollDescriptor = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollIntoView');

function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

beforeEach(() => {
  vi.useFakeTimers();
  window.localStorage.clear();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockReset().mockRejectedValue(new Error('Unexpected test network request'));
  Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { configurable: true, value: vi.fn() });
  useMorpheusStore.setState({
    ...BASE_STATE, currentProject: localProject, projects: [localProject], currentView: 'project',
    messages: localMessages, conversations: [], currentConversationId: null,
    focusedItem: { type: 'frame', id: 'frame-one', name: 'Saved frame' }, selectedItems: [],
    referenceUploads: [], highlightedItem: null, isObserver: false,
  });
  vi.spyOn(API.chat, 'listConversations').mockResolvedValue([]);
  vi.spyOn(API.chat, 'getHistory').mockResolvedValue({ conversationId: conversation.id, messages: cloudMessages });
  vi.spyOn(API.chat, 'setFocus').mockResolvedValue(undefined);
  vi.spyOn(API.chat, 'createConversation').mockResolvedValue(conversation);
  vi.spyOn(API.chat, 'renameConversation').mockResolvedValue(conversation);
  vi.spyOn(API.chat, 'deleteConversation').mockResolvedValue(undefined);
  vi.spyOn(API.chat, 'clear').mockResolvedValue(undefined);
  vi.spyOn(API.chat, 'sendMessage').mockResolvedValue({ response: cloudMessages[0], conversationId: conversation.id });
  vi.spyOn(API.workspace, 'get').mockRejectedValue(new Error('Unexpected workspace recall'));
  vi.spyOn(API.workflow, 'approve').mockRejectedValue(new Error('Unexpected approval'));
  vi.spyOn(API.workflow, 'requestChanges').mockRejectedValue(new Error('Unexpected request for changes'));
  vi.spyOn(API.skeleton, 'generate').mockRejectedValue(new Error('Unexpected generation'));
});

afterEach(() => {
  cleanup();
  useMorpheusStore.setState({ ...BASE_STATE, currentProject: null });
  if (scrollDescriptor) Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', scrollDescriptor);
  else delete (HTMLElement.prototype as Partial<HTMLElement>).scrollIntoView;
  vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe.each([
  ['desktop', AgentChat], ['mobile', MobileAgentChat],
] as const)('%s chat on a canonical local project', (_surface, Component) => {
  it('shows the local notice without mounting cloud history, focus synchronization, or actions', async () => {
    render(<Component />);
    expect(screen.getByTestId('local-workspace-notice').textContent).toContain('Committed Story Atom outline results appear here');
    expect(screen.queryByRole('textbox')).toBeNull();
    // Exercise the real useChatFocusSync timer window, so a hidden cloud child
    // would be detected even if it had not yet sent its debounced focus write.
    await act(async () => { await vi.advanceTimersByTimeAsync(300); });
    for (const method of [
      API.chat.listConversations, API.chat.getHistory, API.chat.setFocus,
      API.chat.createConversation, API.chat.renameConversation, API.chat.deleteConversation,
      API.chat.clear, API.chat.sendMessage, API.workspace.get, API.workflow.approve,
      API.workflow.requestChanges, API.skeleton.generate,
    ]) expect(method).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().messages).toEqual(localMessages);
  });
});

it('does not continue desktop history recall when an outstanding cloud conversation list reaches the same-ID local copy', async () => {
  const pending = deferred<Awaited<ReturnType<typeof API.chat.listConversations>>>();
  vi.mocked(API.chat.listConversations).mockReturnValue(pending.promise);
  useMorpheusStore.setState({ currentProject: cloudProject, projects: [cloudProject], messages: [] });
  render(<AgentChat />);
  expect(API.chat.listConversations).toHaveBeenCalledWith(SHARED_ID);
  act(() => { useMorpheusStore.setState({ currentProject: localProject, projects: [localProject], messages: localMessages }); });
  await act(async () => { pending.resolve([conversation]); await pending.promise; });
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  expect(screen.getByTestId('local-workspace-notice')).toBeTruthy();
  expect(API.chat.getHistory).not.toHaveBeenCalled();
  expect(API.chat.setFocus).not.toHaveBeenCalled();
  expect(API.workspace.get).not.toHaveBeenCalled();
  expect(useMorpheusStore.getState().messages).toEqual(localMessages);
  expect(useMorpheusStore.getState().conversations).toEqual([]);
  expect(fetchMock).not.toHaveBeenCalled();
});

it('does not apply mobile cloud history after opening a local copy with the same canonical ID', async () => {
  const pending = deferred<Awaited<ReturnType<typeof API.chat.getHistory>>>();
  vi.mocked(API.chat.getHistory).mockReturnValue(pending.promise);
  useMorpheusStore.setState({ currentProject: cloudProject, projects: [cloudProject], messages: [] });
  render(<MobileAgentChat />);
  expect(API.chat.getHistory).toHaveBeenCalledWith(SHARED_ID);
  act(() => { useMorpheusStore.setState({ currentProject: localProject, projects: [localProject], messages: localMessages }); });
  await act(async () => {
    pending.resolve({ conversationId: conversation.id, messages: cloudMessages });
    await pending.promise;
  });
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  expect(screen.getByTestId('local-workspace-notice')).toBeTruthy();
  expect(useMorpheusStore.getState().messages).toEqual(localMessages);
  expect(API.chat.setFocus).not.toHaveBeenCalled();
  expect(API.workspace.get).not.toHaveBeenCalled();
  expect(fetchMock).not.toHaveBeenCalled();
});

it('still mounts desktop history and focus for an explicitly selected cloud card with the same canonical ID', async () => {
  vi.mocked(API.chat.listConversations).mockResolvedValue([conversation]);
  useMorpheusStore.setState({ currentProject: cloudProject, projects: [cloudProject], messages: [] });
  await act(async () => { render(<AgentChat />); });
  await act(async () => { await vi.advanceTimersByTimeAsync(300); });
  expect(screen.queryByTestId('local-workspace-notice')).toBeNull();
  expect(API.chat.listConversations).toHaveBeenCalledWith(SHARED_ID);
  expect(API.chat.getHistory).toHaveBeenCalledWith(SHARED_ID, conversation.id);
  expect(API.chat.setFocus).toHaveBeenCalledTimes(1);
  expect(API.chat.setFocus).toHaveBeenCalledWith(SHARED_ID,
    { type: 'frame', id: 'frame-one', name: 'Saved frame' }, expect.any(AbortSignal));
  expect(fetchMock).not.toHaveBeenCalled();
});
