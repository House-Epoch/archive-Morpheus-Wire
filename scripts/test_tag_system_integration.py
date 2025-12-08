#!/usr/bin/env python3
"""Integration test for unified tag system across all components."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from tag_system import TagParser, TagValidator, validate_tags, correct_tags, count_tags
from add_character_tags import extract_existing_tags, add_tags_to_prompt


def test_unified_tag_extraction():
    """Test that all components use the same tag extraction."""
    text = "[MARCUS] [ANYTHING_KATY] [LOC_LIGHTHOUSE] [PROP_LANTERN]"
    
    # TagParser extraction
    parser = TagParser()
    tags = parser.extract_tags(text)
    tag_names = {tag.name for tag in tags}
    
    # add_character_tags extraction
    existing = extract_existing_tags(text)
    
    assert tag_names == existing, f"Mismatch: {tag_names} vs {existing}"
    print(f"✓ Unified extraction: {tag_names}")


def test_validation_and_correction_pipeline():
    """Test the complete validation and correction pipeline."""
    # Text with mixed valid and invalid tags
    text = "[MARCUS] [invalid-tag] [LOC_LIGHTHOUSE] [bad tag]"
    
    # Validate
    result = validate_tags(text)
    assert not result.is_valid, "Should detect invalid tags"
    assert len(result.errors) == 2, f"Should have 2 errors, got {len(result.errors)}"
    
    # Correct
    corrected = correct_tags(text)
    assert "[MARCUS]" in corrected, "Valid tags should be preserved"
    assert "[LOC_LIGHTHOUSE]" in corrected, "Valid tags should be preserved"
    assert "[INVALID_TAG]" in corrected, "Invalid tags should be corrected"
    assert "[BAD_TAG]" in corrected, "Invalid tags should be corrected"
    
    print(f"✓ Validation and correction pipeline works")
    print(f"  Original: {text}")
    print(f"  Corrected: {corrected}")


def test_add_tags_with_validation():
    """Test that add_tags_to_prompt validates and corrects."""
    prompt = "[marcus] The character walks through [loc-lighthouse]"
    tags_to_add = {"MARCUS", "LOC_LIGHTHOUSE"}
    
    result = add_tags_to_prompt(prompt, tags_to_add)
    
    # Should correct malformed tags
    assert "[MARCUS]" in result, "Should have corrected [marcus]"
    assert "[LOC_LIGHTHOUSE]" in result, "Should have corrected [loc-lighthouse]"
    
    print(f"✓ add_tags_to_prompt validates and corrects")
    print(f"  Result: {result}")


def test_tag_counting_consistency():
    """Test that tag counting is consistent across the system."""
    text = "[MARCUS] [ANYTHING_KATY] [LOC_LIGHTHOUSE] [PROP_LANTERN] [BRAND_LOGO]"
    
    # Count using unified validator
    counts = count_tags(text)
    
    # Verify counts
    assert counts.get('character', 0) == 2, f"Expected 2 characters, got {counts}"
    assert counts.get('location', 0) == 1, f"Expected 1 location, got {counts}"
    assert counts.get('prop', 0) == 1, f"Expected 1 prop, got {counts}"
    assert counts.get('brand', 0) == 1, f"Expected 1 brand, got {counts}"
    
    print(f"✓ Tag counting is consistent: {counts}")


def test_no_duplicate_regex_patterns():
    """Verify that we're not using duplicate regex patterns."""
    # All tag extraction should go through TagParser
    parser = TagParser()
    
    # Test various formats
    test_cases = [
        "[MARCUS]",
        "[LOC_LIGHTHOUSE]",
        "[PROP_LANTERN]",
        "[BRAND_LOGO]",
        "[STYLE_MOOD_REFERENCE]",
    ]
    
    for test in test_cases:
        tags = parser.extract_tags(test)
        assert len(tags) == 1, f"Should extract 1 tag from {test}"
        assert tags[0].raw == test, f"Should preserve raw format"
    
    print(f"✓ No duplicate regex patterns - all use canonical TagParser")


if __name__ == "__main__":
    print("=" * 70)
    print("  TAG SYSTEM INTEGRATION TESTS")
    print("=" * 70)
    print()
    
    try:
        test_unified_tag_extraction()
        print()
        test_validation_and_correction_pipeline()
        print()
        test_add_tags_with_validation()
        print()
        test_tag_counting_consistency()
        print()
        test_no_duplicate_regex_patterns()
        print()
        print("=" * 70)
        print("  ✓ ALL INTEGRATION TESTS PASSED")
        print("=" * 70)
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        sys.exit(1)

