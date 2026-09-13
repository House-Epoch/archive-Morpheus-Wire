"""Loopback-only synthetic download endpoint; no cloud or provider access."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1:5283')
        self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type, X-Correlation-ID, X-Request-ID')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.end_headers()

    def do_GET(self):
        authorized = self.headers.get('Authorization') == 'Bearer synthetic-browser-proof'
        is_export = self.path.startswith('/runtime/browser-proof/api/projects/browser-proof/')
        print(json.dumps({'path': self.path, 'authorized': authorized, 'export_route': is_export}), flush=True)
        self.send_response(200 if authorized and is_export else 401)
        self.send_header('Access-Control-Allow-Origin', 'http://127.0.0.1:5283')
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Disposition', 'attachment; filename="synthetic-proof.txt"')
        self.end_headers()
        self.wfile.write(b'Synthetic authenticated export transport proof. Not a generated film.')


if __name__ == '__main__':
    HTTPServer(('127.0.0.1', 5284), Handler).serve_forever()
