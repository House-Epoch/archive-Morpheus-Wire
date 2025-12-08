#!/usr/bin/env python3
"""Chunk Validator - Claude Haiku-based validation for document chunks.

Validates chunks before persistence using Claude Haiku for:
- JSON structure validation
- Reference tag validation (characters, locations, props)
- Content coherence checks
- Format compliance

Uses smaller token limits and strict validation settings for fast, reliable validation.

Usage:
    from chunk_validator import ChunkValidator, ValidationResult
    
    validator = ChunkValidator()
    result = validator.validate(chunk)
    
    if result.is_valid:
        # Proceed with persistence
    else:
        # Handle validation errors
        print(result.errors)
"""

from __future__ import annotations

import json
import re
import os
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any, Set
from pathlib import Path

# Import LLM selector for Haiku validation calls
try:
    from llm_selector import generate_text, LLM_REGISTRY
except ImportError:
    generate_text = None
    LLM_REGISTRY = {}

# Import chunk types
try:
    from chunk_manager import Chunk, ChunkStatus
except ImportError:
    Chunk = None
    ChunkStatus = None


class ValidationType(Enum):
    """Types of validation to perform."""
    JSON_STRUCTURE = "json_structure"
    REFERENCE_TAGS = "reference_tags"
    CONTENT_COHERENCE = "content_coherence"
    FORMAT_COMPLIANCE = "format_compliance"
    ALL = "all"


@dataclass
class ValidationResult:
    """Result of chunk validation."""
    is_valid: bool = True
    validation_type: str = ValidationType.ALL.value
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    validated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    validator_model: str = "claude-haiku"
    raw_response: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "is_valid": self.is_valid,
            "validation_type": self.validation_type,
            "errors": self.errors,
            "warnings": self.warnings,
            "suggestions": self.suggestions,
            "validated_at": self.validated_at,
            "validator_model": self.validator_model
        }


# Reference tag patterns for validation
TAG_PATTERNS = {
    "character": re.compile(r'\[CHAR:([^\]]+)\]'),
    "location": re.compile(r'\[LOC:([^\]]+)\]'),
    "prop": re.compile(r'\[PROP:([^\]]+)\]'),
    "event": re.compile(r'\[EVENT:([^\]]+)\]'),
    "time": re.compile(r'\[TIME:([^\]]+)\]'),
}


class ChunkValidator:
    """Validates document chunks using Claude Haiku."""
    
    # Haiku validation settings
    HAIKU_MODEL = "claude-haiku"
    MAX_VALIDATION_TOKENS = 500  # Small output for validation
    VALIDATION_TEMPERATURE = 0.0  # Deterministic validation
    
    def __init__(
        self,
        known_tags: Optional[Dict[str, Set[str]]] = None,
        strict_mode: bool = True,
        use_llm: bool = True
    ):
        """Initialize validator.
        
        Args:
            known_tags: Dictionary of known valid tags by type
            strict_mode: If True, unknown tags are errors; if False, warnings
            use_llm: Whether to use LLM for validation (can be disabled for testing)
        """
        self.known_tags = known_tags or {
            "character": set(),
            "location": set(),
            "prop": set(),
            "event": set(),
            "time": set()
        }
        self.strict_mode = strict_mode
        self.use_llm = use_llm and generate_text is not None
    
    def validate(
        self,
        chunk: "Chunk",
        validation_types: Optional[List[ValidationType]] = None
    ) -> ValidationResult:
        """Validate a chunk.
        
        Args:
            chunk: Chunk to validate
            validation_types: Types of validation to perform (all if None)
            
        Returns:
            ValidationResult with validation outcome
        """
        if validation_types is None:
            validation_types = [ValidationType.ALL]
        
        result = ValidationResult()
        content = chunk.content
        
        # Determine which validations to run
        run_all = ValidationType.ALL in validation_types
        
        # JSON structure validation
        if run_all or ValidationType.JSON_STRUCTURE in validation_types:
            json_result = self._validate_json_structure(content)
            self._merge_results(result, json_result)
        
        # Reference tag validation
        if run_all or ValidationType.REFERENCE_TAGS in validation_types:
            tag_result = self._validate_reference_tags(content)
            self._merge_results(result, tag_result)
        
        # Content coherence (LLM-based)
        if self.use_llm and (run_all or ValidationType.CONTENT_COHERENCE in validation_types):
            coherence_result = self._validate_content_coherence(content, chunk.metadata.section)
            self._merge_results(result, coherence_result)
        
        # Format compliance
        if run_all or ValidationType.FORMAT_COMPLIANCE in validation_types:
            format_result = self._validate_format_compliance(content, chunk.metadata.document_type)
            self._merge_results(result, format_result)

        return result

    def _merge_results(self, target: ValidationResult, source: ValidationResult) -> None:
        """Merge source validation result into target."""
        if not source.is_valid:
            target.is_valid = False
        target.errors.extend(source.errors)
        target.warnings.extend(source.warnings)
        target.suggestions.extend(source.suggestions)

    def _validate_json_structure(self, content: str) -> ValidationResult:
        """Validate JSON structure if content appears to be JSON."""
        result = ValidationResult(validation_type=ValidationType.JSON_STRUCTURE.value)

        # Check if content looks like JSON
        stripped = content.strip()
        if not (stripped.startswith('{') or stripped.startswith('[')):
            return result  # Not JSON, skip validation

        try:
            parsed = json.loads(content)

            # Check for common issues
            if isinstance(parsed, dict):
                # Check for empty required fields
                for key, value in parsed.items():
                    if value is None or value == "":
                        result.warnings.append(f"Empty value for key: {key}")

        except json.JSONDecodeError as e:
            result.is_valid = False
            result.errors.append(f"Invalid JSON structure: {str(e)}")

        return result

    def _validate_reference_tags(self, content: str) -> ValidationResult:
        """Validate reference tags in content."""
        result = ValidationResult(validation_type=ValidationType.REFERENCE_TAGS.value)

        for tag_type, pattern in TAG_PATTERNS.items():
            matches = pattern.findall(content)

            for tag_value in matches:
                # Check if tag is known
                if self.known_tags.get(tag_type) and tag_value not in self.known_tags[tag_type]:
                    msg = f"Unknown {tag_type} tag: [{tag_type.upper()}:{tag_value}]"
                    if self.strict_mode:
                        result.is_valid = False
                        result.errors.append(msg)
                    else:
                        result.warnings.append(msg)

        # Check for malformed tags
        malformed_pattern = re.compile(r'\[[A-Z]+:[^\]]*$')
        if malformed_pattern.search(content):
            result.is_valid = False
            result.errors.append("Malformed reference tag detected (unclosed bracket)")

        return result

    def _validate_content_coherence(self, content: str, section: str) -> ValidationResult:
        """Validate content coherence using Claude Haiku."""
        result = ValidationResult(validation_type=ValidationType.CONTENT_COHERENCE.value)

        if not self.use_llm:
            return result

        prompt = f"""Validate this document chunk for coherence and completeness.
Section: {section}

Content:
{content[:2000]}  # Limit content to avoid token issues

Respond with JSON only:
{{"is_valid": true/false, "errors": ["list of errors"], "warnings": ["list of warnings"]}}"""

        try:
            response = generate_text(
                prompt=prompt,
                model_key=self.HAIKU_MODEL,
                max_tokens=self.MAX_VALIDATION_TOKENS,
                temperature=self.VALIDATION_TEMPERATURE
            )

            result.raw_response = response

            # Parse response
            try:
                # Extract JSON from response
                json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
                if json_match:
                    parsed = json.loads(json_match.group())
                    result.is_valid = parsed.get("is_valid", True)
                    result.errors.extend(parsed.get("errors", []))
                    result.warnings.extend(parsed.get("warnings", []))
            except json.JSONDecodeError:
                result.warnings.append("Could not parse LLM validation response")

        except Exception as e:
            result.warnings.append(f"LLM validation failed: {str(e)}")

        return result

    def _validate_format_compliance(self, content: str, document_type: str) -> ValidationResult:
        """Validate format compliance based on document type."""
        result = ValidationResult(validation_type=ValidationType.FORMAT_COMPLIANCE.value)

        # Document-type specific validation
        if document_type == "world_bible":
            # World bible should be JSON
            if not content.strip().startswith('{') and not content.strip().startswith('['):
                result.warnings.append("World bible content should be JSON formatted")

        elif document_type == "storyboard_prompts":
            # Check for required prompt structure
            if "Shot" not in content and "shot" not in content.lower():
                result.warnings.append("Storyboard prompt should contain shot references")

        # Check for excessive length
        if len(content) > 10000:
            result.warnings.append("Chunk content exceeds recommended length (10000 chars)")

        # Check for minimum content
        if len(content.strip()) < 50:
            result.is_valid = False
            result.errors.append("Chunk content too short (minimum 50 chars)")

        return result

    def add_known_tags(self, tag_type: str, tags: List[str]) -> None:
        """Add known valid tags for validation.

        Args:
            tag_type: Type of tag (character, location, prop, etc.)
            tags: List of valid tag values
        """
        if tag_type not in self.known_tags:
            self.known_tags[tag_type] = set()
        self.known_tags[tag_type].update(tags)

    def load_tags_from_world_bible(self, world_bible_path: Path) -> None:
        """Load known tags from a world bible file.

        Args:
            world_bible_path: Path to world bible JSON file
        """
        try:
            with open(world_bible_path, 'r', encoding='utf-8') as f:
                world_bible = json.load(f)

            # Extract character names
            if "characters" in world_bible:
                for char in world_bible["characters"]:
                    if isinstance(char, dict) and "name" in char:
                        self.known_tags["character"].add(char["name"])

            # Extract location names
            if "locations" in world_bible:
                for loc in world_bible["locations"]:
                    if isinstance(loc, dict) and "name" in loc:
                        self.known_tags["location"].add(loc["name"])

            # Extract prop names
            if "props" in world_bible:
                for prop in world_bible["props"]:
                    if isinstance(prop, dict) and "name" in prop:
                        self.known_tags["prop"].add(prop["name"])

        except (json.JSONDecodeError, IOError, KeyError):
            pass


def create_chunk_validator_callback(
    known_tags: Optional[Dict[str, Set[str]]] = None,
    strict_mode: bool = True
) -> callable:
    """Create a validation callback for ChunkManager.

    Args:
        known_tags: Dictionary of known valid tags
        strict_mode: Whether to use strict validation

    Returns:
        Validation callback function
    """
    validator = ChunkValidator(known_tags=known_tags, strict_mode=strict_mode)

    def validate_chunk(chunk: "Chunk") -> bool:
        result = validator.validate(chunk)
        chunk.metadata.validation_result = result.to_dict()
        chunk.metadata.validation_errors = result.errors
        return result.is_valid

    return validate_chunk

