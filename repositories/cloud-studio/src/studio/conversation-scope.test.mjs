import test from 'node:test';
import assert from 'node:assert/strict';
import { beginConversationScope, conversationBody, conversationUrl, isCurrentConversationScope, isUnsupportedConversationsEndpoint } from './conversation-scope.mjs';
import { acknowledgeExplorePresentation } from './explore-presentation.mjs';

test('chat requests carry the selected conversation on URLs and bodies', () => {
  assert.equal(conversationUrl('/chat', 'project_alpha', 'conv_one'), '/chat?project=project_alpha&conversation_id=conv_one');
  assert.deepEqual(conversationBody('project_alpha', 'conv_one', { text: 'hello' }), {
    text: 'hello', project: 'project_alpha', conversation_id: 'conv_one',
  });
  assert.deepEqual(conversationBody('project_alpha', 'conv_one', { project: 'other', conversation_id: 'other', text: 'hello' }), {
    project: 'project_alpha', conversation_id: 'conv_one', text: 'hello',
  });
});

test('switching A to B invalidates late responses and events from A', () => {
  const scopeRef = { current: null };
  const a = beginConversationScope(scopeRef, 'project_alpha', 'conv_a');
  assert.equal(isCurrentConversationScope(scopeRef, 'project_alpha', 'conv_a', a), true);
  const b = beginConversationScope(scopeRef, 'project_alpha', 'conv_b');
  assert.equal(isCurrentConversationScope(scopeRef, 'project_alpha', 'conv_a', a), false);
  assert.equal(isCurrentConversationScope(scopeRef, 'project_alpha', 'conv_b', b), true);
});

test('exploration display acknowledgement carries the selected conversation', async () => {
  let request;
  const receipt = await acknowledgeExplorePresentation({
    explorationId: 'ex_012345abcdef', token: 'test-token', project: 'project_alpha', nodeId: 'node_a',
    conversationId: 'conv_a', naturalWidth: 64,
    fetchImpl: async (url, options) => { request = { url, options }; return { ok: true, json: async () => ({ ok: true, presentation_id: 'presentation_a' }) }; },
  });
  assert.equal(receipt.presentation_id, 'presentation_a');
  assert.deepEqual(JSON.parse(request.options.body), { project: 'project_alpha', node_id: 'node_a', conversation_id: 'conv_a' });
});

test('legacy fallback is limited to missing or unsupported conversation routes', () => {
  assert.equal(isUnsupportedConversationsEndpoint({ status: 404 }), true);
  assert.equal(isUnsupportedConversationsEndpoint(new Error('unsupported route')), true);
  assert.equal(isUnsupportedConversationsEndpoint({ status: 401, message: 'unauthorized' }), false);
  assert.equal(isUnsupportedConversationsEndpoint(new Error('network error')), false);
});
