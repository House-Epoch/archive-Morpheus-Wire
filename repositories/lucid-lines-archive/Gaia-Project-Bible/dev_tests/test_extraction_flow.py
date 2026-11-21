"""
World Bible Builder - Extraction Flow Test
Tests the complete extraction flow with the Virtuous Courtesan story.

Test User: thrivingnik@gmail.com / Hava1221!
"""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

# Test configuration
TEST_USER_EMAIL = "thrivingnik@gmail.com"
TEST_USER_PASSWORD = "Hava1221!"
API_BASE = "http://localhost:8000"

# The Virtuous Courtesan synopsis (orchids story from CineProAgent)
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


class TestLogger:
    def __init__(self, log_file: str):
        self.log_file = log_file
        self.results = []
        self.start_time = datetime.now()
        
    def log(self, test_name: str, status: str, details: str = "", data: dict = None):
        result = {"timestamp": datetime.now().isoformat(), "test": test_name, "status": status, "details": details, "data": data}
        self.results.append(result)
        icon = "✓" if status == "PASS" else "✗" if status == "FAIL" else "○"
        print(f"  {icon} {test_name}: {status} - {details}")
        
    def save(self):
        summary = {
            "run_date": self.start_time.isoformat(),
            "duration_seconds": (datetime.now() - self.start_time).total_seconds(),
            "total_tests": len(self.results),
            "passed": len([r for r in self.results if r["status"] == "PASS"]),
            "failed": len([r for r in self.results if r["status"] == "FAIL"]),
            "results": self.results
        }
        with open(self.log_file, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"\nResults saved to: {self.log_file}")
        return summary


async def get_auth_token():
    """Get Supabase auth token for test user."""
    from supabase import create_client
    from app.config import settings
    
    client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
    auth = client.auth.sign_in_with_password({"email": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD})
    return auth.session.access_token, auth.user.id


async def test_create_project(logger: TestLogger, client: httpx.AsyncClient, token: str):
    """Test creating a new project."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.post(
            f"{API_BASE}/api/v1/projects",
            headers=headers,
            json={
                "name": "The Virtuous Courtesan",
                "description": "Test project with orchids story"
            }
        )
        if response.status_code in [200, 201]:
            project = response.json()
            logger.log("Create Project", "PASS", f"Created: {project.get('name')}", {"project_id": project.get("id")})
            return project.get("id")
        else:
            logger.log("Create Project", "FAIL", f"Status: {response.status_code}, {response.text}")
            return None
    except Exception as e:
        logger.log("Create Project", "FAIL", str(e))
        return None


async def test_extraction(logger: TestLogger, client: httpx.AsyncClient, token: str, project_id: str):
    """Test entity extraction from the orchids story."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        # project_id goes in query params for verify_project_access dependency
        response = await client.post(
            f"{API_BASE}/api/v1/extraction/extract?project_id={project_id}",
            headers=headers,
            json={
                "project_id": project_id,
                "input_text": TEST_INPUT,
                "input_type": "synopsis"
            },
            timeout=120.0  # LLM calls can take time
        )
        if response.status_code == 200:
            result = response.json()
            entities = result.get("entities", [])
            logger.log("Entity Extraction", "PASS",
                      f"Extracted {len(entities)} entities",
                      {"entities": [e.get("suggested_name") for e in entities]})
            return result
        else:
            logger.log("Entity Extraction", "FAIL", f"Status: {response.status_code}, {response.text}")
            return None
    except Exception as e:
        logger.log("Entity Extraction", "FAIL", str(e))
        return None


async def test_cleanup(logger: TestLogger, client: httpx.AsyncClient, token: str, project_id: str):
    """Clean up test project."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.delete(f"{API_BASE}/api/v1/projects/{project_id}", headers=headers)
        if response.status_code in [200, 204]:
            logger.log("Cleanup", "PASS", "Test project deleted")
        else:
            logger.log("Cleanup", "SKIP", f"Could not delete: {response.status_code}")
    except Exception as e:
        logger.log("Cleanup", "SKIP", str(e))


async def run_extraction_tests():
    """Run extraction flow tests."""
    print("=" * 60)
    print("WORLD BIBLE BUILDER - EXTRACTION FLOW TESTS")
    print(f"Started: {datetime.now().isoformat()}")
    print("Using: The Virtuous Courtesan (orchids story)")
    print("=" * 60)
    
    log_file = Path(__file__).parent / f"extraction_flow_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    logger = TestLogger(str(log_file))
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        print("\n[1/4] Getting auth token...")
        try:
            token, user_id = await get_auth_token()
            logger.log("Authentication", "PASS", f"User ID: {user_id[:8]}...")
        except Exception as e:
            logger.log("Authentication", "FAIL", str(e))
            return logger.save()
        
        print("\n[2/4] Creating test project...")
        project_id = await test_create_project(logger, client, token)
        
        if project_id:
            print("\n[3/4] Testing entity extraction (this may take 30-60 seconds)...")
            await test_extraction(logger, client, token, project_id)
            
            print("\n[4/4] Cleaning up...")
            await test_cleanup(logger, client, token, project_id)
        else:
            logger.log("Entity Extraction", "SKIP", "No project created")
            logger.log("Cleanup", "SKIP", "No project to clean up")
    
    print("\n" + "=" * 60)
    summary = logger.save()
    print(f"SUMMARY: {summary['passed']}/{summary['total_tests']} passed")
    print("=" * 60)
    return summary


if __name__ == "__main__":
    asyncio.run(run_extraction_tests())

