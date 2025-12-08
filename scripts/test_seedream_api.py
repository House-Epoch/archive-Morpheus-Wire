#!/usr/bin/env python3
"""Test Seedream 4.5 API with correct parameters."""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

import json
import urllib.request as request

api_key = os.getenv('REPLICATE_API_TOKEN')

# Test API call with correct parameters
input_params = {
    'prompt': 'A beautiful sunset over mountains, cinematic photography',
    'size': '2K',
    'aspect_ratio': '1:1'
}

headers = {
    'Authorization': f'Bearer {api_key}',
    'Content-Type': 'application/json',
    'Prefer': 'wait'
}

create_url = 'https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions'
body = json.dumps({'input': input_params}).encode('utf-8')

print('Sending request...')
print(f'Input: {json.dumps(input_params, indent=2)}')

req = request.Request(create_url, data=body, headers=headers, method='POST')
with request.urlopen(req, timeout=300) as resp:
    result = json.loads(resp.read().decode('utf-8'))

status = result.get('status')
print(f'Status: {status}')

output = result.get('output', [])
if output:
    print(f'Output URLs: {len(output)} image(s)')
    for url in output:
        print(f'  - {url[:80]}...')
else:
    print('No output')
    print(f'Full result: {json.dumps(result, indent=2)}')

