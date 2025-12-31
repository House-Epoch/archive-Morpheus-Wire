"""
CineProAgent - Output Evaluation Module
Evaluates LLM responses for quality, compliance, and correctness.
"""

import json
import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


def extract_json_from_response(content: str) -> Optional[dict]:
    """Extract JSON from LLM response, handling markdown code blocks."""
    if not content:
        return None

    # Try to find JSON in markdown code block
    json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', content)
    if json_match:
        content = json_match.group(1)

    # Clean up content
    content = content.strip()

    # Try to parse as JSON
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Try to find JSON object in the content
        brace_start = content.find('{')
        brace_end = content.rfind('}')
        if brace_start != -1 and brace_end != -1:
            try:
                return json.loads(content[brace_start:brace_end + 1])
            except json.JSONDecodeError:
                pass
        return None


@dataclass
class PromptEvaluation:
    """Evaluation results for a single prompt."""
    frame_id: str
    has_prompt: bool = False
    has_tagged_prompt: bool = False
    char_count: int = 0
    char_limit_ok: bool = True
    has_style_tag: bool = False
    characters_named: List[str] = field(default_factory=list)
    characters_expected: List[str] = field(default_factory=list)
    characters_missing: List[str] = field(default_factory=list)
    shot_type_correct: bool = False
    quality_score: int = 0  # 0-100

    def calculate_quality(self) -> int:
        """Calculate quality score based on evaluation criteria."""
        score = 0

        # Basic structure (30 points)
        if self.has_prompt:
            score += 15
        if self.has_tagged_prompt:
            score += 15

        # Character naming (25 points)
        if self.characters_expected:
            named_ratio = len([c for c in self.characters_expected if c in self.characters_named]) / len(self.characters_expected)
            score += int(25 * named_ratio)
        else:
            score += 25  # No characters expected

        # Style tag (15 points)
        if self.has_style_tag:
            score += 15

        # Character limits (15 points)
        if self.char_limit_ok:
            score += 15

        # Shot type compliance (15 points)
        if self.shot_type_correct:
            score += 15

        self.quality_score = score
        return score


@dataclass
class ModelEvaluation:
    """Complete evaluation results for a model's output."""
    model_name: str
    parse_success: bool = False
    prompt_count: int = 0
    prompt_evaluations: List[PromptEvaluation] = field(default_factory=list)
    latency_ms: float = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    estimated_cost: float = 0
    errors: List[str] = field(default_factory=list)

    def to_summary(self) -> Dict[str, Any]:
        """Generate summary dict for reporting."""
        avg_quality = 0
        if self.prompt_evaluations:
            avg_quality = sum(p.quality_score for p in self.prompt_evaluations) / len(self.prompt_evaluations)

        return {
            "model_name": self.model_name,
            "parse_success": self.parse_success,
            "prompt_count": self.prompt_count,
            "avg_quality_score": round(avg_quality, 1),
            "latency_ms": round(self.latency_ms, 0),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "thinking_tokens": self.thinking_tokens,
            "estimated_cost": round(self.estimated_cost, 4),
            "errors": self.errors
        }


def evaluate_prompt(
    prompt_data: dict,
    expected_characters: List[str],
    style_tag: str = "cinematic still, feudal China, golden hour lighting, 35mm film grain"
) -> PromptEvaluation:
    """Evaluate a single prompt from the output."""

    frame_id = prompt_data.get("frame_id", "UNKNOWN")
    prompt = prompt_data.get("prompt", "")
    tagged_prompt = prompt_data.get("prompt_with_tags", "")
    char_count = prompt_data.get("char_count", len(prompt))

    # Determine character limit based on frame type
    is_lead_frame = ".LF." in frame_id
    char_limit = 2000 if is_lead_frame else 1200

    eval_result = PromptEvaluation(
        frame_id=frame_id,
        has_prompt=bool(prompt),
        has_tagged_prompt=bool(tagged_prompt),
        char_count=char_count,
        char_limit_ok=char_count <= char_limit,
        characters_expected=expected_characters
    )

    # Check for style tag
    eval_result.has_style_tag = style_tag.lower() in prompt.lower() or "35mm film grain" in prompt.lower()

    # Check for character names
    combined_text = prompt + " " + tagged_prompt
    for char_name in expected_characters:
        if char_name.lower() in combined_text.lower():
            eval_result.characters_named.append(char_name)
        else:
            eval_result.characters_missing.append(char_name)

    # Check shot type
    shot_type = prompt_data.get("composition", {}).get("shot_type", "")
    if shot_type:
        eval_result.shot_type_correct = True

    # Calculate quality score
    eval_result.calculate_quality()

    return eval_result


def evaluate_model_output(
    model_name: str,
    response_content: str,
    expected_characters: List[str],
    latency_ms: float = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    thinking_tokens: int = 0,
    estimated_cost: float = 0
) -> ModelEvaluation:
    """Evaluate the complete model output."""

    evaluation = ModelEvaluation(
        model_name=model_name,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thinking_tokens=thinking_tokens,
        estimated_cost=estimated_cost
    )

    # Try to parse JSON
    parsed = extract_json_from_response(response_content)

    if parsed is None:
        evaluation.parse_success = False
        evaluation.errors.append("Failed to parse JSON from response")
        return evaluation

    evaluation.parse_success = True

    # Get prompts
    prompts = parsed.get("image_prompts", [])
    evaluation.prompt_count = len(prompts)

    if not prompts:
        evaluation.errors.append("No image_prompts found in response")
        return evaluation

    # Get style tag
    style_tag = parsed.get("style_tag", "cinematic still, feudal China, golden hour lighting, 35mm film grain")

    # Evaluate each prompt
    for prompt_data in prompts:
        # Determine which characters are expected in this frame
        subjects = prompt_data.get("subjects", [])
        frame_characters = []
        for char in expected_characters:
            # Check if character handle or name is in subjects
            if any(char.lower() in s.lower() for s in subjects):
                frame_characters.append(char)

        # If no subjects specified, assume all characters could be present
        if not frame_characters:
            frame_characters = expected_characters

        prompt_eval = evaluate_prompt(prompt_data, frame_characters, style_tag)
        evaluation.prompt_evaluations.append(prompt_eval)

    return evaluation


def generate_comparison_report(evaluations: List[ModelEvaluation]) -> str:
    """Generate a markdown comparison report from multiple evaluations."""

    report = ["# CineProAgent Image Prompter - Model Comparison Report\n"]
    report.append(f"Models tested: {len(evaluations)}\n\n")

    # Summary table
    report.append("## Summary\n\n")
    report.append("| Model | Parse OK | Prompts | Avg Quality | Latency | Cost |\n")
    report.append("|-------|----------|---------|-------------|---------|------|\n")

    for eval in evaluations:
        summary = eval.to_summary()
        report.append(
            f"| {summary['model_name']} | "
            f"{'✅' if summary['parse_success'] else '❌'} | "
            f"{summary['prompt_count']} | "
            f"{summary['avg_quality_score']}/100 | "
            f"{summary['latency_ms']/1000:.1f}s | "
            f"${summary['estimated_cost']:.4f} |\n"
        )

    report.append("\n")

    # Detailed breakdown
    report.append("## Detailed Results\n\n")

    for eval in evaluations:
        report.append(f"### {eval.model_name}\n\n")
        summary = eval.to_summary()

        report.append(f"- **Parse Success:** {'Yes' if summary['parse_success'] else 'No'}\n")
        report.append(f"- **Prompts Generated:** {summary['prompt_count']}\n")
        report.append(f"- **Average Quality Score:** {summary['avg_quality_score']}/100\n")
        report.append(f"- **Latency:** {summary['latency_ms']/1000:.2f}s\n")
        report.append(f"- **Tokens:** {summary['input_tokens']} in / {summary['output_tokens']} out")
        if summary['thinking_tokens']:
            report.append(f" / {summary['thinking_tokens']} thinking")
        report.append("\n")
        report.append(f"- **Estimated Cost:** ${summary['estimated_cost']:.4f}\n")

        if summary['errors']:
            report.append(f"- **Errors:** {', '.join(summary['errors'])}\n")

        report.append("\n")

    return "".join(report)
