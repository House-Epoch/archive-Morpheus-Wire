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

"""Chunk and storyboard validation utilities.

This module is the primary client of the Haiku validator profile and the
standard JSON parsing pipeline for validator responses.
"""

# Import LLM selector for Haiku validation calls
try:
    from llm_selector import generate_text, get_llm_by_id
except ImportError:  # pragma: no cover - fallback for limited environments
    generate_text = None
    get_llm_by_id = lambda _id: None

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
    validator_model: str = "claude-haiku-validator"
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
    
    # Haiku validation settings (use dedicated validator profile)
    HAIKU_MODEL = "claude-haiku-validator"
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
        """Validate reference tags in content.

        Accepts both human-friendly [TYPE:Name] tags and canonical [TAG_STYLE]
        tags handled by tag_system. This validator focuses on the colon-style
        references and known-tags checks; higher-level canonicalization is
        handled by TagValidator.
        """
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

        # Check for malformed colon-style tags (e.g., missing closing bracket)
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

        # Import here to avoid circulars
        from json_configurator import parse_llm_json

        # Standardized strict JSON schema for coherence validation
        system_instructions = (
            "You are a VALIDATOR. Respond with ONLY valid JSON using this schema: "
            "{""is_valid"": true/false, ""errors"": [], ""warnings"": []}."
        )

        user_prompt = (
            "Validate this document chunk for coherence and completeness.\n"
            f"Section: {section}\n\n"
            "Content (truncated for validation):\n" + content[:2000]
        )

        try:
            config = get_llm_by_id(self.HAIKU_MODEL)
            if config is None or generate_text is None:
                result.warnings.append("Haiku validator model not available")
                return result

            response_obj = generate_text(
                config,
                prompt=user_prompt,
                system=system_instructions,
                temperature=self.VALIDATION_TEMPERATURE,
                max_tokens=self.MAX_VALIDATION_TOKENS,
            )

            # TextResponse from api_clients exposes `.text`
            response_text = getattr(response_obj, "text", str(response_obj))
            result.raw_response = response_text

            parsed = parse_llm_json(
                response_text,
                expected_keys=["is_valid", "errors", "warnings"],
                verbose=False,
            )

            if parsed is None:
                result.warnings.append("Could not parse LLM validation response")
                return result

            result.is_valid = parsed.get("is_valid", True)
            result.errors.extend(parsed.get("errors", []) or [])
            result.warnings.extend(parsed.get("warnings", []) or [])

        except Exception as e:  # pragma: no cover - defensive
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


# ============================================================================
#  STORYBOARD FORMAT VALIDATOR
# ============================================================================

# Expected format regex patterns
STORYBOARD_SHOT_PATTERN = re.compile(
    r'^SHOT\s+(\d+)\.(\d+[a-z]?)\s*\|\s*(.+)$',
    re.IGNORECASE | re.MULTILINE
)

# Alternative formats that need conversion
ALT_SHOT_PATTERNS = [
    # Markdown: "## Shot 1.1" or "## Shot 1.1a"
    re.compile(r'^##\s*Shot\s+(\d+)\.(\d+[a-z]?)\s*$', re.IGNORECASE | re.MULTILINE),
    # Numbered: "1.1 - Title" or "1.1: Title"
    re.compile(r'^(\d+)\.(\d+[a-z]?)\s*[-:]\s*(.+)$', re.MULTILINE),
    # Bracketed: "[Shot 1.1]" or "[1.1]"
    re.compile(r'^\[(?:Shot\s+)?(\d+)\.(\d+[a-z]?)\]', re.IGNORECASE | re.MULTILINE),
]


@dataclass
class StoryboardValidationResult:
    """Result of storyboard format validation."""
    is_valid: bool = True
    format_detected: str = "standard"  # standard, markdown, numbered, bracketed, unknown
    shot_count: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    can_auto_fix: bool = False
    fix_description: str = ""

    def to_dict(self) -> Dict:
        return {
            "is_valid": self.is_valid,
            "format_detected": self.format_detected,
            "shot_count": self.shot_count,
            "errors": self.errors,
            "warnings": self.warnings,
            "can_auto_fix": self.can_auto_fix,
            "fix_description": self.fix_description
        }


class StoryboardFormatValidator:
    """Validates and auto-fixes storyboard prompt format.

    Expected format:
        SHOT X.Y | Title
        Prompt:
        [prompt text...]
        Aspect Ratio: 16:9

    Can detect and convert from:
        - Markdown format: ## Shot X.Y
        - Numbered format: X.Y - Title
        - Bracketed format: [Shot X.Y]
    """

    HAIKU_MODEL = "claude-haiku-validator"

    def __init__(self, use_llm: bool = True):
        """Initialize the validator.

        Args:
            use_llm: Whether to use Claude Haiku for auto-fix
        """
        self.use_llm = use_llm and generate_text is not None

    def validate(self, content: str) -> StoryboardValidationResult:
        """Validate storyboard prompt format.

        Args:
            content: Content of Storyboard_Prompts.txt

        Returns:
            StoryboardValidationResult with validation outcome
        """
        result = StoryboardValidationResult()

        # Check for standard format
        standard_matches = list(STORYBOARD_SHOT_PATTERN.finditer(content))
        if standard_matches:
            result.format_detected = "standard"
            result.shot_count = len(standard_matches)
            result.is_valid = True
            return result

        # Check for alternative formats
        for idx, pattern in enumerate(ALT_SHOT_PATTERNS):
            alt_matches = list(pattern.finditer(content))
            if alt_matches:
                format_names = ["markdown", "numbered", "bracketed"]
                result.format_detected = format_names[idx] if idx < len(format_names) else "unknown"
                result.shot_count = len(alt_matches)
                result.is_valid = False
                result.can_auto_fix = True
                result.errors.append(
                    f"Non-standard format detected: '{result.format_detected}'. "
                    f"Expected 'SHOT X.Y | Title' format."
                )
                result.fix_description = (
                    f"Convert {result.shot_count} shots from '{result.format_detected}' "
                    f"to standard 'SHOT X.Y | Title' format"
                )
                return result

        # No shots found at all
        result.is_valid = False
        result.format_detected = "unknown"
        result.errors.append("No valid shot headers found in storyboard prompts")
        result.warnings.append("File may be empty or use an unrecognized format")
        return result

    def validate_file(self, file_path: Path) -> StoryboardValidationResult:
        """Validate a storyboard prompts file.

        Args:
            file_path: Path to Storyboard_Prompts.txt

        Returns:
            StoryboardValidationResult
        """
        if not file_path.exists():
            result = StoryboardValidationResult()
            result.is_valid = False
            result.errors.append(f"File not found: {file_path}")
            return result

        content = file_path.read_text(encoding="utf-8")
        return self.validate(content)

    def auto_fix(self, content: str, format_detected: str) -> Optional[str]:
        """Auto-fix non-standard format to standard format.

        Args:
            content: Original content
            format_detected: Detected format type

        Returns:
            Fixed content or None if fix failed
        """
        if format_detected == "standard":
            return content  # Already correct

        if format_detected == "markdown":
            return self._fix_markdown_format(content)
        elif format_detected == "numbered":
            return self._fix_numbered_format(content)
        elif format_detected == "bracketed":
            return self._fix_bracketed_format(content)
        elif self.use_llm:
            return self._fix_with_haiku(content)

        return None

    def _fix_markdown_format(self, content: str) -> str:
        """Convert markdown format to standard format.

        Converts:
            ## Shot 1.1
            Prompt: [content]

        To:
            SHOT 1.1 | Shot 1.1
            Prompt:
            [content]
        """
        lines = content.split('\n')
        fixed_lines = []
        current_shot_id = None

        for line in lines:
            # Check for markdown shot header
            md_match = re.match(r'^##\s*Shot\s+(\d+)\.(\d+[a-z]?)\s*$', line, re.IGNORECASE)
            if md_match:
                shot_id = f"{md_match.group(1)}.{md_match.group(2)}"
                current_shot_id = shot_id
                fixed_lines.append(f"SHOT {shot_id} | Shot {shot_id}")
                continue

            # Handle "Prompt: [content]" on same line
            if current_shot_id and line.strip().startswith("Prompt:"):
                prompt_content = line.strip()[7:].strip()  # Remove "Prompt:" prefix
                fixed_lines.append("Prompt:")
                if prompt_content:
                    fixed_lines.append(prompt_content)
                continue

            # Skip metadata lines that shouldn't be in prompt
            if line.strip().startswith(("Characters:", "Framing:", "Action:")):
                continue

            fixed_lines.append(line)

        return '\n'.join(fixed_lines)

    def _fix_numbered_format(self, content: str) -> str:
        """Convert numbered format (1.1 - Title) to standard format."""
        def replace_numbered(match):
            shot_id = f"{match.group(1)}.{match.group(2)}"
            title = match.group(3).strip() if match.lastindex >= 3 else f"Shot {shot_id}"
            return f"SHOT {shot_id} | {title}"

        pattern = re.compile(r'^(\d+)\.(\d+[a-z]?)\s*[-:]\s*(.+)$', re.MULTILINE)
        return pattern.sub(replace_numbered, content)

    def _fix_bracketed_format(self, content: str) -> str:
        """Convert bracketed format ([Shot 1.1]) to standard format."""
        def replace_bracketed(match):
            shot_id = f"{match.group(1)}.{match.group(2)}"
            return f"SHOT {shot_id} | Shot {shot_id}"

        pattern = re.compile(r'^\[(?:Shot\s+)?(\d+)\.(\d+[a-z]?)\]', re.IGNORECASE | re.MULTILINE)
        return pattern.sub(replace_bracketed, content)

    def _fix_with_haiku(self, content: str) -> Optional[str]:
        """Use Claude Haiku to fix unknown format using validator profile.

        This uses the same strict JSON/validation protocol as other Haiku
        calls, but returns plain text storyboard content rather than JSON.
        """
        if not self.use_llm:
            return None

        system_prompt = (
            "You are a FORMAT NORMALIZER for storyboard prompts. "
            "Return ONLY the converted prompts text, no explanations."
        )

        user_prompt = f"""Convert this storyboard prompts file to the standard format.

REQUIRED OUTPUT FORMAT:
Each shot must follow this exact structure:
SHOT X.Y | Title
Prompt:
[prompt text on one or more lines]
Aspect Ratio: 16:9

[blank line between shots]

INPUT CONTENT (may be messy):
{content[:8000]}

Now output ONLY the converted prompts in the required format, no JSON, no commentary."""

        try:
            config = get_llm_by_id(self.HAIKU_MODEL)
            if config is None or generate_text is None:
                return None

            response_obj = generate_text(
                config,
                prompt=user_prompt,
                system=system_prompt,
                temperature=0.0,
                max_tokens=4000,
            )

            # For validator profile we still get a TextResponse object
            response_text = getattr(response_obj, "text", str(response_obj))
            return response_text.strip() if response_text else None
        except Exception:
            return None

    def validate_and_fix_file(self, file_path: Path, backup: bool = True) -> StoryboardValidationResult:
        """Validate and auto-fix a storyboard prompts file.

        Args:
            file_path: Path to Storyboard_Prompts.txt
            backup: Whether to create backup before fixing

        Returns:
            StoryboardValidationResult (updated after fix attempt)
        """
        result = self.validate_file(file_path)

        if result.is_valid:
            return result

        if not result.can_auto_fix:
            return result

        # Read content and attempt fix
        content = file_path.read_text(encoding="utf-8")
        fixed_content = self.auto_fix(content, result.format_detected)

        if fixed_content is None:
            result.errors.append("Auto-fix failed")
            return result

        # Validate fixed content
        fixed_result = self.validate(fixed_content)

        if not fixed_result.is_valid:
            result.errors.append("Auto-fix produced invalid output")
            return result

        # Create backup if requested
        if backup:
            backup_path = file_path.with_suffix('.txt.bak')
            backup_path.write_text(content, encoding="utf-8")

        # Write fixed content
        file_path.write_text(fixed_content, encoding="utf-8")

        # Update result
        result.is_valid = True
        result.warnings.append(
            f"Format auto-fixed from '{result.format_detected}' to 'standard'. "
            f"Backup saved to {file_path.name}.bak"
        )
        result.format_detected = "standard"
        result.shot_count = fixed_result.shot_count

        return result


def validate_storyboard_prompts(file_path: Path, auto_fix: bool = True) -> StoryboardValidationResult:
    """Convenience function to validate storyboard prompts file.

    Args:
        file_path: Path to Storyboard_Prompts.txt
        auto_fix: Whether to attempt auto-fix if format is wrong

    Returns:
        StoryboardValidationResult
    """
    validator = StoryboardFormatValidator()

    if auto_fix:
        return validator.validate_and_fix_file(file_path)
    else:
        return validator.validate_file(file_path)

