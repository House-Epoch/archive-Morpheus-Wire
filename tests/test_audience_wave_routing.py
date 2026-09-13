"""Optional prose changes provider context, never canonical receipt identity."""
from unittest.mock import AsyncMock
from storyatom.context.audience import AudienceContext
from storyatom.waves.receipt import work_receipt_hash
from storyatom.waves.spec import AGENTS
from tests.test_audience_context import Cache
from tests.test_wave_runner import RunnerTestCase, answer

class AudienceWaveRoutingTests(RunnerTestCase):
    def test_success_reaches_wave_four_transport_outside_canonical_receipt(self):
        for cid in ('syn_main','chr_0001'):
            self.store.write_node(cid=cid,type=cid.split('_')[0],wave='3',authored_by='fixture',run='accepted',fields={'body':'Accepted story'})
        provider=AsyncMock(return_value='The audience suspects a secret.')
        service=AudienceContext(cache=Cache(),generate_text=provider,model={'model':'fixture'})
        runner=self.runner(lambda *_:answer(),audience_context=service)
        spec=AGENTS['scene_agent'];ask=runner._ask(spec,None)
        before=runner._payload(spec,None,ask)
        self.run_async(runner.run_wave('4'))
        after=runner._payload(spec,None,ask)
        self.assertEqual(before.user,after.user)
        self.assertEqual(work_receipt_hash(spec=spec,payload=before,scope=self.policy.scope.name,target=None),
                         work_receipt_hash(spec=spec,payload=after,scope=self.policy.scope.name,target=None))
        self.assertIn('# AUDIENCE CONTEXT',self.client.prompts[0][1])
        self.assertIn('The audience suspects a secret.',self.client.prompts[0][1])
        self.assertEqual(provider.await_count,1)
        self.assertEqual(self.store.nodes(prefix='vw_'),[])
        self.assertFalse(self.store.unfinished_authoring_calls())

    def test_host_prepare_or_segment_failure_cannot_block_wave_four(self):
        for failure in ('prepare','segment'):
            class BrokenHost:
                async def prepare(self,**_):
                    if failure=='prepare':raise RuntimeError('cache unavailable')
                    return object()
                def segment(self,*_,**kwargs):raise ValueError('bad metadata')
            runner=self.runner(lambda *_:answer(),audience_context=BrokenHost())
            report=self.run_async(runner.run_wave('4'))
            self.assertFalse(report.all_problems)
            self.assertNotIn('AUDIENCE CONTEXT',self.client.prompts[0][1])
