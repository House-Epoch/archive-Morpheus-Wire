import assert from 'node:assert/strict';
import test from 'node:test';
import { acknowledgeExplorePresentation, activatePresentationLifetime, recordSuccessfulExploreLoad, matchesSuccessfulExploreLoad } from './explore-presentation.mjs';

const good = () => ({ ok: true, status: 200, async json() { return { ok: true, presentation_id: 'presented_1' }; } });

test('does not acknowledge before a decoded image or without complete bound scope', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls++; return good(); };
  const base = { explorationId: 'ex_0123456789ab', token: 'session-secret', project: 'project_1', nodeId: 'prop_1', fetchImpl };
  assert.equal(await acknowledgeExplorePresentation({ ...base, naturalWidth: 0 }), null);
  assert.equal(await acknowledgeExplorePresentation({ ...base, naturalWidth: 1, nodeId: undefined }), null);
  assert.equal(await acknowledgeExplorePresentation({ ...base, naturalWidth: 1, project: undefined }), null);
  assert.equal(await acknowledgeExplorePresentation({ ...base, naturalWidth: 1, explorationId: 'not-an-exploration' }), null);
  assert.equal(calls, 0);
});

test('posts the authenticated presentation receipt with only project and canonical node binding', async () => {
  let captured;
  const result = await acknowledgeExplorePresentation({
    explorationId: 'ex_0123456789ab', token: 'session-secret', project: 'project_1', nodeId: 'prop_1', naturalWidth: 640,
    fetchImpl: async (url, options) => { captured = { url, options }; return good(); },
  });
  assert.deepEqual(result, { ok: true, presentation_id: 'presented_1' });
  assert.equal(captured.url, '/studio-api/explore/ex_0123456789ab/presented');
  assert.equal(captured.options.method, 'POST');
  assert.equal(captured.options.headers.Authorization, 'Bearer session-secret');
  assert.equal(captured.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(captured.options.body), { project: 'project_1', node_id: 'prop_1' });
  assert.equal('accepted' in JSON.parse(captured.options.body), false);
  assert.equal(captured.options.cache, 'no-store');
});

test('requires an HTTP success and a durable presentation id', async () => {
  for (const response of [
    { ok: false, status: 500, async json() { return { ok: true, presentation_id: 'presented_1' }; } },
    { ok: true, status: 200, async json() { return { ok: false, presentation_id: 'presented_1' }; } },
    { ok: true, status: 200, async json() { return { ok: true }; } },
  ]) {
    await assert.rejects(acknowledgeExplorePresentation({
      explorationId: 'ex_0123456789ab', token: 't', project: 'p', nodeId: 'n', naturalWidth: 10,
      fetchImpl: async () => response,
    }), /explore_presentation_failed/);
  }
});


test('presentation lifetime reactivates after StrictMode setup-cleanup-setup replay', () => {
  const active = { current: false };
  let aborts = 0;
  const acknowledgement = { current: { abort() { aborts++; } } };

  const firstCleanup = activatePresentationLifetime(active, acknowledgement);
  assert.equal(active.current, true);
  firstCleanup();
  assert.equal(active.current, false);
  assert.equal(aborts, 1);

  const replayCleanup = activatePresentationLifetime(active, acknowledgement);
  assert.equal(active.current, true, 'second setup must restore presentation availability');
  replayCleanup();
  assert.equal(active.current, false);
  assert.equal(aborts, 2);
});


test('retry evidence comes only from successful onLoad and expires on scope, request, source, or decode change', () => {
  const current = { presentationKey: 'scope-a', requestKey: 'request-a', src: 'blob:current' };
  assert.equal(recordSuccessfulExploreLoad({ ...current, naturalWidth: 0 }), null);
  const evidence = recordSuccessfulExploreLoad({ ...current, naturalWidth: 640 });
  assert.deepEqual(evidence, current);
  assert.equal(matchesSuccessfulExploreLoad(evidence, current, 640), true);
  assert.equal(matchesSuccessfulExploreLoad(evidence, { ...current, presentationKey: 'scope-b' }, 640), false);
  assert.equal(matchesSuccessfulExploreLoad(evidence, { ...current, requestKey: 'request-b' }, 640), false);
  assert.equal(matchesSuccessfulExploreLoad(evidence, { ...current, src: 'blob:stale' }, 640), false);
  assert.equal(matchesSuccessfulExploreLoad(evidence, current, 0), false);
});
