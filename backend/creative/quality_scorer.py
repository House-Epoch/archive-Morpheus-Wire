"""
Quality Scorer - Measures creative quality of generated content.

Dimensions:
- Voice variance (15%)
- Sensory density (15%)
- Verb strength (15%)
- Rhythm variance (15%)
- Subtext presence (20%)
- Specificity (20%)

If score < 0.6 → Auto-regenerate with recovery prompt
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class QualityDimension:
    """A single quality dimension."""

    name: str
    weight: float
    score: float = 0.0
    details: str = ""


@dataclass
class QualityReport:
    """Complete quality assessment report."""

    overall_score: float
    dimensions: Dict[str, QualityDimension]
    word_count: int
    passed: bool
    suggestions: List[str] = field(default_factory=list)

    @property
    def needs_regeneration(self) -> bool:
        return self.overall_score < 0.6

    def get_weakest_dimension(self) -> Optional[QualityDimension]:
        """Get the dimension with lowest score."""
        if not self.dimensions:
            return None
        return min(self.dimensions.values(), key=lambda d: d.score)

    def to_dict(self) -> Dict:
        return {
            "overall_score": round(self.overall_score, 3),
            "passed": self.passed,
            "needs_regeneration": self.needs_regeneration,
            "word_count": self.word_count,
            "dimensions": {
                name: {
                    "score": round(dim.score, 3),
                    "weight": dim.weight,
                    "details": dim.details,
                }
                for name, dim in self.dimensions.items()
            },
            "suggestions": self.suggestions,
        }


class QualityScorer:
    """
    Measures generation quality across creative dimensions.

    Scoring Philosophy:
    - We measure craft elements that indicate engaging prose
    - High scores suggest immersive, well-crafted writing
    - Low scores suggest flat, generic, or rushed output
    """

    # Dimension weights (total = 1.0)
    DIMENSION_WEIGHTS = {
        "voice_variance": 0.15,
        "sensory_density": 0.15,
        "verb_strength": 0.15,
        "rhythm_variance": 0.15,
        "subtext_presence": 0.20,
        "specificity": 0.20,
    }

    # Passing threshold
    PASS_THRESHOLD = 0.6

    # Sensory words for detection
    SENSORY_WORDS = {
        "visual": ["saw", "see", "seeing", "watched", "looked", "gazed", "glimpsed",
                   "bright", "dark", "shadow", "light", "color", "gleaming"],
        "auditory": ["heard", "hear", "listening", "sound", "voice", "whisper",
                     "roar", "silence", "echo", "loud", "quiet", "creak"],
        "tactile": ["felt", "feel", "touched", "warm", "cold", "rough", "smooth",
                    "soft", "hard", "wet", "dry", "sharp", "pressure"],
        "olfactory": ["smelled", "smell", "scent", "odor", "fragrance", "stench",
                      "aroma", "pungent", "fresh", "musty"],
        "gustatory": ["tasted", "taste", "sweet", "bitter", "sour", "salty",
                      "savory", "spicy", "bland"],
    }

    # Weak verbs/constructions to penalize
    WEAK_PATTERNS = [
        r"\bwas\b", r"\bwere\b", r"\bis\b", r"\bare\b", r"\bbeen\b",
        r"\bvery\b", r"\breally\b", r"\bquite\b", r"\bsomewhat\b",
        r"\bstarted to\b", r"\bbegan to\b", r"\bseemed to\b",
    ]

    def score(self, text: str) -> QualityReport:
        """
        Score text across all quality dimensions.

        Returns QualityReport with detailed breakdown.
        """
        if not text or len(text.strip()) < 50:
            return QualityReport(
                overall_score=0.0,
                dimensions={},
                word_count=0,
                passed=False,
                suggestions=["Text too short to evaluate"],
            )

        dimensions = {}
        suggestions = []
        word_count = len(text.split())

        # Score each dimension
        dimensions["sensory_density"] = self._score_sensory_density(text, word_count)
        dimensions["rhythm_variance"] = self._score_rhythm_variance(text)
        dimensions["verb_strength"] = self._score_verb_strength(text, word_count)
        dimensions["specificity"] = self._score_specificity(text, word_count)
        dimensions["subtext_presence"] = self._score_subtext(text)
        dimensions["voice_variance"] = self._score_voice_variance(text)

        # Calculate overall score
        overall = sum(
            dim.score * dim.weight
            for dim in dimensions.values()
        )

        # Generate suggestions for weak dimensions
        for dim in dimensions.values():
            if dim.score < 0.5:
                suggestions.append(f"Improve {dim.name}: {dim.details}")

        return QualityReport(
            overall_score=overall,
            dimensions=dimensions,
            word_count=word_count,
            passed=overall >= self.PASS_THRESHOLD,
            suggestions=suggestions[:3],  # Top 3 suggestions
        )

    def _score_sensory_density(self, text: str, word_count: int) -> QualityDimension:
        """
        Score sensory detail density.

        Optimal: 2-5% of words are sensory
        """
        text_lower = text.lower()
        sensory_count = 0

        for category_words in self.SENSORY_WORDS.values():
            for word in category_words:
                sensory_count += len(re.findall(rf'\b{word}\b', text_lower))

        ratio = sensory_count / max(1, word_count)

        # Optimal range is 0.02-0.05 (2-5%)
        if 0.02 <= ratio <= 0.05:
            score = 1.0
        elif ratio < 0.02:
            score = ratio / 0.02
        else:
            score = max(0.5, 1.0 - (ratio - 0.05) / 0.05)

        return QualityDimension(
            name="sensory_density",
            weight=self.DIMENSION_WEIGHTS["sensory_density"],
            score=score,
            details=f"{ratio:.1%} sensory words (optimal: 2-5%)",
        )

    def _score_rhythm_variance(self, text: str) -> QualityDimension:
        """
        Score sentence length variation.

        Good prose has varied sentence rhythm.
        """
        # Split into sentences
        sentences = re.split(r'[.!?]+', text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 5]

        if len(sentences) < 3:
            return QualityDimension(
                name="rhythm_variance",
                weight=self.DIMENSION_WEIGHTS["rhythm_variance"],
                score=0.5,
                details="Not enough sentences to evaluate",
            )

        # Calculate length variance
        lengths = [len(s.split()) for s in sentences]
        avg_len = sum(lengths) / len(lengths)
        variance = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)
        std_dev = variance ** 0.5

        # Good variance is 5-15 word std dev
        if 5 <= std_dev <= 15:
            score = 1.0
        elif std_dev < 5:
            score = std_dev / 5
        else:
            score = max(0.5, 1.0 - (std_dev - 15) / 15)

        return QualityDimension(
            name="rhythm_variance",
            weight=self.DIMENSION_WEIGHTS["rhythm_variance"],
            score=score,
            details=f"Std dev: {std_dev:.1f} words (optimal: 5-15)",
        )

    def _score_verb_strength(self, text: str, word_count: int) -> QualityDimension:
        """
        Score verb strength (penalize weak verbs + adverbs).
        """
        text_lower = text.lower()
        weak_count = 0

        for pattern in self.WEAK_PATTERNS:
            weak_count += len(re.findall(pattern, text_lower))

        weak_ratio = weak_count / max(1, word_count)

        # Less than 5% weak patterns is good
        if weak_ratio < 0.05:
            score = 1.0
        else:
            score = max(0, 1 - (weak_ratio - 0.05) / 0.10)

        return QualityDimension(
            name="verb_strength",
            weight=self.DIMENSION_WEIGHTS["verb_strength"],
            score=score,
            details=f"{weak_ratio:.1%} weak constructions (target: <5%)",
        )

    def _score_specificity(self, text: str, word_count: int) -> QualityDimension:
        """
        Score specificity (concrete nouns, proper nouns, numbers).
        """
        # Count proper nouns (capitalized words not at sentence start)
        proper_nouns = re.findall(r'(?<=[.!?]\s)[a-z].*?\b([A-Z][a-z]+)\b', text)
        proper_count = len(proper_nouns)

        # Count numbers and specific quantities
        numbers = re.findall(r'\b\d+\b', text)
        number_count = len(numbers)

        # Count specific objects (the + adjective + noun patterns)
        specific_patterns = re.findall(r'\bthe\s+\w+\s+\w+\b', text.lower())
        specific_count = len(specific_patterns)

        total_specific = proper_count + number_count + specific_count * 0.5
        ratio = total_specific / max(1, word_count)

        # Target: 3-8% specific elements
        if 0.03 <= ratio <= 0.08:
            score = 1.0
        elif ratio < 0.03:
            score = ratio / 0.03
        else:
            score = 0.9  # High specificity is still good

        return QualityDimension(
            name="specificity",
            weight=self.DIMENSION_WEIGHTS["specificity"],
            score=score,
            details=f"{ratio:.1%} specific elements (target: 3-8%)",
        )

    def _score_subtext(self, text: str) -> QualityDimension:
        """
        Score subtext presence (dialogue with action beats).
        """
        # Count dialogue segments
        dialogue_segments = re.findall(r'"[^"]+"', text)
        dialogue_count = len(dialogue_segments)

        if dialogue_count == 0:
            # No dialogue - check for internal subtext indicators
            internal_words = ["wondered", "thought", "knew", "realized", "sensed"]
            internal_count = sum(1 for w in internal_words if w in text.lower())

            return QualityDimension(
                name="subtext_presence",
                weight=self.DIMENSION_WEIGHTS["subtext_presence"],
                score=min(0.8, internal_count * 0.2),
                details="No dialogue; limited internal subtext",
            )

        # Count action beats (sentences with dialogue that also have action)
        action_beats = 0
        for match in re.finditer(r'"[^"]+"[^.!?]*[.!?]', text):
            segment = match.group()
            # Check for verbs outside the quotes
            non_dialogue = re.sub(r'"[^"]+"', '', segment)
            if re.search(r'\b(walked|turned|looked|said|asked|replied|nodded|shook|leaned)\b',
                        non_dialogue.lower()):
                action_beats += 1

        ratio = action_beats / max(1, dialogue_count)

        # Target: 50-80% of dialogue has action beats
        if 0.5 <= ratio <= 0.8:
            score = 1.0
        elif ratio < 0.5:
            score = ratio / 0.5
        else:
            score = 0.9

        return QualityDimension(
            name="subtext_presence",
            weight=self.DIMENSION_WEIGHTS["subtext_presence"],
            score=score,
            details=f"{ratio:.0%} dialogue with action beats (target: 50-80%)",
        )

    def _score_voice_variance(self, text: str) -> QualityDimension:
        """
        Score voice differentiation in dialogue.

        This is complex - simplified implementation.
        """
        # Extract dialogue segments with attributions
        pattern = r'"([^"]+)"\s*(\w+)\s+(?:said|asked|replied|whispered)'
        matches = re.findall(pattern, text)

        if len(matches) < 2:
            return QualityDimension(
                name="voice_variance",
                weight=self.DIMENSION_WEIGHTS["voice_variance"],
                score=0.6,  # Default middle score
                details="Not enough dialogue to evaluate voice variance",
            )

        # Group by speaker
        speaker_lines = {}
        for dialogue, speaker in matches:
            if speaker not in speaker_lines:
                speaker_lines[speaker] = []
            speaker_lines[speaker].append(dialogue)

        if len(speaker_lines) < 2:
            return QualityDimension(
                name="voice_variance",
                weight=self.DIMENSION_WEIGHTS["voice_variance"],
                score=0.5,
                details="Only one speaker identified",
            )

        # Compare average sentence length between speakers
        avg_lengths = {}
        for speaker, lines in speaker_lines.items():
            total_words = sum(len(l.split()) for l in lines)
            avg_lengths[speaker] = total_words / len(lines)

        lengths = list(avg_lengths.values())
        length_variance = max(lengths) - min(lengths) if lengths else 0

        # Good variance is 3-10 word difference in avg length
        if 3 <= length_variance <= 10:
            score = 0.9
        elif length_variance > 10:
            score = 1.0
        else:
            score = 0.5 + length_variance / 6

        return QualityDimension(
            name="voice_variance",
            weight=self.DIMENSION_WEIGHTS["voice_variance"],
            score=score,
            details=f"Avg length diff: {length_variance:.1f} words",
        )
