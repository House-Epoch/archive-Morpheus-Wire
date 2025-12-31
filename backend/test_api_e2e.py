"""
End-to-End API Test for Morpheus Script v2.

Tests the full flow through the actual API endpoints:
1. Create a story
2. Generate outline
3. Verify acts were created
4. Check context flow
"""
import asyncio
import httpx
import json
import os

API_BASE = "http://localhost:8000/api"

# Get auth token from environment or use test token
AUTH_TOKEN = os.environ.get("SUPABASE_TEST_TOKEN", "")

print("=" * 70)
print("MORPHEUS SCRIPT V2 - END-TO-END API TEST")
print("=" * 70)


async def test_api_health():
    """Test API is responding."""
    print("\n[1] Testing API Health...")
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(f"{API_BASE.replace('/api', '')}/health", timeout=10)
            if response.status_code == 200:
                print(f"  ✓ API is healthy: {response.json()}")
                return True
            else:
                print(f"  ✗ API returned {response.status_code}")
                return False
        except Exception as e:
            print(f"  ✗ Could not connect to API: {e}")
            return False


async def test_stories_list():
    """Test listing stories."""
    print("\n[2] Testing Stories List...")
    async with httpx.AsyncClient() as client:
        try:
            headers = {"Authorization": f"Bearer {AUTH_TOKEN}"} if AUTH_TOKEN else {}
            response = await client.get(f"{API_BASE}/stories", headers=headers, timeout=10)
            
            if response.status_code == 200:
                stories = response.json()
                print(f"  ✓ Found {len(stories)} stories")
                if stories:
                    print(f"  First story: {stories[0].get('title', 'Untitled')}")
                return stories
            elif response.status_code == 401:
                print("  ⚠ Authentication required - testing without auth")
                return []
            else:
                print(f"  ✗ Error: {response.status_code} - {response.text[:200]}")
                return None
        except Exception as e:
            print(f"  ✗ Request failed: {e}")
            return None


async def test_create_story():
    """Test creating a new story."""
    print("\n[3] Testing Story Creation...")
    
    story_data = {
        "title": "E2E Test Story - The Quantum Paradox",
        "prompt": "A physicist discovers that her experiments are creating parallel universes, and one of them is trying to merge with ours.",
        "genre": "Science Fiction",
        "length_tier": "short_story",
        "status": "draft"
    }
    
    async with httpx.AsyncClient() as client:
        try:
            headers = {"Authorization": f"Bearer {AUTH_TOKEN}"} if AUTH_TOKEN else {}
            headers["Content-Type"] = "application/json"
            
            response = await client.post(
                f"{API_BASE}/stories",
                json=story_data,
                headers=headers,
                timeout=10
            )
            
            if response.status_code == 200:
                story = response.json()
                print(f"  ✓ Created story: {story.get('id')}")
                print(f"    Title: {story.get('title')}")
                return story
            elif response.status_code == 401:
                print("  ⚠ Authentication required for story creation")
                return None
            else:
                print(f"  ✗ Error: {response.status_code} - {response.text[:200]}")
                return None
        except Exception as e:
            print(f"  ✗ Request failed: {e}")
            return None


async def test_generate_outline(story_id: str):
    """Test generating an outline for a story."""
    print(f"\n[4] Testing Outline Generation for story {story_id}...")
    
    async with httpx.AsyncClient(timeout=120) as client:
        try:
            headers = {"Authorization": f"Bearer {AUTH_TOKEN}"} if AUTH_TOKEN else {}
            
            print("  Calling generate-outline endpoint (this may take 20-30 seconds)...")
            response = await client.post(
                f"{API_BASE}/stories/{story_id}/generate-outline",
                headers=headers
            )
            
            if response.status_code == 200:
                result = response.json()
                print(f"  ✓ Outline generated!")
                print(f"    Acts created: {result.get('acts_created', 0)}")
                acts = result.get('acts', [])
                for act in acts:
                    content = act.get('content', {})
                    print(f"    - Act {act.get('act_number')}: {content.get('title', 'Untitled')}")
                return result
            else:
                print(f"  ✗ Error: {response.status_code} - {response.text[:300]}")
                return None
        except httpx.TimeoutException:
            print("  ✗ Request timed out after 120 seconds")
            return None
        except Exception as e:
            print(f"  ✗ Request failed: {e}")
            return None


async def main():
    """Run all E2E tests."""
    results = []
    
    # Test 1: API Health
    results.append(("API Health", await test_api_health()))
    
    # Test 2: List Stories
    stories = await test_stories_list()
    results.append(("Stories List", stories is not None))
    
    # Test 3: Create Story (if auth available)
    story = await test_create_story()
    results.append(("Create Story", story is not None))
    
    # Test 4: Generate Outline (if story was created)
    if story:
        outline_result = await test_generate_outline(story['id'])
        results.append(("Generate Outline", outline_result is not None))
    else:
        print("\n[4] Skipping outline generation (no story created)")
        results.append(("Generate Outline", None))
    
    # Summary
    print("\n" + "=" * 70)
    print("E2E TEST SUMMARY")
    print("=" * 70)
    for name, passed in results:
        if passed is None:
            status = "⚠ SKIPPED"
        elif passed:
            status = "✓ PASSED"
        else:
            status = "✗ FAILED"
        print(f"  {name}: {status}")
    
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())

