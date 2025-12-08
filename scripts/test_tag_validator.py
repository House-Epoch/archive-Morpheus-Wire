#!/usr/bin/env python3
"""Test TagValidator - Unified tag validation and correction system."""

import sys
from pathlib import Path

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent))

from tag_system import TagValidator, validate_tags, correct_tags, count_tags


def test_valid_tags():
    """Test validation of valid tags."""
    validator = TagValidator()
    
    valid_texts = [
        "[MARCUS]",
        "[ANYTHING_KATY]",
        "[LOC_LIGHTHOUSE]",
        "[PROP_LANTERN]",
        "[BRAND_LOGO]",
        "[MARCUS] and [ANYTHING_KATY] in [LOC_LIGHTHOUSE]",
    ]
    
    for text in valid_texts:
        result = validator.validate_text(text)
        assert result.is_valid, f"Should be valid: {text}"
        print(f"✓ Valid: {text}")


def test_malformed_tags():
    """Test detection and correction of malformed tags."""
    validator = TagValidator()
    
    test_cases = [
        ("[marcus]", "[MARCUS]"),  # lowercase
        ("[Marcus]", "[MARCUS]"),  # mixed case
        ("[MARCUS ]", "[MARCUS]"),  # trailing space
        ("[ MARCUS]", "[MARCUS]"),  # leading space
        ("[MARCUS-KATY]", "[MARCUS_KATY]"),  # hyphen
        ("[MARCUS KATY]", "[MARCUS_KATY]"),  # space
        ("[LOC-LIGHTHOUSE]", "[LOC_LIGHTHOUSE]"),  # prefix with hyphen
    ]
    
    for malformed, expected in test_cases:
        result = validator.validate_text(malformed)
        assert not result.is_valid, f"Should be invalid: {malformed}"
        
        corrected = validator.correct_text(malformed)
        assert expected in corrected, f"Expected {expected} in {corrected}"
        print(f"✓ Corrected: {malformed} → {corrected}")


def test_tag_counting():
    """Test tag counting by type."""
    text = "[MARCUS] [ANYTHING_KATY] [LOC_LIGHTHOUSE] [PROP_LANTERN] [BRAND_LOGO]"
    counts = count_tags(text)
    
    assert counts.get('character', 0) == 2, f"Should have 2 character tags, got {counts}"
    assert counts.get('location', 0) == 1, f"Should have 1 location tag, got {counts}"
    assert counts.get('prop', 0) == 1, f"Should have 1 prop tag, got {counts}"
    assert counts.get('brand', 0) == 1, f"Should have 1 brand tag, got {counts}"
    
    print(f"✓ Tag counts: {counts}")


def test_mixed_valid_invalid():
    """Test text with both valid and invalid tags."""
    text = "[MARCUS] [invalid-tag] [LOC_LIGHTHOUSE] [bad tag]"
    result = validate_tags(text)
    
    assert not result.is_valid, "Should be invalid"
    assert len(result.errors) == 2, f"Should have 2 errors, got {len(result.errors)}"
    
    corrected = correct_tags(text)
    assert "[MARCUS]" in corrected, "Valid tags should be preserved"
    assert "[LOC_LIGHTHOUSE]" in corrected, "Valid tags should be preserved"
    
    print(f"✓ Mixed validation: {len(result.errors)} errors found and corrected")
    print(f"  Original: {text}")
    print(f"  Corrected: {corrected}")


if __name__ == "__main__":
    print("=" * 60)
    print("  TAG VALIDATOR TESTS")
    print("=" * 60)
    print()
    
    try:
        test_valid_tags()
        print()
        test_malformed_tags()
        print()
        test_tag_counting()
        print()
        test_mixed_valid_invalid()
        print()
        print("=" * 60)
        print("  ✓ ALL TESTS PASSED")
        print("=" * 60)
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        sys.exit(1)

