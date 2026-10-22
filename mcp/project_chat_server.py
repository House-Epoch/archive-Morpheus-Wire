"""Project-confined stdio MCP for the in-app agent, without approval authority."""
from pathlib import Path
import json
import sys

if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contracts.local_story_atom import LocalStoryAtom
from contracts.local_mcp_runtime import ContractError


def tool_list():
    # Schema-only discovery must not create a project.
    service = object.__new__(LocalStoryAtom)
    tools = service.list_tools()
    for tool in tools:
        if tool['name'] == 'story_atom_change':
            tool['description'] = 'Apply a directed graph edit through native forms independently of the current pass stage. Read chat_graph_form first; preserve expectedRevision and expected_version.'
            tool['inputSchema']['properties']['forms']['description'] = 'Native forms keyed by kind. Directed additions/edits may use any kind returned by chat_graph_form.'
    tools.append({'name': 'graph_export', 'description': 'Read canonical graph and current revision.',
                  'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False}})
    tools.extend([
        {'name': 'chat_graph_form', 'description': 'Read a pinned native LEVEL form and live reference options for directed story_atom_change edits; independent of the pass stage.',
         'inputSchema': {'type': 'object', 'properties': {'kind': {'type': 'string'}}, 'required': ['kind'], 'additionalProperties': False}},
        {'name': 'chat_tool_schema', 'description': 'Read exact local operation arguments.',
         'inputSchema': {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name'], 'additionalProperties': False}},
        {'name': 'chat_history', 'description': 'Read a page of the durable project conversation.',
         'inputSchema': {'type': 'object', 'properties': {'offset': {'type': 'integer', 'minimum': 0}, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20}}, 'additionalProperties': False}},
        {'name': 'chat_status', 'description': 'Read pending tasks, current graph revision and actual tool journal.',
         'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False}},
        {'name': 'chat_task', 'description': 'Persist a task or its readback evidence. Block for missing approval; never claim consent.',
         'inputSchema': {'type': 'object', 'properties': {'action': {'type': 'string', 'enum': ['add', 'complete', 'block', 'retry']},
             'text': {'type': 'string'}, 'task_id': {'type': 'string'}, 'evidence': {'type': 'string'}}, 'required': ['action'], 'additionalProperties': False}}
    ])
    from mcp.project_tools import tool_list as project_tools
    return tools + project_tools()


def dispatch(root, name, arguments):
    from pipeline.llm.project_chat import status, task, journal
    from jsonschema import validate
    schema = next((t['inputSchema'] for t in tool_list() if t['name'] == name), None)
    if schema is None:
        raise ContractError('unknown local chat tool')
    validate(arguments, schema)
    if name == 'chat_tool_schema':
        return next((t for t in tool_list() if t['name'] == arguments['name']), {'error': 'unknown tool'})
    if name == 'chat_history':
        from pipeline.llm.director_chat import history
        messages = history(root); offset = arguments.get('offset', 0); limit = arguments.get('limit', 10)
        return {'messages': messages[offset:offset+limit], 'total': len(messages), 'nextOffset': offset+limit if offset+limit<len(messages) else None}
    from mcp.project_tools import tool_list as project_tools, call as project_call
    if name in {t['name'] for t in project_tools()}:
        result = project_call(root, name, arguments)
        journal(root, kind='tool', name=name, arguments=arguments, result=result)
        return result
    service = LocalStoryAtom(root)
    if name == 'chat_graph_form':
        from contracts.local_story_core import _evaluate, state_of
        graph = service.store.read()
        result = _evaluate('__chat_forms', {'project_id': graph['projectId'], 'kind': arguments['kind']}, state_of(graph)['tables'])['result']
        journal(root, kind='tool', name=name, arguments=arguments, result=result, afterRevision=graph['revision'])
        return {**result, 'project_id': graph['projectId'], 'revision': graph['revision']}
    before = service.store.read()['revision']
    # A prepared provider request can only be executed after the existing external
    # desktop card has created its exact single-use approval. No confirm tool exists.
    from uuid import uuid4
    call_id = uuid4().hex
    if name != 'chat_status':
        journal(root, kind='tool_started', callId=call_id, name=name, arguments=arguments, beforeRevision=before)
    try:
        result = status(root) if name == 'chat_status' else task(root, **arguments) if name == 'chat_task' else service.call(name, arguments)
    except Exception as exc:
        journal(root, kind='tool_error', callId=call_id, name=name, error=str(exc), afterRevision=service.store.read()['revision'])
        raise
    if name != 'chat_status':
        journal(root, kind='tool', callId=call_id, name=name, arguments=arguments, result=result,
                beforeRevision=before, afterRevision=service.store.read()['revision'])
    return result


def handle(root, request):
    method = request.get('method')
    if 'id' not in request:
        return None
    response = {'jsonrpc': '2.0', 'id': request['id']}
    try:
        if method == 'initialize':
            result = {'protocolVersion': '2024-11-05', 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'morpheus-project', 'version': '1.0.0'}}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': tool_list()}
        elif method == 'tools/call':
            params = request['params']
            try:
                data = dispatch(root, params['name'], params.get('arguments', {}))
                result = {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}]}
            except Exception as exc:
                result = {'isError': True, 'content': [{'type': 'text', 'text': str(exc)}]}
        else:
            raise ContractError('unsupported MCP method')
        response['result'] = result
    except Exception as exc:
        response['error'] = {'code': -32602, 'message': str(exc)}
    return response


if __name__ == '__main__':
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    root = Path(sys.argv[1]).resolve(strict=True)
    for line in sys.stdin:
        try:
            reply = handle(root, json.loads(line))
        except Exception:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'invalid JSON'}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=True), flush=True)
