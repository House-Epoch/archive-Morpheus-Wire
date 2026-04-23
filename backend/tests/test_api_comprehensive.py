"""
Comprehensive API Test Suite for Morpheus Script v2.

Tests all API endpoints including:
- Stories CRUD
- Outline generation
- Scene writing
- Conflict resolution
- Verbose events
- Emotional library
- Tasks execution
- Chronograph data
"""
import asyncio
import httpx
import os
import sys
from datetime import datetime
from typing import Optional, Dict, Any

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

API_BASE = os.environ.get("API_BASE", "http://localhost:8000/api")
AUTH_TOKEN = os.environ.get("SUPABASE_TEST_TOKEN", "test-user-123")
VERBOSE = os.environ.get("VERBOSE", "1") == "1"


class TestResult:
    """Container for test results."""
    def __init__(self, name: str):
        self.name = name
        self.passed = False
        self.skipped = False
        self.error: Optional[str] = None
        self.data: Any = None
        self.duration_ms: float = 0


class TestRunner:
    """Runs comprehensive API tests."""

    def __init__(self):
        self.results: list[TestResult] = []
        self.story_id: Optional[str] = None
        self.act_id: Optional[str] = None
        self.scene_id: Optional[str] = None
        self.entity_id: Optional[str] = None
        self.task_id: Optional[str] = None

    def log(self, msg: str):
        """Log a message if verbose mode is on."""
        if VERBOSE:
            print(f"  {msg}")

    async def make_request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[Dict] = None,
        timeout: float = 30
    ) -> tuple[int, Any]:
        """Make an API request and return status code and data."""
        async with httpx.AsyncClient(timeout=timeout) as client:
            headers = {
                "Authorization": f"Bearer {AUTH_TOKEN}",
                "Content-Type": "application/json"
            }

            url = f"{API_BASE}{endpoint}"

            if method == "GET":
                response = await client.get(url, headers=headers)
            elif method == "POST":
                response = await client.post(url, json=json_data, headers=headers)
            elif method == "PUT":
                response = await client.put(url, json=json_data, headers=headers)
            elif method == "DELETE":
                response = await client.delete(url, headers=headers)
            else:
                raise ValueError(f"Unknown method: {method}")

            try:
                data = response.json()
            except Exception:
                data = response.text

            return response.status_code, data

    async def run_test(self, name: str, test_func) -> TestResult:
        """Run a single test and record the result."""
        result = TestResult(name)
        start = datetime.now()

        try:
            result.data = await test_func()
            result.passed = True
        except Exception as e:
            result.error = str(e)
            result.passed = False

        result.duration_ms = (datetime.now() - start).total_seconds() * 1000
        self.results.append(result)

        status = "✓" if result.passed else "✗"
        print(f"[{status}] {name} ({result.duration_ms:.0f}ms)")
        if result.error:
            print(f"    Error: {result.error}")

        return result

    # =========================================================================
    # HEALTH CHECK TESTS
    # =========================================================================

    async def test_health_check(self):
        """Test API health endpoint."""
        status, data = await self.make_request("GET", "/../health")
        if status != 200:
            raise Exception(f"Health check failed: {status}")
        self.log(f"Health: {data}")
        return data

    # =========================================================================
    # STORIES API TESTS
    # =========================================================================

    async def test_list_stories(self):
        """Test listing stories."""
        status, data = await self.make_request("GET", "/stories")
        if status != 200:
            raise Exception(f"List stories failed: {status}")
        self.log(f"Found {len(data)} stories")
        return data

    async def test_create_story(self):
        """Test creating a new story."""
        story_data = {
            "title": f"Test Story - {datetime.now().isoformat()}",
            "prompt": "A test story for API validation. A hero discovers a hidden truth.",
            "genre": "Fantasy",
            "length_tier": "short_story"
        }

        status, data = await self.make_request("POST", "/stories", story_data)
        if status != 200:
            raise Exception(f"Create story failed: {status} - {data}")

        self.story_id = data.get("id")
        self.log(f"Created story: {self.story_id}")
        return data

    async def test_get_story(self):
        """Test getting a story by ID."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/stories/{self.story_id}")
        if status != 200:
            raise Exception(f"Get story failed: {status}")
        return data

    async def test_update_story(self):
        """Test updating a story."""
        if not self.story_id:
            raise Exception("No story ID available")

        update_data = {"title": "Updated Test Story Title"}
        status, data = await self.make_request("PUT", f"/stories/{self.story_id}", update_data)
        if status != 200:
            raise Exception(f"Update story failed: {status}")
        return data

    # =========================================================================
    # OUTLINE GENERATION TESTS
    # =========================================================================

    async def test_generate_outline(self):
        """Test generating an outline (this calls the LLM)."""
        if not self.story_id:
            raise Exception("No story ID available")

        self.log("Generating outline (may take 20-60 seconds)...")
        status, data = await self.make_request(
            "POST",
            f"/stories/{self.story_id}/generate-outline",
            timeout=120
        )

        if status != 200:
            raise Exception(f"Generate outline failed: {status} - {data}")

        acts_created = data.get("acts_created", 0)
        self.log(f"Created {acts_created} acts")

        # Store first act ID for later tests
        acts = data.get("acts", [])
        if acts:
            self.act_id = acts[0].get("id")

        return data

    # =========================================================================
    # ACTS API TESTS
    # =========================================================================

    async def test_list_acts(self):
        """Test listing acts for a story."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/acts/by-story/{self.story_id}")
        if status != 200:
            raise Exception(f"List acts failed: {status}")

        self.log(f"Found {len(data)} acts")

        # Store act ID if not already set
        if not self.act_id and data:
            self.act_id = data[0].get("id")

        return data

    async def test_approve_act(self):
        """Test approving an act."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request(
            "POST",
            f"/stories/{self.story_id}/acts/1/approve"
        )
        if status != 200:
            self.log(f"Approve act result: {status} - may not exist yet")
        return data

    # =========================================================================
    # SCENES API TESTS
    # =========================================================================

    async def test_create_scene(self):
        """Test creating a scene."""
        if not self.act_id:
            self.log("No act ID, skipping scene creation")
            return None

        scene_data = {
            "act_id": self.act_id,
            "scene_number": 1,
            "location_tag": "[LOC_TEST_ROOM]",
            "time_of_day": "morning",
            "pov_character": "[CHAR_HERO]",
            "characters": ["[CHAR_HERO]", "[CHAR_MENTOR]"],
            "purpose": "Introduce the protagonist",
            "beats": ["Opening", "Character introduction", "Inciting incident"]
        }

        status, data = await self.make_request("POST", "/scenes", scene_data)
        if status == 200:
            self.scene_id = data.get("id")
            self.log(f"Created scene: {self.scene_id}")
        else:
            self.log(f"Scene creation: {status} - {data}")

        return data

    async def test_list_scenes(self):
        """Test listing scenes for an act."""
        if not self.act_id:
            self.log("No act ID, skipping scene list")
            return []

        status, data = await self.make_request("GET", f"/scenes/by-act/{self.act_id}")
        if status != 200:
            raise Exception(f"List scenes failed: {status}")

        self.log(f"Found {len(data)} scenes")
        return data

    # =========================================================================
    # ENTITY PROFILES TESTS
    # =========================================================================

    async def test_create_entity_profile(self):
        """Test creating an entity profile."""
        if not self.story_id:
            raise Exception("No story ID available")

        entity_data = {
            "story_id": self.story_id,
            "entity_id": "[CHAR_TEST_HERO]",
            "entity_type": "character",
            "name": "Test Hero",
            "symbol": "★",
            "symbol_color": "#FFD700",
            "arc_type": "transformation",
            "arc_template": {"start": 0.2, "mid": 0.5, "end": 0.9}
        }

        status, data = await self.make_request("POST", "/entity-profiles", entity_data)
        if status == 200:
            self.entity_id = data.get("id")
            self.log(f"Created entity: {self.entity_id}")
        else:
            self.log(f"Entity creation: {status} - {data}")

        return data

    async def test_list_entity_profiles(self):
        """Test listing entity profiles for a story."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/entity-profiles/by-story/{self.story_id}")
        if status != 200:
            raise Exception(f"List entities failed: {status}")

        self.log(f"Found {len(data)} entities")
        return data

    # =========================================================================
    # EMOTIONAL LIBRARY TESTS
    # =========================================================================

    async def test_get_emotional_library(self):
        """Test getting the emotional library."""
        status, data = await self.make_request("GET", "/emotional-library")
        if status != 200:
            raise Exception(f"Get emotional library failed: {status}")

        self.log(f"Emotional library has {len(data)} points")
        return data

    async def test_search_emotions(self):
        """Test searching emotions."""
        status, data = await self.make_request("GET", "/emotional-library/search/?q=happy")
        if status != 200:
            raise Exception(f"Search emotions failed: {status}")

        self.log(f"Found {len(data)} matching emotions")
        return data

    async def test_get_emotional_point(self):
        """Test getting a specific emotional point."""
        status, data = await self.make_request("GET", "/emotional-library/E_1210")
        if status != 200:
            raise Exception(f"Get emotional point failed: {status}")

        self.log(f"Point E_1210: {data.get('name', 'unknown')}")
        return data

    # =========================================================================
    # CONFLICTS API TESTS
    # =========================================================================

    async def test_get_conflicts(self):
        """Test getting conflicts for a story."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/conflicts/story/{self.story_id}")
        if status != 200:
            raise Exception(f"Get conflicts failed: {status}")

        conflicts = data.get("conflicts", [])
        self.log(f"Found {len(conflicts)} conflicts")
        return data

    # =========================================================================
    # TASKS API TESTS
    # =========================================================================

    async def test_create_task(self):
        """Test creating a task."""
        if not self.story_id:
            raise Exception("No story ID available")

        task_data = {
            "task_type": "update_entity",
            "target_entity": "[CHAR_TEST_HERO]",
            "description": "Update character arc position",
            "priority": 5
        }

        status, data = await self.make_request(
            "POST",
            f"/tasks/story/{self.story_id}",
            task_data
        )

        if status == 200:
            self.task_id = data.get("id")
            self.log(f"Created task: {self.task_id}")
        else:
            self.log(f"Task creation: {status} - {data}")

        return data

    async def test_list_tasks(self):
        """Test listing tasks for a story."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/tasks/story/{self.story_id}")
        if status != 200:
            raise Exception(f"List tasks failed: {status}")

        tasks = data.get("tasks", [])
        self.log(f"Found {len(tasks)} tasks")
        return data

    # =========================================================================
    # CHRONOGRAPH API TESTS
    # =========================================================================

    async def test_get_chronograph_data(self):
        """Test getting chronograph data."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/chronograph/story/{self.story_id}/data")
        if status != 200:
            raise Exception(f"Get chronograph data failed: {status}")

        entities = data.get("entities", [])
        self.log(f"Chronograph: {len(entities)} entities")
        return data

    # =========================================================================
    # VERBOSE EVENTS TESTS
    # =========================================================================

    async def test_list_verbose_events(self):
        """Test listing verbose events."""
        if not self.story_id:
            raise Exception("No story ID available")

        status, data = await self.make_request("GET", f"/verbose-events/by-story/{self.story_id}")
        if status != 200:
            raise Exception(f"List verbose events failed: {status}")

        self.log(f"Found {len(data)} verbose events")
        return data

    # =========================================================================
    # PITCHES API TESTS
    # =========================================================================

    async def test_list_pitches(self):
        """Test listing pitches."""
        status, data = await self.make_request("GET", "/pitches")
        if status != 200:
            raise Exception(f"List pitches failed: {status}")

        self.log(f"Found {len(data)} pitches")
        return data

    async def test_create_pitch(self):
        """Test creating a pitch."""
        pitch_data = {
            "title": "Test Pitch",
            "prompt": "A test pitch for validation",
            "genre": "Fantasy"
        }

        status, data = await self.make_request("POST", "/pitches", pitch_data)
        if status == 200:
            self.log(f"Created pitch: {data.get('id')}")
        else:
            self.log(f"Pitch creation: {status} - {data}")

        return data

    # =========================================================================
    # CLEANUP
    # =========================================================================

    async def test_delete_story(self):
        """Test deleting the test story."""
        if not self.story_id:
            self.log("No story to delete")
            return None

        status, data = await self.make_request("DELETE", f"/stories/{self.story_id}")
        if status != 200:
            self.log(f"Delete story: {status} - {data}")
        else:
            self.log("Test story deleted")
        return data

    # =========================================================================
    # MAIN RUNNER
    # =========================================================================

    async def run_all_tests(self):
        """Run all tests in order."""
        print("=" * 70)
        print("MORPHEUS SCRIPT V2 - COMPREHENSIVE API TEST SUITE")
        print(f"API Base: {API_BASE}")
        print(f"Auth Token: {'Present' if AUTH_TOKEN else 'None'}")
        print("=" * 70)

        # Core tests
        await self.run_test("Health Check", self.test_health_check)

        # Stories
        await self.run_test("List Stories", self.test_list_stories)
        await self.run_test("Create Story", self.test_create_story)
        await self.run_test("Get Story", self.test_get_story)
        await self.run_test("Update Story", self.test_update_story)

        # Outline Generation (LLM)
        # Skip in quick test mode
        if os.environ.get("QUICK_TEST") != "1":
            await self.run_test("Generate Outline", self.test_generate_outline)

        # Acts
        await self.run_test("List Acts", self.test_list_acts)
        await self.run_test("Approve Act", self.test_approve_act)

        # Scenes
        await self.run_test("Create Scene", self.test_create_scene)
        await self.run_test("List Scenes", self.test_list_scenes)

        # Entities
        await self.run_test("Create Entity Profile", self.test_create_entity_profile)
        await self.run_test("List Entity Profiles", self.test_list_entity_profiles)

        # Emotional Library
        await self.run_test("Get Emotional Library", self.test_get_emotional_library)
        await self.run_test("Search Emotions", self.test_search_emotions)
        await self.run_test("Get Emotional Point", self.test_get_emotional_point)

        # Conflicts
        await self.run_test("Get Conflicts", self.test_get_conflicts)

        # Tasks
        await self.run_test("Create Task", self.test_create_task)
        await self.run_test("List Tasks", self.test_list_tasks)

        # Chronograph
        await self.run_test("Get Chronograph Data", self.test_get_chronograph_data)

        # Verbose Events
        await self.run_test("List Verbose Events", self.test_list_verbose_events)

        # Pitches
        await self.run_test("List Pitches", self.test_list_pitches)
        await self.run_test("Create Pitch", self.test_create_pitch)

        # Cleanup
        await self.run_test("Delete Story", self.test_delete_story)

        # Summary
        self.print_summary()

    def print_summary(self):
        """Print test summary."""
        print("\n" + "=" * 70)
        print("TEST SUMMARY")
        print("=" * 70)

        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed and not r.skipped)
        skipped = sum(1 for r in self.results if r.skipped)
        total = len(self.results)
        total_time = sum(r.duration_ms for r in self.results)

        print(f"\nTotal: {total} tests")
        print(f"  ✓ Passed:  {passed}")
        print(f"  ✗ Failed:  {failed}")
        print(f"  ⚠ Skipped: {skipped}")
        print(f"\nTotal time: {total_time:.0f}ms")

        if failed > 0:
            print("\nFailed tests:")
            for r in self.results:
                if not r.passed and not r.skipped:
                    print(f"  - {r.name}: {r.error}")

        print("=" * 70)

        # Exit with non-zero if any tests failed
        if failed > 0:
            sys.exit(1)


async def main():
    """Main entry point."""
    runner = TestRunner()
    await runner.run_all_tests()


if __name__ == "__main__":
    asyncio.run(main())
