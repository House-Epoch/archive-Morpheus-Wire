"""User-owned Higgsfield CLI transport. No REST keys, fallback or implicit retry."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import base64

from contracts.local_mcp_runtime import ContractError

# The frozen MCP uses the display-version shorthand; the user's CLI catalog
# exposes that same model as "Seedream 5.0 Flash" (read back 2026-10-22).
MODEL_IDS = {'seedream_5_flash': 'seedream_5_0_flash'}


def cli_model(model):
    return MODEL_IDS.get(model,model)


class HiggsfieldCLI:
    def __init__(self):
        # npm's Windows launcher is a script, not an executable. Invoke its
        # installed JS entrypoint with Node; the CLI alone owns OAuth storage.
        launcher = shutil.which('higgsfield')
        if not launcher:
            raise ContractError('Higgsfield CLI is not installed')
        entry = Path(launcher).parent / 'node_modules/@higgsfield/cli/bin/higgsfield.js'
        self.command = ['node', str(entry)] if entry.is_file() else [launcher]

    def run(self, args):
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP',
            'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOME'}}
        proc = subprocess.run([*self.command, *args, '--json'], capture_output=True,
                              text=True, encoding='utf-8', timeout=90, env=env,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if proc.returncode:
            # CLI errors can contain account data or request bodies.
            raise ContractError('Higgsfield CLI request failed (exit %s)' % proc.returncode)
        try:
            result = json.loads(proc.stdout)
        except ValueError as exc:
            raise ContractError('Higgsfield CLI returned invalid JSON') from exc
        if isinstance(result, dict) and result.get('error'):
            raise ContractError('Higgsfield rejected the request')
        return result

    def profile(self):
        value = self.run(['account', 'status'])
        if not value.get('email'):
            raise ContractError('Higgsfield account identity unavailable')
        value['workspace_id']=self.run(['workspace','status']).get('id')
        return value

    def catalog(self):
        return self.run(['model', 'list'])

    def schema(self, model):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', model):
            raise ContractError('invalid Higgsfield model')
        return self.run(['model', 'get', model])

    @staticmethod
    def arguments(payload):
        model = payload.get('model', '')
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', model):
            raise ContractError('invalid Higgsfield model')
        args = [model]
        for key, value in sorted(payload.items()):
            if key == 'model' or value is None:
                continue
            if not re.fullmatch(r'[a-z][a-z0-9_]*', key) or key in {'wait', 'wait_timeout', 'json'}:
                raise ContractError('invalid provider parameter')
            values = value if isinstance(value, list) else [value]
            for item in values:
                args += ['--' + key, json.dumps(item, separators=(',', ':')) if isinstance(item, (dict, bool)) else str(item)]
        return args

    def estimate(self, payload):
        result = self.run(['generate', 'cost', *self.arguments(payload)])
        cost = result.get('credits')
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not 0 <= cost < 1e9:
            raise ContractError('provider did not return a finite credit estimate')
        return {'credits': cost, 'unit': 'Higgsfield credits', 'source': 'higgsfield_cli_cost'}

    def execute(self, payload):
        return self.run(['generate', 'create', *self.arguments(payload)])

    def read(self, job_id):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,160}', job_id):
            raise ContractError('invalid provider job id')
        return self.run(['generate', 'get', job_id])

    @staticmethod
    def download(url):
        # Pinned implementation pins the resolved public IP, rejects redirects,
        # bounds bytes/time, validates the CDN and sniffs actual media bytes.
        env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','PATHEXT','SYSTEMROOT','WINDIR','TEMP','TMP'}}
        p=subprocess.run(['node',str(Path(__file__).parent/'morpheus_core/download.mjs')],
            input=json.dumps({'url':url}),capture_output=True,text=True,timeout=70,env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        if p.returncode:raise ContractError('Higgsfield result download rejected')
        return base64.b64decode(json.loads(p.stdout)['bytes'],validate=True)
