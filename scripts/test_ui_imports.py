#!/usr/bin/env python3
"""Test that all UI files import correctly with cleaned-up code."""

import sys
from pathlib import Path

# Add scripts directory to path
scripts_dir = Path(__file__).parent
sys.path.insert(0, str(scripts_dir))

def test_imports():
    """Test all critical imports."""
    print("Testing imports with cleaned-up code...\n")
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: Core utilities
    try:
        from config_manager import ConfigManager
        from prometheus_exceptions import PrometheusError, APIError
        from verbose_logger import VerboseLogger
        from api_response_handler import APIResponseHandler
        from character_system import CharacterSystem
        from image_utils import ImageUtils
        print("✅ Core utilities imported successfully")
        tests_passed += 1
    except Exception as e:
        print(f"❌ Core utilities import failed: {e}")
        tests_failed += 1
    
    # Test 2: Shot list generator
    try:
        from shot_list_generator import run_shot_list_generator
        print("✅ shot_list_generator imported successfully")
        tests_passed += 1
    except Exception as e:
        print(f"❌ shot_list_generator import failed: {e}")
        tests_failed += 1
    
    # Test 3: Storyboard
    try:
        from storyboard import parse_storyboard, generate_shot
        print("✅ storyboard imported successfully")
        tests_passed += 1
    except Exception as e:
        print(f"❌ storyboard import failed: {e}")
        tests_failed += 1
    
    # Test 4: Story editor
    try:
        from story_editor import run_story_edit
        print("✅ story_editor imported successfully")
        tests_passed += 1
    except Exception as e:
        print(f"❌ story_editor import failed: {e}")
        tests_failed += 1
    
    # Test 5: Storyboard editor
    try:
        from storyboard_editor import main as storyboard_editor_main
        print("✅ storyboard_editor imported successfully")
        tests_passed += 1
    except Exception as e:
        print(f"❌ storyboard_editor import failed: {e}")
        tests_failed += 1
    
    print(f"\n{'='*50}")
    print(f"Tests Passed: {tests_passed}")
    print(f"Tests Failed: {tests_failed}")
    print(f"{'='*50}\n")
    
    return tests_failed == 0

if __name__ == "__main__":
    success = test_imports()
    sys.exit(0 if success else 1)

