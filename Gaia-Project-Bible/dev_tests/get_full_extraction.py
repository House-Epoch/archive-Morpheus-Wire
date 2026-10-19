"""Get full extraction results with descriptions."""

import asyncio
import json
import httpx
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

TEST_USER_EMAIL = "thrivingnik@gmail.com"
TEST_USER_PASSWORD = "Hava1221!"
API_BASE = "http://localhost:8000"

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
    from supabase import create_client
    from app.config import settings
    
    # Auth
    client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
    auth = client.auth.sign_in_with_password({"email": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD})
    token = auth.session.access_token
    
    async with httpx.AsyncClient(timeout=120.0) as http:
        headers = {"Authorization": f"Bearer {token}"}
        
        # Create project
        proj = await http.post(f"{API_BASE}/api/v1/projects", headers=headers, json={
            "name": "Extraction Test - Full Results",
            "description": "Testing extraction with full entity details"
        })
        project_id = proj.json()["id"]
        print(f"Created project: {project_id}")
        
        # Run extraction
        print("Running extraction with grok-4-1-fast...")
        extract = await http.post(
            f"{API_BASE}/api/v1/extraction/extract?project_id={project_id}",
            headers=headers,
            json={
                "project_id": project_id,
                "input_text": TEST_INPUT,
                "input_type": "synopsis"
            }
        )
        
        result = extract.json()
        
        # Save full results
        output_file = Path(__file__).parent / "extraction_full_results.json"
        with open(output_file, "w") as f:
            json.dump(result, f, indent=2)
        print(f"Saved full results to: {output_file}")
        
        # Print summary
        print(f"\nExtraction Status: {extract.status_code}")
        if "entities" in result:
            print(f"Entities found: {len(result['entities'])}\n")
            for e in result["entities"]:
                name = e.get("suggested_name", "?")
                cat = e.get("category_prefix", "?")
                quote = e.get("source_quote", "")[:80] if e.get("source_quote") else "N/A"
                conf = e.get("confidence_score", 0)
                tier = e.get("confidence_tier", "?")
                print(f"  [{cat}] {name}")
                print(f"      Confidence: {conf} ({tier})")
                print(f"      Quote: {quote}...")
                print()
        else:
            print(f"Response: {result}")
        
        # Cleanup
        await http.delete(f"{API_BASE}/api/v1/projects/{project_id}", headers=headers)
        print("Cleaned up project")


if __name__ == "__main__":
    asyncio.run(main())

