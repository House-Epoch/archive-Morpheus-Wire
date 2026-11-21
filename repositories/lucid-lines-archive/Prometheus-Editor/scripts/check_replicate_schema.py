#!/usr/bin/env python3
"""Check Replicate Seedream 4.5 API schema."""

import os
import json
import urllib.request
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv('REPLICATE_API_TOKEN')

# Get the model schema from Replicate
url = 'https://api.replicate.com/v1/models/bytedance/seedream-4.5'
req = urllib.request.Request(url, headers={
    'Authorization': f'Bearer {api_key}',
    'Content-Type': 'application/json'
})

with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())
    print('Model:', data.get('name'))
    print('Description:', data.get('description', '')[:200])
    print()
    
    # Get latest version
    latest = data.get('latest_version', {})
    print('Latest Version ID:', latest.get('id'))
    
    # Get input schema
    schema = latest.get('openapi_schema', {})
    input_schema = schema.get('components', {}).get('schemas', {}).get('Input', {})
    
    print('\n=== INPUT PARAMETERS ===')
    props = input_schema.get('properties', {})
    for name, prop in props.items():
        print(f'\n{name}:')
        ptype = prop.get('type', str(prop.get('allOf', 'unknown')))
        print(f'  Type: {ptype}')
        if 'default' in prop:
            print(f'  Default: {prop.get("default")}')
        if 'description' in prop:
            desc = prop.get('description', '')[:150]
            print(f'  Description: {desc}')
        if 'enum' in prop:
            print(f'  Enum: {prop.get("enum")}')
        if 'minimum' in prop:
            print(f'  Min: {prop.get("minimum")}')
        if 'maximum' in prop:
            print(f'  Max: {prop.get("maximum")}')
    
    # Print full schema for reference
    print('\n\n=== FULL INPUT SCHEMA (JSON) ===')
    print(json.dumps(input_schema, indent=2))

    # Print enum schemas
    print('\n\n=== ENUM SCHEMAS ===')
    schemas = schema.get('components', {}).get('schemas', {})
    for name in ['size', 'aspect_ratio', 'sequential_image_generation']:
        if name in schemas:
            print(f'\n{name}:')
            print(json.dumps(schemas[name], indent=2))

