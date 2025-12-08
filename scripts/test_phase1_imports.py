#!/usr/bin/env python3
"""Test Phase 1 imports - Verify new modules work correctly."""

import sys
from pathlib import Path

# Add scripts to path
scripts_dir = Path(__file__).parent
sys.path.insert(0, str(scripts_dir))

def test_config_manager():
    """Test config_manager imports and functionality."""
    print("\n" + "="*60)
    print("Testing config_manager.py")
    print("="*60)
    
    from config_manager import ConfigManager
    
    # Test models
    print("\n✓ ConfigManager imported successfully")
    print(f"  Models available: {list(ConfigManager.MODELS.keys())}")
    print(f"  Presets available: {list(ConfigManager.PROJECT_PRESETS.keys())}")
    print(f"  Quality thresholds: {ConfigManager.QUALITY}")
    print(f"  Features enabled: {ConfigManager.FEATURES}")
    
    # Test methods
    model = ConfigManager.get_model("gemini")
    print(f"\n✓ get_model('gemini'): {model['name']}")
    
    preset = ConfigManager.get_preset("2-4min")
    print(f"✓ get_preset('2-4min'): {preset['name']}")
    
    threshold = ConfigManager.get_quality_threshold("beat_writer")
    print(f"✓ get_quality_threshold('beat_writer'): {threshold}")
    
    feature = ConfigManager.is_feature_enabled("agentic_mode")
    print(f"✓ is_feature_enabled('agentic_mode'): {feature}")
    
    return True


def test_prometheus_exceptions():
    """Test prometheus_exceptions imports and functionality."""
    print("\n" + "="*60)
    print("Testing prometheus_exceptions.py")
    print("="*60)
    
    from prometheus_exceptions import (
        PrometheusError, APIError, ConfigError, ComponentError,
        ValidationError, FileError, LLMError, ContextEngineError,
        AgenticError, ErrorRecovery
    )
    
    print("\n✓ All exception classes imported successfully")
    print(f"  - PrometheusError")
    print(f"  - APIError")
    print(f"  - ConfigError")
    print(f"  - ComponentError")
    print(f"  - ValidationError")
    print(f"  - FileError")
    print(f"  - LLMError")
    print(f"  - ContextEngineError")
    print(f"  - AgenticError")
    
    # Test exception creation
    try:
        raise APIError("Test API error", {"endpoint": "/test", "status": 500})
    except APIError as e:
        print(f"\n✓ APIError raised and caught: {e}")
    
    # Test ErrorRecovery
    call_count = 0
    def test_func():
        nonlocal call_count
        call_count += 1
        if call_count < 2:
            raise APIError("Temporary error")
        return "Success"
    
    result = ErrorRecovery.retry_with_backoff(test_func, max_retries=3, initial_delay=0.1)
    print(f"✓ ErrorRecovery.retry_with_backoff worked: {result} (retried {call_count-1} times)")
    
    return True


def test_verbose_logger():
    """Test verbose_logger imports and functionality."""
    print("\n" + "="*60)
    print("Testing verbose_logger.py")
    print("="*60)
    
    from verbose_logger import VerboseLogger
    
    print("\n✓ VerboseLogger imported successfully")
    
    # Create logger
    logger = VerboseLogger("TestComponent", verbose=True)
    print(f"✓ VerboseLogger created for 'TestComponent'")
    
    # Test logging methods
    print("\nTesting logging output:")
    logger.log('planning', "This is a planning message")
    logger.log('success', "This is a success message")
    logger.log('error', "This is an error message")
    logger.step("Test Step")
    logger.section("Test Section")
    logger.quality_score(85.5, 80.0, True)
    logger.progress(5, 10, "Processing items")
    
    print("\n✓ All logging methods work correctly")
    
    return True


def test_gui_imports():
    """Test that GUI still imports correctly with new config_manager."""
    print("\n" + "="*60)
    print("Testing GUI imports with new config_manager")
    print("="*60)
    
    try:
        # Test project_wizard imports
        from gui.views.project_wizard import ProjectWizard
        print("\n✓ ProjectWizard imports successfully")
        
        # Test writer_dialog imports
        from gui.views.writer_dialog import WriterDialog
        print("✓ WriterDialog imports successfully")
        
        return True
    except Exception as e:
        print(f"\n✗ GUI import failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("PHASE 1 IMPORT TESTS - Verifying new modules")
    print("="*70)
    
    results = []
    
    try:
        results.append(("config_manager", test_config_manager()))
    except Exception as e:
        print(f"\n✗ config_manager test failed: {e}")
        import traceback
        traceback.print_exc()
        results.append(("config_manager", False))
    
    try:
        results.append(("prometheus_exceptions", test_prometheus_exceptions()))
    except Exception as e:
        print(f"\n✗ prometheus_exceptions test failed: {e}")
        import traceback
        traceback.print_exc()
        results.append(("prometheus_exceptions", False))
    
    try:
        results.append(("verbose_logger", test_verbose_logger()))
    except Exception as e:
        print(f"\n✗ verbose_logger test failed: {e}")
        import traceback
        traceback.print_exc()
        results.append(("verbose_logger", False))
    
    try:
        results.append(("gui_imports", test_gui_imports()))
    except Exception as e:
        print(f"\n✗ GUI imports test failed: {e}")
        import traceback
        traceback.print_exc()
        results.append(("gui_imports", False))
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    for name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {name}")
    
    all_passed = all(passed for _, passed in results)
    
    if all_passed:
        print("\n✓ All Phase 1 tests passed!")
        return 0
    else:
        print("\n✗ Some tests failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())

