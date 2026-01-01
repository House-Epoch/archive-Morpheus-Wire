"""
Output Sanitizer - Strips internal notation from user-facing output.

Removes:
- Glyph notation (◉○◇□△▽●⇒→⇄ etc.)
- Canonical tags ([CHAR_MEI], [LOC_JADE_PAVILION])
- Weight annotations ((0.85))
- CVA markers

Converts tags to human-readable names.
"""

import re
import logging
from typing import Dict, Optional

logger = logging.getLogger("morpheus.agents.sanitizer")


class OutputSanitizer:
    """
    Sanitizes LLM output for user presentation.

    Transforms internal notation to clean prose:

    Input:  "[CHAR_MEI] walked to [LOC_JADE_PAVILION], her ◉core_tension visible..."
    Output: "Mei walked to the Jade Pavilion, her inner conflict visible..."
    """

    # Glyph patterns (all glyphs used in the system)
    GLYPH_PATTERN = re.compile(
        r'[◉○◇□△▽●⇒→⇄⬡◈⚑①②③④⑤⑥✓✗◐◑◆◇■□▲△▼▽●○★☆✦✧⊳⊲⟷⟺⇆⇋⇌↔↭]'
    )

    # Canonical tag pattern [PREFIX_NAME]
    TAG_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')

    # Weight annotations like (0.85)
    WEIGHT_PATTERN = re.compile(r'\(\d+\.\d+\)')

    # CVA notation
    CVA_PATTERN = re.compile(r'CVA\{[^}]+\}')

    # Field type markers
    FIELD_MARKER_PATTERN = re.compile(r'[◉○◇□△▽][a-z_]+:?\s*')

    # Internal directive markers
    DIRECTIVE_PATTERN = re.compile(r'\[(?:INTERNAL|SYSTEM|DEBUG):[^\]]+\]')

    # Tab markers with content
    TAB_MARKER_PATTERN = re.compile(r'[①②③④⑤⑥]\([^)]+\)')

    def sanitize(
        self,
        text: str,
        entity_names: Optional[Dict[str, str]] = None,
        preserve_quotes: bool = True,
    ) -> str:
        """
        Sanitize text for user presentation.

        Args:
            text: Raw text with internal notation
            entity_names: Mapping of tags to display names
            preserve_quotes: Keep quoted dialogue intact

        Returns:
            Clean prose suitable for user display
        """
        if not text:
            return text

        result = text

        # Step 1: Replace tags with names
        if entity_names:
            result = self._replace_tags_with_names(result, entity_names)
        else:
            result = self._convert_tags_to_names(result)

        # Step 2: Remove glyphs
        result = self.GLYPH_PATTERN.sub('', result)

        # Step 3: Remove weight annotations
        result = self.WEIGHT_PATTERN.sub('', result)

        # Step 4: Remove CVA markers
        result = self.CVA_PATTERN.sub('', result)

        # Step 5: Remove field markers
        result = self.FIELD_MARKER_PATTERN.sub('', result)

        # Step 6: Remove directives
        result = self.DIRECTIVE_PATTERN.sub('', result)

        # Step 7: Remove tab markers
        result = self.TAB_MARKER_PATTERN.sub('', result)

        # Step 8: Clean up whitespace
        result = self._clean_whitespace(result)

        # Step 9: Fix punctuation issues
        result = self._fix_punctuation(result)

        return result

    def _replace_tags_with_names(
        self,
        text: str,
        entity_names: Dict[str, str]
    ) -> str:
        """Replace tags with provided display names."""
        result = text

        for tag, name in entity_names.items():
            # Handle both [TAG] and TAG formats
            result = result.replace(f"[{tag}]", name)
            result = result.replace(tag, name)

        # Handle any remaining tags
        return self._convert_tags_to_names(result)

    def _convert_tags_to_names(self, text: str) -> str:
        """Convert remaining tags to readable names."""

        def tag_to_name(match):
            inner = match.group(1)
            parts = inner.split('_', 1)
            if len(parts) > 1:
                name = parts[1].replace('_', ' ').title()
                # Add article for locations
                if parts[0] == 'LOC':
                    return f"the {name}"
                return name
            return inner

        return self.TAG_PATTERN.sub(tag_to_name, text)

    def _clean_whitespace(self, text: str) -> str:
        """Clean up whitespace issues."""
        # Multiple spaces to single
        result = re.sub(r'[ \t]+', ' ', text)

        # Multiple newlines to double (paragraph break)
        result = re.sub(r'\n{3,}', '\n\n', result)

        # Space before punctuation
        result = re.sub(r'\s+([.,;:!?])', r'\1', result)

        # No space after opening quotes
        result = re.sub(r'"\s+', '"', result)

        # Strip lines
        lines = [line.strip() for line in result.split('\n')]
        result = '\n'.join(lines)

        return result.strip()

    def _fix_punctuation(self, text: str) -> str:
        """Fix common punctuation issues from sanitization."""
        result = text

        # Double punctuation
        result = re.sub(r'([.,;:!?])\1+', r'\1', result)

        # Space after punctuation if followed by letter
        result = re.sub(r'([.,;:!?])([A-Za-z])', r'\1 \2', result)

        # Fix orphaned quotes
        result = re.sub(r'"\s*"', '', result)

        return result

    def extract_clean_dialogue(self, text: str) -> str:
        """Extract and clean just the dialogue from text."""
        # Find all quoted strings
        dialogue_pattern = re.compile(r'"([^"]+)"')
        matches = dialogue_pattern.findall(text)

        cleaned = []
        for match in matches:
            clean = self.sanitize(match)
            if clean and len(clean) > 1:
                cleaned.append(clean)

        return cleaned

    def validate_clean(self, text: str) -> tuple[bool, list]:
        """
        Validate that text is fully sanitized.

        Returns:
            (is_clean, list of remaining notation found)
        """
        issues = []

        if self.GLYPH_PATTERN.search(text):
            issues.append("Contains glyphs")

        if self.TAG_PATTERN.search(text):
            issues.append("Contains canonical tags")

        if self.WEIGHT_PATTERN.search(text):
            issues.append("Contains weight annotations")

        if self.CVA_PATTERN.search(text):
            issues.append("Contains CVA markers")

        return len(issues) == 0, issues


# Singleton instance for convenience
_sanitizer = OutputSanitizer()


def sanitize(
    text: str,
    entity_names: Optional[Dict[str, str]] = None
) -> str:
    """Convenience function for sanitization."""
    return _sanitizer.sanitize(text, entity_names)


def validate_clean(text: str) -> tuple[bool, list]:
    """Convenience function for validation."""
    return _sanitizer.validate_clean(text)
