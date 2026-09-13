import asyncio
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import unittest
from unittest.mock import AsyncMock

from storyatom.context.audience import AudienceContext, FORMAT, snapshot
from storyatom.store.db import Store


class Cache:
    def __init__(self):
        self.rows = {}

    async def read(self, key):
        return deepcopy(self.rows.get(key))

    async def write(self, key, value):
        self.rows[key] = deepcopy(value)


class AudienceContextTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store(Path(':memory:'), 'story')
        self.addCleanup(self.store.close)
        for prefix in ('syn_', 'chr_', 'arc_'):
            self.put(prefix+'0001', {'line': 'accepted story'})
        self.cache = Cache()
        self.provider = AsyncMock(return_value='The audience suspects that Ren is hiding the ledger.')
        self.service = AudienceContext(cache=self.cache, generate_text=self.provider,
                                       model={'provider': 'fixture', 'model': 'text-one'}, timeout_seconds=.02)
        self.args = dict(store=self.store, source='Ren hides the ledger.', scope=None)

    def put(self, cid, fields):
        self.store.write_node(cid=cid, type=cid.split('_')[0], wave='3',
                              authored_by='fixture', run='accepted', fields=fields)

    async def test_success_is_text_only_persisted_outside_canonical_store_and_cache_reused(self):
        before = self.store._conn.total_changes
        first = await self.service.prepare(**self.args)
        self.assertEqual(first.format, FORMAT)
        self.assertEqual(set(asdict(first)), {'format', 'graph_revision', 'scope', 'source_hash', 'text'})
        self.assertEqual(self.store._conn.total_changes, before)
        self.assertEqual(await self.service.prepare(**self.args), first)
        self.assertEqual(self.provider.await_count, 1)
        self.assertEqual(self.service.status, 'cache_hit')
        self.assertIn('# AUDIENCE CONTEXT', self.service.segment(first, **self.args))
        self.assertIn('canonical graph wins', self.service.segment(first, **self.args))

    async def test_only_actual_upstream_inputs_invalidate_optional_cache(self):
        first = await self.service.prepare(**self.args)
        for prefix in ('mov_', 'state_', 'scene_', 'cut_', 'frame_', 'vw_'):
            self.put(prefix+'0001', {'line': 'EXCLUDED_CONTEXT'})
        self.assertEqual(await self.service.prepare(**self.args), first)
        self.assertEqual(self.provider.await_count, 1)
        self.assertNotIn('EXCLUDED_CONTEXT', str(self.provider.call_args))
        self.put('chr_0001', {'line': 'The audience now sees the ledger.'})
        self.assertEqual(self.service.segment(first, **self.args), '')
        second = await self.service.prepare(**self.args)
        self.assertNotEqual(first.graph_revision, second.graph_revision)
        self.assertEqual(self.provider.await_count, 2)
        self.assertFalse(self.store.unfinished_authoring_calls())

    async def test_failures_never_create_graph_or_recovery_obligations(self):
        async def timeout(**_):
            await asyncio.sleep(1)
        for failure in ('timeout', 'exception', 'empty', 'oversized', 'metadata'):
            with self.subTest(failure=failure):
                self.cache.rows.clear()
                self.provider.reset_mock(side_effect=True, return_value=True)
                if failure == 'timeout':
                    self.provider.side_effect = timeout
                elif failure == 'exception':
                    self.provider.side_effect = RuntimeError('provider failed')
                else:
                    self.provider.return_value = {'empty': ' ', 'oversized': 'x'*80_001, 'metadata': {}}[failure]
                before = self.store._conn.total_changes
                self.assertIsNone(await self.service.prepare(**self.args))
                self.assertEqual(self.service.status, 'unavailable')
                self.assertEqual(self.service.segment(None, **self.args), '')
                self.assertEqual(self.store._conn.total_changes, before)
                self.assertFalse(self.store.unfinished_authoring_calls())
                self.assertEqual(self.provider.await_count, 1)

    async def test_stale_cache_is_not_injected_and_regeneration_is_optional(self):
        inputs = snapshot(**self.args)
        key, _ = self.service.identity(inputs, None)
        self.cache.rows[key] = {'format': 'bad metadata', 'text': 'old'}
        result = await self.service.prepare(**self.args)
        self.assertIsNotNone(result)
        self.assertEqual(self.provider.await_count, 1)
