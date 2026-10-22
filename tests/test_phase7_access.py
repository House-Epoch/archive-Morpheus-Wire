"""Real local HTTP, filesystem and tool dispatch; no simulated provider success."""
import json
from pathlib import Path
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest

from mcp.project_http_server import create_server
from mcp.project_chat_server import dispatch, tool_list


def test_authenticated_http_project_lifecycle_and_confinement(tmp_path):
    token = 'test-only-token-' * 4
    server = create_server(tmp_path, token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_port}/mcp'
    def request(method='initialize', params=None, **headers):
        body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}).encode()
        with urlopen(Request(url, data=body, headers={'Content-Type': 'application/json', **headers}), timeout=10) as res:
            return json.load(res)
    try:
        for headers in ({}, {'Authorization': 'Bearer incorrect'}, {'Authorization': 'Bearer '+token, 'Origin': 'https://evil.invalid'}, {'Authorization': 'Bearer '+token, 'Host': 'evil.invalid'}):
            with pytest.raises(HTTPError) as e:
                request(**headers)
            assert e.value.code == 403
        headers = {'Authorization': 'Bearer '+token}
        assert request(**headers)['result']['serverInfo']['name'] == 'morpheus-project'
        def call(name, arguments):
            return request('tools/call', {'name': name, 'arguments': arguments}, **headers)['result']
        assert not call('project_initialize', {'name': 'HTTP test fixture'}).get('isError')
        assert not call('project_source', {'path': 'source/story.txt', 'text': 'A real file in a disposable test project.'}).get('isError')
        assert (tmp_path/'source/story.txt').read_text() == 'A real file in a disposable test project.'
        assert call('project_source', {'path': 'source/story.txt', 'text': 'overwrite'})['isError']
        assert call('project_source', {'path': '../escaped.txt', 'text': 'escape'})['isError']
        assert call('project_source', {'path': 'chat/transcript.jsonl', 'text': 'escape'})['isError']
        assert not (tmp_path.parent/'escaped.txt').exists()
        assert (tmp_path/'chat/tools.jsonl').is_file()
        assert not any('confirm' in t['name'] for t in tool_list())
    finally:
        server.shutdown(); server.server_close(); thread.join()


def test_required_key_and_pregraph_source_boundary(tmp_path):
    with pytest.raises(ValueError, match='key'):
        create_server(tmp_path, '')
    dispatch(tmp_path, 'project_initialize', {'name': 'Boundary test fixture'})
    with pytest.raises(ValueError, match='escapes'):
        dispatch(tmp_path, 'pregraph_run', {'run_id': 'fixture', 'source_path': '../outside.txt'})
    with pytest.raises(ValueError, match='run ID'):
        dispatch(tmp_path, 'pregraph_status', {'run_id': '../escape'})
