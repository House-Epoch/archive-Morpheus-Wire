"""Test raw extraction response from Grok."""

import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from app.llm import get_grok_client
from app.llm.prompts import EXTRACTION_SYSTEM, build_extraction_prompt
from app.config import settings

TEST_INPUT = """A virtuous courtesan in feudal China stakes her freedom on a strategic game of Go against a military general, using wit and allure to escape her gilded cage and find true love with a humble florist.

Scene 1: Mei's private chamber overlooking the merchant district
The first light of dawn filters through the latticed windows of Mei's chamber, casting delicate shadows across the silk tapestries that adorn the walls of the Li Xuan Brothel. She kneels at her vanity, her reflection caught between ornate bronze mirrors.

Scene 2: Interior workspace behind the main display area
The interior of Lin's Flower Shop breathes with humid warmth, shelves lined with ceramic pots housing orchids in various stages of bloom. Lin moves between his charges with methodical precision, checking soil dampness with his fingertips.

Scene 3: Mei's private chamber, late afternoon
The afternoon sun slants through the latticed windows of Mei's chamber, casting geometric patterns across the low lacquered table where she has arranged the Go board with meticulous care. General Zhoa enters with measured military stride.

Characters: Mei (courtesan protagonist), Lin (florist love interest), General Zhoa (antagonist)
Locations: Li Xuan Brothel, Lin's Flower Shop, Merchant District
Objects: Go board, orchids, jade comb, bronze mirrors, silk tapestries
"""


async def main():
    grok = get_grok_client()
    
    user_prompt = build_extraction_prompt(TEST_INPUT, "synopsis")
    
    print("="*70)
    print("SYSTEM PROMPT:")
    print("="*70)
    print(EXTRACTION_SYSTEM[:1000])
    print("... [truncated]")
    
    print("\n" + "="*70)
    print("USER PROMPT:")
    print("="*70)
    print(user_prompt[:500])
    print("... [truncated]")
    
    print("\n" + "="*70)
    print("CALLING GROK API...")
    print("="*70)
    
    raw_response = await grok.complete(
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {"role": "user", "content": user_prompt}
        ],
        max_tokens=settings.EXTRACTION_MAX_TOKENS,
        response_format={"type": "json_object"}
    )
    
    print(f"\nResponse length: {len(raw_response)} chars")
    
    # Save raw response
    output_file = Path(__file__).parent / "raw_extraction_response.json"
    with open(output_file, "w") as f:
        f.write(raw_response)
    print(f"Raw response saved to: {output_file}")
    
    # Try to parse
    print("\n" + "="*70)
    print("PARSING RESPONSE...")
    print("="*70)
    
    try:
        data = json.loads(raw_response)
        print(f"SUCCESS! Parsed {len(data.get('entities', []))} entities")
        
        # Pretty print first entity
        if data.get("entities"):
            print("\nFirst entity:")
            print(json.dumps(data["entities"][0], indent=2))
    except json.JSONDecodeError as e:
        print(f"PARSE ERROR: {e}")
        print("\nLast 500 chars of response:")
        print(raw_response[-500:])


if __name__ == "__main__":
    asyncio.run(main())

