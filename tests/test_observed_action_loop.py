import json
from types import SimpleNamespace

from pipeline.llm.xai_client import SyncXAIClient


TOOLS = [
    {'name': 'read', 'parameters': {'type': 'object', 'properties': {}, 'required': []}},
    {'name': 'write', 'parameters': {'type': 'object', 'properties': {'node_id': {'type': 'string'}}, 'required': ['node_id']}},
]


def action(name, **arguments):
    return {'actions': [{'tool': name, 'arguments_json': json.dumps(arguments)}]}


def test_read_results_and_argument_errors_inform_the_next_action():
    prompts = []
    executed = []
    def plan(**kwargs):
        prompts.append(kwargs['prompt'])
        assert kwargs['schema']['properties']['actions']['maxItems'] == 1
        step = len(prompts)
        if step == 1:
            return action('read')
        if step == 2:
            assert 'discovered_42' in kwargs['prompt']
            return action('write', query='wrong shape')
        if step == 3:
            assert "'node_id' is a required property" in kwargs['prompt']
            return action('write', node_id='discovered_42')
        if step == 4:
            assert 'stored version 2' in kwargs['prompt']
            return action('read')
        assert 'verified version 2' in kwargs['prompt']
        return {'actions': [], 'final_text': 'Verified the saved change.'}
    def execute(name, args):
        executed.append((name, json.loads(args)))
        if name == 'write':
            return 'stored version 2'
        return 'discovered_42' if len(executed) == 1 else 'verified version 2'
    client = SimpleNamespace(_resolve_call_model=lambda m: m, generate_json=plan)
    result = SyncXAIClient.generate_with_action_plan(client, prompt='Edit discovered node', tools=TOOLS, tool_executor=execute)
    assert result == 'Verified the saved change.'
    assert [x[0] for x in executed] == ['read', 'write', 'read']


def test_unoffered_tool_never_reaches_executor_and_loop_is_bounded():
    prompts = []
    def plan(**kwargs):
        prompts.append(kwargs['prompt'])
        return action('unoffered_paid_tool')
    summaries = []
    client = SimpleNamespace(_resolve_call_model=lambda m: m, generate_json=plan,
        generate_text=lambda **kw: summaries.append(kw['prompt']) or 'Blocked at action limit.')
    def execute(*_):
        raise AssertionError('Unoffered tool was executed')
    result = SyncXAIClient.generate_with_action_plan(client, prompt='Do work', tools=TOOLS,
        tool_executor=execute, max_tool_rounds=2)
    assert len(prompts) == 2
    assert 'not offered' in prompts[1]
    assert 'action limit' in summaries[0]
    assert result == 'Blocked at action limit.'
