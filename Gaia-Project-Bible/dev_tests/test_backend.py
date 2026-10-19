"""
World Bible Builder - Backend Systematic Tests
Tests all backend operations and logs results.

Test User: thrivingnik@gmail.com / Hava1221!
Test Input: The Virtuous Courtesan (orchids story from CineProAgent)
"""

import asyncio
import json
import sys
import os
from datetime import datetime
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

# Test configuration
TEST_USER_EMAIL = "thrivingnik@gmail.com"
TEST_USER_PASSWORD = "Hava1221!"

# The Virtuous Courtesan synopsis (orchids story)
TEST_INPUT = """A virtuous courtesan in feudal China stakes her freedom on a strategic game of Go against a military general, using wit and allure to escape her gilded cage and find true love with a humble florist.

Scene 1:
Mei's private chamber overlooking the merchant district
The first light of dawn filters through the latticed windows of Mei's chamber, casting delicate shadows across the silk tapestries that adorn the walls of the Li Xuan Brothel. She kneels at her vanity, her reflection caught between ornate bronze mirrors that multiply her image into infinity—a beautiful prisoner repeated endlessly.

Scene 2:
Interior workspace behind the main display area
The interior of Lin's Flower Shop breathes with humid warmth, shelves lined with ceramic pots housing orchids in various stages of bloom. Lin moves between his charges with methodical precision, checking soil dampness with his fingertips.

Scene 3:
Mei's private chamber, late afternoon
The afternoon sun slants through the latticed windows of Mei's chamber, casting geometric patterns across the low lacquered table where she has arranged the Go board with meticulous care. General Zhoa enters with measured military stride, his crimson silk robes billowing.

Characters: Mei (courtesan), Lin (florist), General Zhoa (antagonist)
Locations: Li Xuan Brothel, Lin's Flower Shop, Merchant District
Objects: Go board, orchids, jade comb, bronze mirrors
"""

class TestLogger:
    """Logger for test results."""
    
    def __init__(self, log_file: str):
        self.log_file = log_file
        self.results = []
        self.start_time = datetime.now()
        
    def log(self, test_name: str, status: str, details: str = "", data: dict = None):
        result = {
            "timestamp": datetime.now().isoformat(),
            "test": test_name,
            "status": status,
            "details": details,
            "data": data
        }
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
            "skipped": len([r for r in self.results if r["status"] == "SKIP"]),
            "results": self.results
        }
        with open(self.log_file, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"\nResults saved to: {self.log_file}")
        return summary


async def test_config_loading(logger: TestLogger):
    """Test 1: Configuration Loading"""
    try:
        from app.config import settings
        
        checks = [
            ("SUPABASE_URL", bool(settings.SUPABASE_URL)),
            ("SUPABASE_KEY", bool(settings.SUPABASE_KEY)),
            ("SUPABASE_SERVICE_KEY", bool(settings.SUPABASE_SERVICE_KEY)),
            ("GROK_API_KEY", bool(settings.GROK_API_KEY)),
        ]
        
        all_pass = all(c[1] for c in checks)
        missing = [c[0] for c in checks if not c[1]]
        
        if all_pass:
            logger.log("Config Loading", "PASS", "All required settings loaded")
        else:
            logger.log("Config Loading", "FAIL", f"Missing: {missing}")
            
        return all_pass
    except Exception as e:
        logger.log("Config Loading", "FAIL", str(e))
        return False


async def test_supabase_connection(logger: TestLogger):
    """Test 2: Supabase Connection"""
    try:
        from app.db.supabase import init_supabase, get_supabase_client, close_supabase
        
        await init_supabase()
        client = get_supabase_client()
        
        # Test connection by checking if we can query
        response = client.table("gaia_bible_projects").select("id").limit(1).execute()
        
        logger.log("Supabase Connection", "PASS", "Connected successfully")
        return True
    except Exception as e:
        logger.log("Supabase Connection", "FAIL", str(e))
        return False


async def test_supabase_auth(logger: TestLogger):
    """Test 3: Supabase Authentication"""
    try:
        from supabase import create_client
        from app.config import settings
        
        client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        
        # Sign in with test user
        auth_response = client.auth.sign_in_with_password({
            "email": TEST_USER_EMAIL,
            "password": TEST_USER_PASSWORD
        })
        
        if auth_response.user:
            logger.log("Supabase Auth", "PASS", f"User: {auth_response.user.email}", 
                      {"user_id": auth_response.user.id, "access_token": auth_response.session.access_token[:50] + "..."})
            return auth_response
        else:
            logger.log("Supabase Auth", "FAIL", "No user returned")
            return None
    except Exception as e:
        logger.log("Supabase Auth", "FAIL", str(e))
        return None


async def test_grok_connection(logger: TestLogger):
    """Test 4: Grok API Connection"""
    try:
        from app.llm.grok_client import get_grok_client

        client = get_grok_client()

        # Simple test completion
        response = await client.fast_complete(
            messages=[{"role": "user", "content": "Say 'Hello World Bible Builder' in exactly 5 words."}],
            max_tokens=50
        )

        logger.log("Grok API Connection", "PASS", f"Response: {response[:100]}")
        return True
    except Exception as e:
        logger.log("Grok API Connection", "FAIL", str(e))
        return False


async def test_models_import(logger: TestLogger):
    """Test 5: Pydantic Models Import"""
    try:
        from app.models.project import Project, ProjectCreate, User
        from app.models.entity import Entity, EntityCreate
        from app.models.extraction import ExtractionRequest, ExtractionResult
        from app.models.proposal import ProposalSet, ProposalRequest
        from app.models.synthesis import SynthesisRequest, SynthesisResult
        from app.models.cascade import CascadeNotification

        logger.log("Models Import", "PASS", "All models imported successfully")
        return True
    except Exception as e:
        logger.log("Models Import", "FAIL", str(e))
        return False


async def test_services_import(logger: TestLogger):
    """Test 6: Core Services Import"""
    try:
        from app.core.extraction_service import ExtractionService
        from app.core.proposal_service import ProposalService
        from app.core.synthesis_service import SynthesisService
        from app.core.inference_service import InferenceService
        from app.core.cascade_service import CascadeService
        from app.core.export_service import ExportService

        logger.log("Services Import", "PASS", "All services imported successfully")
        return True
    except Exception as e:
        logger.log("Services Import", "FAIL", str(e))
        return False


async def test_fastapi_app(logger: TestLogger):
    """Test 7: FastAPI App Initialization"""
    try:
        from app.main import app

        # Check routes are registered
        routes = [r.path for r in app.routes]
        expected = ["/health", "/api/v1/projects", "/api/v1/entities"]

        found = [e for e in expected if any(e in r for r in routes)]

        if len(found) >= 2:
            logger.log("FastAPI App", "PASS", f"Routes found: {len(routes)}")
            return True
        else:
            logger.log("FastAPI App", "FAIL", f"Missing routes. Found: {routes[:10]}")
            return False
    except Exception as e:
        logger.log("FastAPI App", "FAIL", str(e))
        return False


async def test_database_tables(logger: TestLogger):
    """Test 8: Database Tables Exist"""
    try:
        from app.db.supabase import get_supabase_admin

        admin = get_supabase_admin()

        tables = [
            "gaia_bible_projects",
            "gaia_bible_entities",
            "gaia_bible_entity_fields",
            "gaia_bible_extraction_results",
            "gaia_bible_foundation_proposals",
            "gaia_bible_cascade_notifications"
        ]

        results = {}
        for table in tables:
            try:
                response = admin.table(table).select("id").limit(1).execute()
                results[table] = "EXISTS"
            except Exception as e:
                results[table] = f"MISSING: {str(e)[:50]}"

        existing = [t for t, s in results.items() if s == "EXISTS"]
        missing = [t for t, s in results.items() if s != "EXISTS"]

        if len(missing) == 0:
            logger.log("Database Tables", "PASS", f"All {len(tables)} tables exist")
        else:
            logger.log("Database Tables", "FAIL", f"Missing: {missing}", results)

        return len(missing) == 0
    except Exception as e:
        logger.log("Database Tables", "FAIL", str(e))
        return False


async def run_all_tests():
    """Run all backend tests."""
    print("=" * 60)
    print("WORLD BIBLE BUILDER - BACKEND TESTS")
    print(f"Started: {datetime.now().isoformat()}")
    print("=" * 60)

    log_file = Path(__file__).parent / f"backend_test_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    logger = TestLogger(str(log_file))

    print("\n[1/8] Testing Configuration...")
    await test_config_loading(logger)

    print("\n[2/8] Testing Supabase Connection...")
    await test_supabase_connection(logger)

    print("\n[3/8] Testing Supabase Authentication...")
    auth = await test_supabase_auth(logger)

    print("\n[4/8] Testing Grok API Connection...")
    await test_grok_connection(logger)

    print("\n[5/8] Testing Models Import...")
    await test_models_import(logger)

    print("\n[6/8] Testing Services Import...")
    await test_services_import(logger)

    print("\n[7/8] Testing FastAPI App...")
    await test_fastapi_app(logger)

    print("\n[8/8] Testing Database Tables...")
    await test_database_tables(logger)

    # Save results
    print("\n" + "=" * 60)
    summary = logger.save()
    print(f"SUMMARY: {summary['passed']}/{summary['total_tests']} passed")
    print("=" * 60)

    return summary


if __name__ == "__main__":
    asyncio.run(run_all_tests())

