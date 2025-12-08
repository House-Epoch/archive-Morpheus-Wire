#!/usr/bin/env python3
"""Test character sheet generation with Seedream 4.5."""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

import json
import base64
import time
import urllib.request as request
from pathlib import Path

api_key = os.getenv('REPLICATE_API_TOKEN')

# Load images
aspect_path = Path('assets/aspect_templates/blank_16x9.png')
katy_path = Path('projects/Genscape_Journey_of_Creator_and_IP/inputs/characters/anything_katy/reference.jpg')
template_path = Path('scripts/Character Reference Template.png')

# Use the auto-resizing encoder from generate_characters
from generate_characters import encode_image_to_data_url

print(f'Loading images (with auto-resize)...')
aspect_url = encode_image_to_data_url(aspect_path, resize=False)  # Already small
katy_url = encode_image_to_data_url(katy_path)
template_url = encode_image_to_data_url(template_path)

print(f'  Aspect template: {len(aspect_url) / 1024:.1f} KB')
print(f'  Katy reference: {len(katy_url) / 1024:.1f} KB')
print(f'  Char template: {len(template_url) / 1024:.1f} KB')

# Build prompt
char_name = "Anything Katy"
char_tag = "ANYTHING_KATY"

prompt = f"""Create a detailed professional CHARACTER REFERENCE SHEET for the character "{char_name}".

REFERENCE CHARACTER:
Study the character shown in Figure 2 carefully. This is [{char_tag}].
You must maintain EXACT fidelity to this character's:
- Face structure, facial features, and expressions
- Body proportions, build, and posture
- Hair style, color, and texture
- Skin tone and complexion
- Clothing design, colors, and details
- Any accessories, props, or distinguishing features
- Overall art style and rendering quality

REQUIRED VIEWS (arrange in a clean 16:9 layout):
1. FULL BODY FRONT VIEW - Character facing camera, neutral standing pose
2. FULL BODY 3/4 VIEW - Character at 3/4 angle, showing depth and dimension
3. FULL BODY BACK VIEW - Character from behind, showing back details
4. FULL BODY SIDE VIEW - Character in profile, left or right side
5. HEAD/FACE CLOSE-UP - Detailed facial features, front-facing

LABELING REQUIREMENTS:
- Add a clear label "[{char_tag}]" prominently on the sheet
- Label each view (FRONT, 3/4, BACK, SIDE, CLOSE-UP)
- Include the character name "{char_name}" as a title

LAYOUT REFERENCE:
Use the composition and layout style shown in Figure 3 as a guide for arranging the character views.

STYLE REQUIREMENTS:
- Clean white or light neutral background
- Professional character design sheet layout
- Consistent lighting across all views
- High detail and quality rendering
- Character must be IDENTICAL across all views
- Stay TRUE to the reference character's identity"""

# Include template now that we have auto-resizing
input_params = {
    'prompt': prompt,
    'size': '2K',
    'aspect_ratio': 'match_input_image',
    'image_input': [aspect_url, katy_url, template_url]
}

headers = {
    'Authorization': f'Bearer {api_key}',
    'Content-Type': 'application/json',
    'Prefer': 'wait'
}

create_url = 'https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions'
body = json.dumps({'input': input_params}).encode('utf-8')

print(f'\nTotal payload size: {len(body) / 1024:.1f} KB')
print('Sending request...')

try:
    req = request.Request(create_url, data=body, headers=headers, method='POST')
    with request.urlopen(req, timeout=300) as resp:
        result = json.loads(resp.read().decode('utf-8'))
    
    status = result.get('status')
    print(f'Status: {status}')
    
    # Poll if needed
    if status in ('starting', 'processing'):
        poll_url = result.get('urls', {}).get('get')
        for i in range(120):
            time.sleep(1)
            poll_req = request.Request(poll_url, headers={'Authorization': f'Bearer {api_key}'})
            with request.urlopen(poll_req, timeout=30) as poll_resp:
                result = json.loads(poll_resp.read().decode('utf-8'))
            status = result.get('status')
            if status == 'succeeded':
                break
            elif status in ('failed', 'canceled'):
                print(f'Failed: {result.get("error")}')
                sys.exit(1)
            if i % 10 == 0:
                print(f'  Polling... {i}s')
    
    output = result.get('output', [])
    if output:
        img_url = output[0]
        print(f'\nSuccess!')
        print(f'Output: {img_url}')
        
        # Download and save
        with request.urlopen(img_url, timeout=60) as img_resp:
            img_data = img_resp.read()
        
        out_path = Path('projects/Genscape_Journey_of_Creator_and_IP/inputs/characters/anything_katy/anything_katy_character_reference_sheet.png')
        out_path.write_bytes(img_data)
        print(f'Saved: {out_path}')
    else:
        print(f'No output. Error: {result.get("error")}')
        
except Exception as e:
    print(f'Error: {e}')

