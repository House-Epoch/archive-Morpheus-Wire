import asyncio
import json
from dataclasses import replace
import httpx
from storyatom.config import load_config
from storyatom.llm.client import ClientPool
from storyatom.waves.spec import AGENTS


def test_dialogue_astra_request_preserves_other_tiers(monkeypatch):
    monkeypatch.setenv('OPENAI_API', 'test-only')
    cfg = replace(load_config(), openai_api='test-only', openai_model='gpt-5.6-sol')
    spec = AGENTS['dialogue_agent']
    assert spec.model == 'openai-astra'
    assert spec.reasoning_effort == 'low'
    assert cfg.model_for('openai-sol') == 'gpt-5.6-sol'
    pool = ClientPool(cfg, conv_id="test")
    client = pool.for_model(spec.model)
    captured = []
    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={'choices':[{'message':{'content':'{"nodes":[]}'},'finish_reason':'stop'}], 'usage':{'prompt_tokens':10,'completion_tokens':2}})
    async def run():
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        try:
            result = await client.chat_json('Tag dialogue.', 'r0001| Hello.', reasoning_effort=spec.reasoning_effort)
            assert result.model == 'gpt-6-astra'
            assert result.provider == 'openai'
        finally:
            await client.aclose()
    asyncio.run(run())
    assert captured[0]['model'] == 'gpt-6-astra'
    assert captured[0]['reasoning_effort'] == 'low'
    assert 'temperature' not in captured[0]
    assert 'max_completion_tokens' in captured[0]

