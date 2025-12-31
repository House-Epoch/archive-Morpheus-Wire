import requests
import json

content = """A courtesan at a legendary brothel risks everything in a high-stakes game of Go to win her freedom and pursue true love with a humble florist who doesn't know she exists.

Scene 1:
Mei's private chamber on the upper floor of Lu Xian brothel
The first blush of dawn painted the silk curtains of [LOC_MEI_BEDROOM_DIR_S] in shades of rose and gold..."""

payload = {
    "content": content,
    "input_type": "text",
    "generators": ["image"]
}

try:
    r = requests.post('http://localhost:8000/api/cinepro/generate', json=payload, timeout=120)
    print(f"Status: {r.status_code}")
    print(f"Response: {r.text[:2000] if len(r.text) > 2000 else r.text}")
except Exception as e:
    print(f"Error: {e}")

