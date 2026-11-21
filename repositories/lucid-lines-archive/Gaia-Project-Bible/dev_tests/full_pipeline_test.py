"""Full pipeline test - captures verbose output at each stage."""

import asyncio
import json
import httpx
from pathlib import Path
from datetime import datetime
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


class PipelineResults:
    """Collects results from each pipeline stage."""
    def __init__(self):
        self.stages = {}
        self.start_time = datetime.now()

    def add_stage(self, name: str, data: dict, status_code: int = 200):
        self.stages[name] = {
            "timestamp": datetime.now().isoformat(),
            "status_code": status_code,
            "data": data
        }
        print(f"\n{'='*70}")
        print(f"STAGE: {name} (HTTP {status_code})")
        print(f"{'='*70}")
        formatted = json.dumps(data, indent=2, default=str)
        print(formatted[:3000])
        if len(formatted) > 3000:
            print("\n... [truncated for console - see full JSON file]")

    def save(self, filename: str):
        output = {
            "test_run": self.start_time.isoformat(),
            "model": "grok-4-1-fast",
            "input_text": TEST_INPUT,
            "stages": self.stages
        }
        with open(filename, "w") as f:
            json.dump(output, f, indent=2, default=str)
        print(f"\n\n{'='*70}")
        print(f"FULL RESULTS SAVED TO: {filename}")
        print(f"{'='*70}")


async def main():
    from supabase import create_client
    from app.config import settings

    results = PipelineResults()

    # Auth
    client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
    auth = client.auth.sign_in_with_password({"email": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD})
    token = auth.session.access_token

    async with httpx.AsyncClient(timeout=300.0) as http:
        headers = {"Authorization": f"Bearer {token}"}
        project_id = None
        entity_id = None

        try:
            # Create project
            proj = await http.post(f"{API_BASE}/api/v1/projects", headers=headers, json={
                "name": "Pipeline Test - Full Verbose",
                "description": "Testing full pipeline with verbose output"
            })
            project_id = proj.json()["id"]
            print(f"\nCreated project: {project_id}")

            # ================================================================
            # STAGE 1: EXTRACTION - Extract entities from story
            # ================================================================
            print("\n\n>>> Running STAGE 1: EXTRACTION...")
            extract = await http.post(
                f"{API_BASE}/api/v1/extraction/extract?project_id={project_id}",
                headers=headers,
                json={"project_id": project_id, "input_text": TEST_INPUT, "input_type": "synopsis"}
            )
            results.add_stage("1_EXTRACTION", extract.json(), extract.status_code)

            if extract.status_code != 200:
                print(f"Extraction failed: {extract.json()}")
                return

            entities = extract.json().get("entities", [])
            if not entities:
                print("No entities extracted!")
                return

            # Pick first character for deeper pipeline testing (using canonical prefix)
            char_entity = next((e for e in entities if e["category_prefix"] == "CHAR_"), entities[0])
            extraction_id = char_entity["id"]
            print(f"\nSelected entity for pipeline: {char_entity['suggested_name']} ({extraction_id})")

            # ================================================================
            # STAGE 2: ACCEPT ENTITY - Convert extraction to entity
            # ================================================================
            print("\n\n>>> Running STAGE 2: ACCEPT ENTITY...")
            accept = await http.post(
                f"{API_BASE}/api/v1/extraction/accept/{extraction_id}?project_id={project_id}",
                headers=headers
            )
            results.add_stage("2_ACCEPT_ENTITY", accept.json(), accept.status_code)

            if accept.status_code != 200:
                print(f"Accept failed: {accept.json()}")
                return

            entity_id = accept.json().get("id")
            print(f"Entity created: {entity_id}")

            # ================================================================
            # STAGE 3: PROPOSALS - Generate 3 foundation proposals
            # ================================================================
            print("\n\n>>> Running STAGE 3: PROPOSALS...")
            proposals = await http.post(
                f"{API_BASE}/api/v1/proposals/generate?entity_id={entity_id}",
                headers=headers,
                json={"entity_id": entity_id, "user_guidance": None, "refresh": False}
            )
            results.add_stage("3_PROPOSALS", proposals.json(), proposals.status_code)

            if proposals.status_code != 200:
                print(f"Proposals failed: {proposals.json()}")
            else:
                proposal_set_id = proposals.json().get("id")
                proposal_list = proposals.json().get("proposals", [])

                if proposal_list:
                    # ================================================================
                    # STAGE 4: SYNTHESIS - Lock in foundation with selected proposal
                    # ================================================================
                    print("\n\n>>> Running STAGE 4: SYNTHESIS...")
                    selected = proposal_list[0]  # Select first proposal
                    synthesis = await http.post(
                        f"{API_BASE}/api/v1/synthesis/lock-in?entity_id={entity_id}",
                        headers=headers,
                        json={
                            "entity_id": entity_id,
                            "selection": selected["fields"],
                            "selection_type": "select"
                        }
                    )
                    results.add_stage("4_SYNTHESIS", synthesis.json(), synthesis.status_code)

                    if synthesis.status_code == 200:
                        # ================================================================
                        # STAGE 5: INFERENCE - Infer all profile fields
                        # ================================================================
                        print("\n\n>>> Running STAGE 5: INFERENCE (all fields)...")
                        inference = await http.post(
                            f"{API_BASE}/api/v1/inference/infer-all/{entity_id}?entity_id={entity_id}",
                            headers=headers
                        )
                        results.add_stage("5_INFERENCE", inference.json(), inference.status_code)

            # ================================================================
            # STAGE 6: GET FINAL ENTITY - Full entity with all data
            # ================================================================
            print("\n\n>>> Running STAGE 6: GET FINAL ENTITY...")
            final = await http.get(
                f"{API_BASE}/api/v1/entities/{entity_id}?entity_id={entity_id}",
                headers=headers
            )
            results.add_stage("6_FINAL_ENTITY", final.json(), final.status_code)

        finally:
            # Save results
            output_file = Path(__file__).parent / "pipeline_full_results.json"
            results.save(str(output_file))

            # Cleanup
            if project_id:
                await http.delete(f"{API_BASE}/api/v1/projects/{project_id}", headers=headers)
                print("\nCleaned up project")


if __name__ == "__main__":
    asyncio.run(main())

