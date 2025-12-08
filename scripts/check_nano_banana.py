#!/usr/bin/env python3
"""Check for nano banana pro 4k model on Replicate."""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

import urllib.request
import json

api_key = os.getenv('REPLICATE_API_TOKEN')

# Get model schema for nano banana pro 4k
model_url = 'https://api.replicate.com/v1/models/nanobanana/nano-banana-pro-4k'
headers = {'Authorization': f'Bearer {api_key}'}

try:
    req = urllib.request.Request(model_url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    
    print(f"Model: {data.get('owner')}/{data.get('name')}")
    print(f"Description: {data.get('description', 'N/A')[:100]}")
    
    # Get latest version schema
    latest = data.get('latest_version', {})
    if latest:
        print(f"\nLatest version: {latest.get('id', 'N/A')[:12]}")
        schema = latest.get('openapi_schema', {})
        input_schema = schema.get('components', {}).get('schemas', {}).get('Input', {})
        props = input_schema.get('properties', {})
        
        print("\nInput parameters:")
        for name, prop in props.items():
            desc = prop.get('description', '')[:60]
            default = prop.get('default', 'N/A')
            print(f"  {name}: {desc}... (default: {default})")
            
except urllib.error.HTTPError as e:
    print(f"Error: {e.code} - {e.reason}")
    
    # Try alternative names
    alternatives = [
        'nanobanana/nano-banana-pro-4k',
        'nanobanana/nano-banana-4k',
        'nanobanana/nanobanana-pro-4k',
    ]
    print("\nSearching for alternatives...")
    
    search_url = 'https://api.replicate.com/v1/models'
    req = urllib.request.Request(search_url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode('utf-8'))
    
    for model in data.get('results', [])[:20]:
        name = f"{model['owner']}/{model['name']}"
        if 'nano' in name.lower() or 'banana' in name.lower():
            print(f"  Found: {name}")

