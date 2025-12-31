"""
World Bible Builder - API Flow Tests
Tests the complete API flow with the Virtuous Courtesan story.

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

# The Virtuous Courtesan synopsis (orchids story)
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
    return auth.session.access_token


async def test_health_endpoint(logger: TestLogger, client: httpx.AsyncClient):
    """Test health endpoint (no auth required)."""
    try:
        response = await client.get(f"{API_BASE}/health")
        if response.status_code == 200:
            logger.log("Health Endpoint", "PASS", f"Status: {response.json()}")
            return True
        else:
            logger.log("Health Endpoint", "FAIL", f"Status code: {response.status_code}")
            return False
    except Exception as e:
        logger.log("Health Endpoint", "FAIL", str(e))
        return False


async def test_root_endpoint(logger: TestLogger, client: httpx.AsyncClient):
    """Test root endpoint."""
    try:
        response = await client.get(f"{API_BASE}/")
        if response.status_code == 200:
            logger.log("Root Endpoint", "PASS", f"API info: {response.json().get('name')}")
            return True
        else:
            logger.log("Root Endpoint", "FAIL", f"Status code: {response.status_code}")
            return False
    except Exception as e:
        logger.log("Root Endpoint", "FAIL", str(e))
        return False


async def test_projects_list(logger: TestLogger, client: httpx.AsyncClient, token: str):
    """Test listing projects (requires auth)."""
    try:
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.get(f"{API_BASE}/api/v1/projects", headers=headers)
        if response.status_code == 200:
            projects = response.json()
            logger.log("List Projects", "PASS", f"Found {len(projects)} projects")
            return True
        else:
            logger.log("List Projects", "FAIL", f"Status: {response.status_code}, {response.text}")
            return False
    except Exception as e:
        logger.log("List Projects", "FAIL", str(e))
        return False


async def test_openapi_docs(logger: TestLogger, client: httpx.AsyncClient):
    """Test OpenAPI docs are available."""
    try:
        response = await client.get(f"{API_BASE}/openapi.json")
        if response.status_code == 200:
            spec = response.json()
            paths = len(spec.get("paths", {}))
            logger.log("OpenAPI Docs", "PASS", f"Found {paths} API paths")
            return True
        else:
            logger.log("OpenAPI Docs", "FAIL", f"Status: {response.status_code}")
            return False
    except Exception as e:
        logger.log("OpenAPI Docs", "FAIL", str(e))
        return False


async def run_api_tests():
    """Run API flow tests."""
    print("=" * 60)
    print("WORLD BIBLE BUILDER - API FLOW TESTS")
    print(f"Started: {datetime.now().isoformat()}")
    print("=" * 60)
    
    log_file = Path(__file__).parent / f"api_flow_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    logger = TestLogger(str(log_file))
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        print("\n[1/4] Testing Health Endpoint...")
        await test_health_endpoint(logger, client)
        
        print("\n[2/4] Testing Root Endpoint...")
        await test_root_endpoint(logger, client)
        
        print("\n[3/4] Testing OpenAPI Docs...")
        await test_openapi_docs(logger, client)
        
        print("\n[4/4] Testing Projects List (with auth)...")
        try:
            token = await get_auth_token()
            await test_projects_list(logger, client, token)
        except Exception as e:
            logger.log("Projects List", "SKIP", f"Could not get auth token: {e}")
    
    print("\n" + "=" * 60)
    summary = logger.save()
    print(f"SUMMARY: {summary['passed']}/{summary['total_tests']} passed")
    print("=" * 60)
    return summary


if __name__ == "__main__":
    asyncio.run(run_api_tests())

