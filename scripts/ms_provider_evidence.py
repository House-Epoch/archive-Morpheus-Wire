"""Collect read-only account/model evidence without making a generation request."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

TARGETS = (
    ('replicate_account', 'REPLICATE_API_TOKEN', 'https://api.replicate.com/v1/account'),
    ('image_model', 'REPLICATE_API_TOKEN', 'https://api.replicate.com/v1/models/google/nano-banana-2-lite'),
    ('seedance_model', 'REPLICATE_API_TOKEN', 'https://api.replicate.com/v1/models/bytedance/seedance-2.5'),
    ('reasoning_model', 'XAI_API_KEY', 'https://api.x.ai/v1/language-models/grok-4.7'),
    ('xai_models', 'XAI_API_KEY', 'https://api.x.ai/v1/models'),
)


async def collect() -> dict:
    """Only fixed HTTPS GETs; no provider SDK or generation method is called."""
    async with httpx.AsyncClient(timeout=30, transport=httpx.AsyncHTTPTransport(retries=0),
            follow_redirects=False) as client:
        async def read(name, key, url):
            value = {'source': url, 'credential_key': key, 'method': 'GET'}
            if not os.getenv(key):
                return name, {**value, 'status': 'credential_unavailable'}
            try:
                response = await client.get(url, headers={'Authorization': 'Bearer ' + os.environ[key]})
                value['http_status'] = response.status_code
                value['body_sha256'] = hashlib.sha256(response.content).hexdigest()
                if response.status_code == 200:
                    body = response.json()
                    if name == 'replicate_account':
                        # Bind evidence to the principal without printing a
                        # credential, email, account display name or username.
                        value['account_type'] = body.get('type')
                        value['principal_sha256'] = hashlib.sha256(str(body.get('username')).encode()).hexdigest()
                    elif name == 'xai_models':
                        value['model_ids'] = sorted(item['id'] for item in body.get('data', [])
                            if item.get('id') in {'grok-4.7', 'grok-4.6', 'grok-imagine-video-1.5'})
                    else:
                        # Model schemas/prices are public metadata; exclude
                        # unrelated account-specific response fields.
                        allowed = {'owner', 'name', 'url', 'description', 'visibility', 'latest_version',
                            'id', 'object', 'created', 'owned_by', 'version', 'aliases',
                            'input_modalities', 'output_modalities', 'context_window', 'max_output_tokens'}
                        value['model'] = {k: v for k, v in body.items()
                            if k in allowed or k.endswith('_price') or '_price_' in k}
                    value['status'] = 'read_only_authenticated'
                else:
                    value['status'] = 'metadata_unavailable'
            except (httpx.HTTPError, ValueError) as exc:
                value.update(status='metadata_unavailable', error_type=type(exc).__name__)
            return name, value
        result = dict(await asyncio.gather(*(read(*target) for target in TARGETS)))
    return {'format': 'ms.provider_read_evidence/v1', 'recorded_at': datetime.now(timezone.utc).isoformat(),
        'generation_requests': 0, 'transport_canary_passed': False, 'observations': result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(collect())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2, sort_keys=True), encoding='utf-8')
    print(json.dumps({'report': str(args.report.resolve()), 'generation_requests': 0,
        'observations': {name: {'status': row['status'], 'http_status': row.get('http_status')}
            for name, row in result['observations'].items()}}, indent=2))


if __name__ == '__main__':
    main()
