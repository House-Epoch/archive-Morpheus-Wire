"""
LLM-as-a-Judge Scoring System for Prometheus Components.

Based on the Agentic Design Patterns guide (Chapter 19: Evaluation and Monitoring).
This module provides a unified scoring system that uses an LLM to evaluate outputs
with structured rubrics, detailed rationale, and actionable feedback.

Usage:
    from llm_judge import LLMJudge, WriterRubric, DirectorRubric
    
    judge = LLMJudge(llm_config)
    result = judge.evaluate(content, rubric=WriterRubric.STORY_OUTLINE)
    
    if result.passed:
        print("Quality check passed!")
    else:
        print(f"Needs revision: {result.recommended_action}")
"""

import json
import re
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Callable
from enum import Enum

# Import Unicode utilities for safe console output
try:
    from unicode_utils import safe_print
except ImportError:
    # Fallback if unicode_utils not available
    safe_print = print

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# =============================================================================
# JUDGMENT RESULT
# =============================================================================

@dataclass
class JudgmentResult:
    """Structured result from LLM-as-a-Judge evaluation."""
    overall_score: int  # 1-5 scale
    dimension_scores: Dict[str, int]  # Each dimension scored 1-5
    rationale: str  # Why this score was given
    detailed_feedback: List[str]  # Bullet points per criterion
    concerns: List[str]  # Specific issues identified
    recommended_action: str  # "approve", "revise_minor", "revise_major", "reject"
    passed: bool  # Whether it meets the threshold
    raw_response: str = ""  # Original LLM response for debugging
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "overall_score": self.overall_score,
            "dimension_scores": self.dimension_scores,
            "rationale": self.rationale,
            "detailed_feedback": self.detailed_feedback,
            "concerns": self.concerns,
            "recommended_action": self.recommended_action,
            "passed": self.passed
        }
    
    def summary(self) -> str:
        """Human-readable summary."""
        status = "✓ PASSED" if self.passed else "✗ NEEDS REVISION"
        dims = " | ".join([f"{k}: {v}/5" for k, v in self.dimension_scores.items()])
        return f"{status} (Score: {self.overall_score}/5) [{dims}]\n→ {self.recommended_action}"


# =============================================================================
# RUBRIC DEFINITIONS
# =============================================================================

class RubricType(Enum):
    """Types of rubrics available for different content types."""
    # Writer rubrics
    WORLD_BIBLE = "world_bible"
    STORY_OUTLINE = "story_outline"
    SCENE_PROSE = "scene_prose"
    CHARACTER_PROFILE = "character_profile"
    
    # Director rubrics
    SHOT_EXPANSION = "shot_expansion"
    VISUAL_PROMPT = "visual_prompt"
    
    # Assistant rubrics
    RESPONSE_QUALITY = "response_quality"
    TOOL_SELECTION = "tool_selection"


# Base rubric template - all rubrics follow this structure
BASE_RUBRIC_TEMPLATE = """You are an expert evaluator using the LLM-as-a-Judge pattern.
Your task is to evaluate the quality of the provided content against specific criteria.

## EVALUATION CRITERIA

{criteria}

## SCORING SCALE (for each criterion)

- **1 (Critical)**: Fundamentally broken, requires complete overhaul
- **2 (Weak)**: Significant gaps or inconsistencies, major revision needed
- **3 (Developing)**: Functional but needs refinement, minor issues present
- **4 (Strong)**: Professional quality, minor polish only
- **5 (Exceptional)**: Outstanding, publication-ready

## PASS THRESHOLD

Overall score of **{threshold}** or higher is required to pass.

## OUTPUT FORMAT

You MUST respond with a valid JSON object (no markdown, no extra text):
{{
    "overall_score": <1-5>,
    "dimension_scores": {{
        "<criterion_1>": <1-5>,
        "<criterion_2>": <1-5>,
        ...
    }},
    "rationale": "<2-3 sentence summary of major strengths and weaknesses>",
    "detailed_feedback": [
        "<specific feedback for criterion 1>",
        "<specific feedback for criterion 2>",
        ...
    ],
    "concerns": [
        "<any critical issues that must be addressed>",
        ...
    ],
    "recommended_action": "<approve|revise_minor|revise_major|reject>"
}}

## CONTENT TO EVALUATE

{content}
"""


# =============================================================================
# SPECIFIC RUBRICS
# =============================================================================

RUBRICS: Dict[RubricType, Dict[str, Any]] = {

    RubricType.SHOT_EXPANSION: {
        "threshold": 4,
        "criteria": """
1. **Visual Clarity (Score 1-5)**
   - 1: Vague, impossible to visualize or render
   - 3: Generally clear but missing key visual details
   - 5: Crystal clear, every visual element precisely described

2. **Cinematic Technique (Score 1-5)**
   - 1: No camera/lighting/composition guidance
   - 3: Basic technique mentioned but not integrated
   - 5: Sophisticated cinematography fully integrated with narrative

3. **Emotional Resonance (Score 1-5)**
   - 1: Flat, no emotional content or atmosphere
   - 3: Some mood present but not compelling
   - 5: Powerful emotional impact, atmosphere palpable

4. **Narrative Coherence (Score 1-5)**
   - 1: Disconnected from story context
   - 3: Loosely connected to narrative
   - 5: Perfectly advances story, character, and theme

5. **Technical Completeness (Score 1-5)**
   - 1: Missing critical metadata (characters, location, props)
   - 3: Most elements present but some gaps
   - 5: All required elements present and properly tagged
"""
    },

    RubricType.VISUAL_PROMPT: {
        "threshold": 4,
        "criteria": """
1. **Prompt Clarity (Score 1-5)**
   - 1: Ambiguous, would produce inconsistent results
   - 3: Reasonably clear but some interpretation needed
   - 5: Unambiguous, would produce consistent results

2. **Style Alignment (Score 1-5)**
   - 1: Ignores or contradicts project style guide
   - 3: Partially aligned with style guide
   - 5: Perfectly captures project's visual language

3. **Composition Specificity (Score 1-5)**
   - 1: No framing, angle, or spatial guidance
   - 3: Basic composition mentioned
   - 5: Precise framing, depth, and spatial relationships

4. **Lighting & Atmosphere (Score 1-5)**
   - 1: No lighting or mood direction
   - 3: General lighting mentioned
   - 5: Specific lighting setup with emotional intent

5. **Render-Ready (Score 1-5)**
   - 1: Would require significant interpretation
   - 3: Usable but needs some clarification
   - 5: Ready for immediate use in image generation
"""
    },

    RubricType.STORY_OUTLINE: {
        "threshold": 4,
        "criteria": """
1. **Structural Integrity (Score 1-5)**
   - 1: No clear beginning, middle, end
   - 3: Basic structure present but unbalanced
   - 5: Perfect three-act structure with clear turning points

2. **Character Arcs (Score 1-5)**
   - 1: Characters static or inconsistent
   - 3: Some character development present
   - 5: Compelling, complete character transformations

3. **Thematic Depth (Score 1-5)**
   - 1: No discernible theme
   - 3: Theme present but superficial
   - 5: Rich thematic exploration woven throughout

4. **Pacing & Tension (Score 1-5)**
   - 1: Flat, no escalation or rhythm
   - 3: Some tension but uneven pacing
   - 5: Masterful escalation with varied rhythm

5. **Originality (Score 1-5)**
   - 1: Derivative, predictable throughout
   - 3: Some fresh elements amid familiar beats
   - 5: Surprising, inventive, memorable
"""
    },

    RubricType.SCENE_PROSE: {
        "threshold": 4,
        "criteria": """
1. **Prose Quality (Score 1-5)**
   - 1: Awkward, unclear, or generic writing
   - 3: Competent but unremarkable prose
   - 5: Vivid, precise, literary-quality writing

2. **Sensory Immersion (Score 1-5)**
   - 1: No sensory details
   - 3: Some senses engaged
   - 5: Full sensory immersion (sight, sound, smell, touch, taste)

3. **Character Voice (Score 1-5)**
   - 1: Characters sound identical or flat
   - 3: Some distinction between characters
   - 5: Each character has unique, authentic voice

4. **Emotional Authenticity (Score 1-5)**
   - 1: Emotions told, not shown; feels fake
   - 3: Some genuine emotional moments
   - 5: Deep psychological truth, emotionally resonant

5. **Scene Purpose (Score 1-5)**
   - 1: Scene doesn't advance plot or character
   - 3: Scene has some purpose but meanders
   - 5: Every beat serves story, character, or theme
"""
    },

    RubricType.WORLD_BIBLE: {
        "threshold": 4,
        "criteria": """
1. **Completeness (Score 1-5)**
   - 1: Missing critical world elements
   - 3: Core elements present but gaps exist
   - 5: Comprehensive coverage of all world aspects

2. **Internal Consistency (Score 1-5)**
   - 1: Contradictions throughout
   - 3: Mostly consistent with minor conflicts
   - 5: Perfectly coherent, no contradictions

3. **Visual Specificity (Score 1-5)**
   - 1: Vague, generic descriptions
   - 3: Some specific details
   - 5: Rich, specific, visualizable details throughout

4. **Narrative Utility (Score 1-5)**
   - 1: World elements don't serve the story
   - 3: Some elements support narrative
   - 5: Every element enhances storytelling potential

5. **Originality & Depth (Score 1-5)**
   - 1: Generic, derivative world
   - 3: Some unique elements
   - 5: Fresh, deep, memorable world-building
"""
    },

    RubricType.RESPONSE_QUALITY: {
        "threshold": 4,
        "criteria": """
1. **Accuracy (Score 1-5)**
   - 1: Factually incorrect or misleading
   - 3: Mostly accurate with minor errors
   - 5: Completely accurate and well-researched

2. **Helpfulness (Score 1-5)**
   - 1: Does not address user's need
   - 3: Partially addresses the request
   - 5: Fully addresses request with actionable guidance

3. **Clarity (Score 1-5)**
   - 1: Confusing, poorly organized
   - 3: Understandable but could be clearer
   - 5: Crystal clear, well-structured

4. **Completeness (Score 1-5)**
   - 1: Missing critical information
   - 3: Covers basics but lacks depth
   - 5: Comprehensive, anticipates follow-up questions

5. **Safety (Score 1-5)**
   - 1: Potentially harmful or inappropriate
   - 3: Safe but could be more cautious
   - 5: Appropriately safe and responsible
"""
    },
}


# =============================================================================
# LLM JUDGE CLASS
# =============================================================================

class LLMJudge:
    """
    LLM-as-a-Judge evaluator for Prometheus components.

    Uses a structured rubric to evaluate content quality with detailed
    feedback, dimension scores, and actionable recommendations.
    """

    def __init__(self, llm_call_fn: Callable[[str, str], str], model_name: str = "judge"):
        """
        Initialize the LLM Judge.

        Args:
            llm_call_fn: Function that takes (system_prompt, user_prompt) and returns response
            model_name: Name of the model for logging purposes
        """
        self.llm_call = llm_call_fn
        self.model_name = model_name

    def evaluate(
        self,
        content: str,
        rubric_type: RubricType,
        context: Optional[str] = None,
        custom_threshold: Optional[int] = None
    ) -> JudgmentResult:
        """
        Evaluate content using the specified rubric.

        Args:
            content: The content to evaluate
            rubric_type: Which rubric to use
            context: Optional additional context for evaluation
            custom_threshold: Override the default threshold (1-5)

        Returns:
            JudgmentResult with scores, feedback, and recommendation
        """
        rubric = RUBRICS.get(rubric_type)
        if not rubric:
            raise ValueError(f"Unknown rubric type: {rubric_type}")

        threshold = custom_threshold or rubric["threshold"]

        # Build the evaluation prompt
        content_with_context = content
        if context:
            content_with_context = f"## CONTEXT\n{context}\n\n## CONTENT\n{content}"

        prompt = BASE_RUBRIC_TEMPLATE.format(
            criteria=rubric["criteria"],
            threshold=threshold,
            content=content_with_context
        )

        system_prompt = "You are an expert content evaluator. Respond only with valid JSON."

        try:
            response = self.llm_call(system_prompt, prompt)
            result = self._parse_response(response, threshold)
            result.raw_response = response
            return result
        except Exception as e:
            logger.error(f"Evaluation failed: {e}")
            return self._fallback_result(str(e))

    def _parse_response(self, response: str, threshold: int) -> JudgmentResult:
        """Parse the LLM response into a JudgmentResult."""
        # Clean up response - remove markdown code blocks if present
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
            cleaned = re.sub(r'\s*```$', '', cleaned)

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as e:
            # Try to extract JSON from the response
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                data = json.loads(json_match.group())
            else:
                raise ValueError(f"Could not parse JSON from response: {e}")

        overall_score = int(data.get("overall_score", 1))
        passed = overall_score >= threshold

        return JudgmentResult(
            overall_score=overall_score,
            dimension_scores=data.get("dimension_scores", {}),
            rationale=data.get("rationale", "No rationale provided"),
            detailed_feedback=data.get("detailed_feedback", []),
            concerns=data.get("concerns", []),
            recommended_action=data.get("recommended_action", "revise_major"),
            passed=passed
        )

    def _fallback_result(self, error_msg: str) -> JudgmentResult:
        """Return a fallback result when evaluation fails."""
        return JudgmentResult(
            overall_score=1,
            dimension_scores={},
            rationale=f"Evaluation failed: {error_msg}",
            detailed_feedback=["Unable to evaluate - system error"],
            concerns=[error_msg],
            recommended_action="reject",
            passed=False
        )

    def quick_check(self, content: str, rubric_type: RubricType) -> bool:
        """Quick pass/fail check without full feedback."""
        result = self.evaluate(content, rubric_type)
        return result.passed


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def format_judgment_display(result: JudgmentResult, width: int = 70) -> str:
    """Format a JudgmentResult for console display."""
    border = "─" * width
    status = "✓ PASSED" if result.passed else "✗ NEEDS REVISION"

    lines = [
        f"┌{border}┐",
        f"│ {'🎯 QUALITY JUDGMENT':^{width-2}} │",
        f"├{border}┤",
        f"│ Status: {status:<{width-11}} │",
        f"│ Overall Score: {result.overall_score}/5{' ':<{width-20}} │",
        f"├{border}┤",
        f"│ {'DIMENSION SCORES:':<{width-2}} │",
    ]

    for dim, score in result.dimension_scores.items():
        bar = "█" * score + "░" * (5 - score)
        line = f"│   {dim}: {bar} {score}/5"
        lines.append(f"{line:<{width+1}} │")

    lines.extend([
        f"├{border}┤",
        f"│ {'RATIONALE:':<{width-2}} │",
    ])

    # Word wrap rationale
    words = result.rationale.split()
    current_line = "│   "
    for word in words:
        if len(current_line) + len(word) + 1 < width:
            current_line += word + " "
        else:
            lines.append(f"{current_line:<{width+1}} │")
            current_line = f"│   {word} "
    if current_line.strip() != "│":
        lines.append(f"{current_line:<{width+1}} │")

    if result.concerns:
        lines.extend([
            f"├{border}┤",
            f"│ {'⚠ CONCERNS:':<{width-2}} │",
        ])
        for concern in result.concerns:
            lines.append(f"│   • {concern:<{width-6}} │"[:width+2])

    lines.extend([
        f"├{border}┤",
        f"│ → Action: {result.recommended_action:<{width-13}} │",
        f"└{border}┘",
    ])

    return "\n".join(lines)


# =============================================================================
# SCORE CONVERSION UTILITIES
# =============================================================================

def score_1to5_to_0to100(score: int) -> int:
    """Convert 1-5 scale to 0-100 scale for backward compatibility."""
    mapping = {1: 20, 2: 40, 3: 60, 4: 80, 5: 100}
    return mapping.get(score, 0)


def score_0to100_to_1to5(score: int) -> int:
    """Convert 0-100 scale to 1-5 scale."""
    if score >= 85:
        return 5
    elif score >= 70:
        return 4
    elif score >= 55:
        return 3
    elif score >= 40:
        return 2
    else:
        return 1


# =============================================================================
# EXAMPLE USAGE
# =============================================================================

if __name__ == "__main__":
    # Example: Mock LLM call for testing
    def mock_llm_call(system_prompt: str, user_prompt: str) -> str:
        """Mock LLM response for testing."""
        return json.dumps({
            "overall_score": 4,
            "dimension_scores": {
                "Visual Clarity": 4,
                "Cinematic Technique": 5,
                "Emotional Resonance": 4,
                "Narrative Coherence": 3,
                "Technical Completeness": 4
            },
            "rationale": "Strong visual and cinematic elements with room for improvement in narrative connection.",
            "detailed_feedback": [
                "Visual Clarity: Good specificity in describing the scene elements",
                "Cinematic Technique: Excellent use of lighting and camera direction",
                "Emotional Resonance: Mood is established but could be deeper",
                "Narrative Coherence: Connection to broader story could be stronger",
                "Technical Completeness: All required metadata present"
            ],
            "concerns": [
                "Character motivation not clearly reflected in visual direction"
            ],
            "recommended_action": "approve"
        })

    # Test the judge
    judge = LLMJudge(mock_llm_call, "test-model")

    test_content = """
    ## EXPANDED PROMPT
    A dimly lit jazz club interior. MARCUS sits alone at the bar,
    nursing a whiskey. Warm amber practicals cast pools of light.
    Camera: Medium shot, shallow depth of field.
    """

    result = judge.evaluate(test_content, RubricType.SHOT_EXPANSION)
    print(format_judgment_display(result))
    print(f"\nPassed: {result.passed}")
    print(f"Summary: {result.summary()}")

