# Replicate Seedream 4.5 API Documentation

## Overview

Seedream 4.5 is ByteDance's image generation model available on Replicate. It supports text-to-image generation and image editing with reference images.

**Model ID**: `bytedance/seedream-4.5`  
**API Endpoint**: `https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions`

## Current Limitations (Beta)

⚠️ **IMPORTANT**: As of December 2025, Seedream 4.5 on Replicate is in BETA with these limitations:

- **Resolution**: Only "2K" is supported (no custom width/height)
- **Aspect Ratio**: Only "1:1" is supported (16:9, 9:16 coming soon)
- **4K and custom resolutions**: Coming soon

## Input Parameters

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `prompt` | string | ✅ Yes | - | Text prompt for image generation |
| `size` | enum | No | "2K" | Resolution. Only "2K" supported in beta |
| `aspect_ratio` | enum | No | "match_input_image" | Aspect ratio. Only "1:1" or "match_input_image" in beta |
| `image_input` | array[uri] | No | [] | List of 1-14 image URLs for reference/editing |
| `max_images` | integer | No | 1 | Max images to generate (1-15) |
| `sequential_image_generation` | enum | No | "disabled" | "disabled" or "auto" for multi-image generation |

### Enum Values

**size**:
- `"2K"` - 2K resolution (only option in beta)

**aspect_ratio**:
- `"match_input_image"` - Match the aspect ratio of input images
- `"1:1"` - Square output (only option in beta)

**sequential_image_generation**:
- `"disabled"` - Generate single image
- `"auto"` - Let model decide if multiple related images needed

## API Usage

### Authentication

```
Authorization: Bearer YOUR_REPLICATE_API_TOKEN
```

### Create Prediction (Synchronous)

```bash
curl -X POST https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions \
  -H "Authorization: Bearer $REPLICATE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Prefer: wait" \
  -d '{
    "input": {
      "prompt": "A beautiful sunset over mountains",
      "size": "2K",
      "aspect_ratio": "1:1"
    }
  }'
```

### With Reference Images (Image Editing)

```bash
curl -X POST https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions \
  -H "Authorization: Bearer $REPLICATE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Prefer: wait" \
  -d '{
    "input": {
      "prompt": "Transform Figure 1 into a watercolor painting style",
      "size": "2K",
      "aspect_ratio": "1:1",
      "image_input": [
        "https://example.com/reference1.jpg",
        "data:image/jpeg;base64,/9j/4AAQ..."
      ]
    }
  }'
```

### Response Format

```json
{
  "id": "prediction-id",
  "status": "succeeded",
  "output": [
    "https://replicate.delivery/pbxt/.../output.png"
  ]
}
```

## Python Example

```python
import os
import json
import urllib.request
import base64

def call_seedream(prompt, image_urls=None):
    api_key = os.getenv('REPLICATE_API_TOKEN')
    
    input_params = {
        "prompt": prompt,
        "size": "2K",
        "aspect_ratio": "1:1"
    }
    
    if image_urls:
        input_params["image_input"] = image_urls
    
    payload = json.dumps({"input": input_params}).encode()
    
    req = urllib.request.Request(
        "https://api.replicate.com/v1/models/bytedance/seedream-4.5/predictions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Prefer": "wait"
        }
    )
    
    with urllib.request.urlopen(req, timeout=300) as resp:
        result = json.loads(resp.read().decode())
        return result.get("output", [])

# Text-to-image
images = call_seedream("A futuristic city at night")

# Image editing with reference
images = call_seedream(
    "Apply the style of Figure 1 to create a portrait",
    image_urls=["https://example.com/style-ref.jpg"]
)
```

## Reference Image Guidelines

When using `image_input` for editing:
- Reference images as "Figure 1", "Figure 2", etc. in your prompt
- Up to 14 reference images supported
- Images can be URLs or base64 data URIs
- Total images (input + output) cannot exceed 15

## Prompt Tips

1. **Be specific**: Use clear, detailed descriptions
2. **Reference figures**: When editing, use "Figure 1", "Figure 2" to reference input images
3. **Style transfer**: "Apply the style of Figure 1 to..."
4. **Character consistency**: "Based on the character in Figure 1, create..."

## Environment Setup

```bash
# .env file
REPLICATE_API_TOKEN=r8_your_token_here
```

## Related Files

- `scripts/storyboard.py` - Main generation script using this API
- `scripts/check_replicate_schema.py` - Schema inspection utility

