"""Authenticated, loopback-only JSON Streamable HTTP MCP for one project."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
import json
import os

from contracts.local_mcp_runtime import authorize_local, ContractError
from mcp.project_chat_server import handle


def create_server(root, token, port=0):
    if not token or len(token) < 32:
        raise ContractError('a local MCP key of at least 32 characters is required')
    root = Path(root).resolve(strict=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Never log authentication headers or source content.

        def reply(self, code, value=None):
            data = json.dumps(value, ensure_ascii=True).encode() if value is not None else b''
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            try:
                authorize_local(self.client_address[0], self.headers.get('Host', ''), self.headers.get('Authorization', '').removeprefix('Bearer '), token)
                if self.headers.get('Origin') not in (None, 'http://' + self.headers.get('Host', '')):
                    raise ContractError('cross-origin MCP request rejected')
            except ContractError as exc:
                self.reply(403, {'error': str(exc)})
                return False
            return True

        def do_POST(self):
            if not self.authorized():
                return
            if self.path != '/mcp':
                return self.reply(404, {'error': 'unknown endpoint'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4_000_000:
                    return self.reply(413, {'error': 'bounded request body required'})
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError('JSON-RPC object required')
                response = handle(root, request)
                self.reply(202 if response is None else 200, response)
            except (ValueError, KeyError) as exc:
                self.reply(400, {'error': str(exc)})

        def do_GET(self):
            if self.authorized():
                self.reply(405, {'error': 'SSE not supported; use JSON POST'})

        def do_DELETE(self):
            if self.authorized():
                self.reply(405, {'error': 'stateless transport'})

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--port', type=int, default=5197)
    parser.add_argument('--key-env', default='MORPHEUS_MCP_KEY')
    args = parser.parse_args()
    with create_server(args.project, os.environ.get(args.key_env), args.port) as server:
        print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}/mcp', 'project': str(args.project.resolve()), 'authentication': 'required'}), flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
