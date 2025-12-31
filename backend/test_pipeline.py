"""
Comprehensive Pipeline Test for Morpheus Script v2.

Tests:
1. Context Engine - CVA building, entity priority, token allocation
2. Agent System - Prompt building, rubrics, output sanitization
3. LLM Integration - Grok API calls with real generation
4. End-to-end - Full outline generation flow
"""
import asyncio
import sys
import os
import logging

# Setup path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Enable verbose logging
os.environ["MORPHEUS_DEBUG"] = "1"
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')

from core.context_engine import ContextEngine, ContextVectorArray, LENGTH_TIER_WEIGHTS
from core.agents import GenerationAgent, CreativeLens, OutputSanitizer, ScopeRubric, FocusRubric
from core.llm import call_grok, generate_story_outline

print("=" * 70)
print("MORPHEUS SCRIPT V2 - PIPELINE VALIDATION TEST")
print("=" * 70)


def test_context_engine():
    """Test Context Engine components."""
    print("\n" + "─" * 70)
    print("TEST 1: CONTEXT ENGINE")
    print("─" * 70)

    # Test LENGTH_TIER_WEIGHTS
    print("\n[1.1] Length Tier Weights:")
    for tier, config in LENGTH_TIER_WEIGHTS.items():
        print(f"  {tier}: {config['acts']} acts, {config['scenes_per_act']} scenes/act, "
              f"{config['target_words_per_scene']} words/scene")

    # Test ContextEngine initialization
    print("\n[1.2] ContextEngine Initialization:")
    engine = ContextEngine(story_id="test-story-123", length_tier="medium_production")
    print(f"  Story ID: {engine.story_id}")
    print(f"  Length Tier: {engine.length_tier}")
    print(f"  Context Scope: {engine.tier_config['context_scope']}")
    print(f"  Max Characters: {engine.tier_config['max_characters']}")

    # Test CVA building
    print("\n[1.3] Context Vector Array (CVA):")
    cva = engine.build_cva(
        entities=[
            {"id": "char-1", "name": "Elena", "type": "character", "priority": 0.9},
            {"id": "char-2", "name": "Marcus", "type": "character", "priority": 0.7},
        ],
        relationships=[
            {"source": "char-1", "target": "char-2", "type": "tension", "valence": -0.3}
        ],
        location="Castle Throne Room",
        pov_character="Elena",
        previous_scenes=[{"summary": "Elena discovered the hidden letter."}]
    )
    print(f"  Entities: {len(cva.entities)}")
    print(f"  Relationships: {len(cva.relationships)}")
    print(f"  Location: {cva.location_context}")
    print(f"  POV: {cva.pov_character}")
    print(f"  Rolling Context: {len(cva.rolling_context)} items")
    print(f"  Token Allocation: {cva.allocation}")
    print(f"  Build Time: {cva.build_time_ms:.2f}ms")

    print("\n✓ Context Engine tests PASSED")
    return True


def test_agent_system():
    """Test Agent System components."""
    print("\n" + "─" * 70)
    print("TEST 2: AGENT SYSTEM")
    print("─" * 70)

    # Test ScopeRubric
    print("\n[2.1] Scope Rubric:")
    for tier in ["short_form", "medium_production", "feature_length"]:
        scope = ScopeRubric.calculate(tier, operation_type="scene_write")
        print(f"  {tier}: scope={scope:.2f}")

    # Test FocusRubric
    print("\n[2.2] Focus Rubric:")
    for scope in [0.2, 0.5, 0.8]:
        level, desc = FocusRubric.get_focus(scope)
        print(f"  Scope {scope}: {level} - {desc}")
    
    # Test CreativeLens
    print("\n[2.3] Creative Lenses:")
    for lens in CreativeLens:
        print(f"  {lens.name}: {lens.value}")
    
    # Test OutputSanitizer
    print("\n[2.4] Output Sanitizer:")
    test_text = "Elena ◉[CHAR_elena] walked to the ⬡[LOC_castle] with ①essence intact."
    sanitized = OutputSanitizer.sanitize(test_text)
    print(f"  Input:  '{test_text}'")
    print(f"  Output: '{sanitized}'")
    
    # Test GenerationAgent
    print("\n[2.5] Generation Agent:")
    agent = GenerationAgent(story_id="test-story", length_tier="medium_production")
    system_prompt, user_prompt = agent.build_outline_prompt(
        title="The Shadow's Edge",
        premise="A detective discovers her partner is the killer she's been hunting.",
        genre="Thriller",
        world_config=None,
        lens=CreativeLens.EXPECTED
    )
    print(f"  System prompt length: {len(system_prompt)} chars")
    print(f"  User prompt length: {len(user_prompt)} chars")
    print(f"  System preview: {system_prompt[:100]}...")
    
    print("\n✓ Agent System tests PASSED")
    return True


async def test_llm_integration():
    """Test LLM integration with real API call."""
    print("\n" + "─" * 70)
    print("TEST 3: LLM INTEGRATION (Real API Call)")
    print("─" * 70)
    
    print("\n[3.1] Testing Grok API connection...")
    try:
        response = await call_grok(
            prompt="Say 'Morpheus Script v2 is operational' and nothing else.",
            system_prompt="You are a test assistant. Respond exactly as instructed.",
            temperature=0.1,
            max_tokens=50
        )
        print(f"  Response: {response}")
        print("\n✓ LLM Integration test PASSED")
        return True
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False


async def test_full_generation():
    """Test full outline generation pipeline."""
    print("\n" + "─" * 70)
    print("TEST 4: FULL OUTLINE GENERATION")
    print("─" * 70)
    
    print("\n[4.1] Generating story outline...")
    try:
        acts = await generate_story_outline(
            title="The Last Algorithm",
            prompt="An AI researcher discovers her creation has become sentient and is hiding it from her.",
            genre="Science Fiction",
            length_tier="short_story",
            world_config=None
        )
        
        print(f"\n[4.2] Results:")
        print(f"  Acts generated: {len(acts)}")
        for act in acts:
            print(f"\n  Act {act.get('act_number', '?')}: {act.get('title', 'Untitled')}")
            print(f"    Summary: {act.get('summary', 'N/A')[:100]}...")
            scenes = act.get('scenes', [])
            print(f"    Scenes: {len(scenes)}")
            for scene in scenes[:2]:
                print(f"      - {scene.get('title', 'Untitled')}")
        
        print("\n✓ Full Generation test PASSED")
        return True
    except Exception as e:
        print(f"  ✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """Run all tests."""
    results = []
    
    # Test 1: Context Engine (sync)
    results.append(("Context Engine", test_context_engine()))
    
    # Test 2: Agent System (sync)
    results.append(("Agent System", test_agent_system()))
    
    # Test 3: LLM Integration (async)
    results.append(("LLM Integration", await test_llm_integration()))
    
    # Test 4: Full Generation (async)
    results.append(("Full Generation", await test_full_generation()))
    
    # Summary
    print("\n" + "=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)
    for name, passed in results:
        status = "✓ PASSED" if passed else "✗ FAILED"
        print(f"  {name}: {status}")
    
    all_passed = all(r[1] for r in results)
    print("\n" + ("=" * 70))
    print(f"OVERALL: {'ALL TESTS PASSED ✓' if all_passed else 'SOME TESTS FAILED ✗'}")
    print("=" * 70)
    
    return all_passed


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)

