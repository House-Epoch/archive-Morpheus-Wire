# PROMETHEUS REFERENCE: Tags, Schemas, Scoring, and Agentic Patterns

---

## 1. PURPOSE

This document is the **single source of truth** for:
- Tagging and metadata conventions across all Prometheus systems
- Shared output schemas (beats, shots, prompts, registries)
- Scoring rubrics and self-evaluation loops
- Agentic patterns (multi-model verification, revision logic)

All other specs (PROMETHEUS_WRITER_MASTER, BEAT_WRITER, PROMETHEUS_DIRECTOR, PROMETHEUS_DIRECTOR_AGENT, PROJECT_SCAFFOLDING, etc.) must **reference this file** instead of redefining these elements.

---

## 2. TAGGING & METADATA CONVENTIONS

### 2.1 Core Tag Types

| Type        | Format         | Example          | Purpose                          |
|-------------|----------------|------------------|----------------------------------|
| Character   | `[NAME]`       | `[MARCUS]`       | Persistent character identity    |
| Location    | `[LOC_NAME]`   | `[LOC_CAFE]`     | Scene/location anchor            |
| Environment | `[ENV_NAME]`   | `[ENV_FOREST]`   | Broader environmental context    |
| Prop        | `[PROP_NAME]`  | `[PROP_RING]`    | Important objects / plot devices |
| Brand       | `[BRAND_NAME]` | `[BRAND_NIKE]`   | Brand / IP references            |

### 2.2 Tagging Rules

- **Same entity = same tag** across all documents and stages.
- **No abbreviations**: `[MARCUS]` not `[MARC]`.
- **No suffixes in base tag**: `[MARCUS]` not `[MARCUS_ANGRY]`.
- **Prefix locations with `LOC_`**: `[LOC_APARTMENT]`, `[LOC_CAFE]`.
- **Prefix props with `PROP_`**: `[PROP_RING]`, `[PROP_LETTER]`.
- **UPPER_SNAKE_CASE** only; no spaces inside tags.

### 2.3 Tag Registries

All systems that introduce tags must also maintain a **registry table** summarizing them. Minimal schema:

```yaml
character_tags:
  - tag: "[MARCUS]"
    role: "protagonist"
    notes: "40s, worn but kind"

location_tags:
  - tag: "[LOC_CAFE]"
    description: "street cafe, exterior, day"

prop_tags:
  - tag: "[PROP_LETTER]"
    description: "key plot item, worn paper"
```

Downstream tooling can map these tags to folders/files as described in `PROJECT_SCAFFOLDING.md`.

---

## 3. SHARED OUTPUT SCHEMAS

These schemas are **conceptual contracts**. Each system may format them as Markdown tables or YAML/JSON, but the fields should stay consistent.

### 3.1 Beat / Shot Outline Item

```yaml
item_id: "1.2"          # scene.shot index or similar
scene_title: "Arrival at the Cafe"
shot_label: "INTRODUCE MARCUS"
location_tag: "[LOC_CAFE]"
character_tags: ["[MARCUS]"]
shot_type: "medium"
composition: "rule of thirds, left"
action: "MARCUS enters, scanning the crowd"
notes: "no dialogue; set mood of quiet tension"
quality_score:
  overall: 90
  dimensions:
    coherence: 92
    tag_consistency: 95
    visual_specificity: 88
```

### 3.2 Storyboard Prompt Item

```yaml
frame_id: "F001"
source_shot_id: "1.2"
prompt_text: "full text prompt here..."
characters: ["[MARCUS]"]
location: "[LOC_CAFE]"
props: ["[PROP_RING]"]
style_profile: "noir, warm practicals, shallow depth of field"
quality_score:
  overall: 88
  dimensions:
    completeness: 90
    style_alignment: 85
    technical_clarity: 87
```

---

## 4. SCORING & SELF-EVALUATION (LLM-as-a-Judge Pattern)

Based on the Agentic Design Patterns guide (Chapter 19: Evaluation and Monitoring).

### 4.1 LLM-as-a-Judge Overview

All Prometheus components use the **LLM-as-a-Judge** pattern for quality evaluation:
- A separate LLM call evaluates generated content against a structured rubric
- Each rubric has **5 dimensions**, each scored **1-5**
- Evaluation returns structured JSON with scores, rationale, and actionable feedback

**Implementation:** See `scripts/llm_judge.py` for the unified scoring module.

### 4.2 Scoring Scale (1-5 per dimension)

| Score | Label       | Meaning                                      |
|-------|-------------|----------------------------------------------|
| 1     | Critical    | Fundamentally broken, requires complete overhaul |
| 2     | Weak        | Significant gaps or inconsistencies, major revision needed |
| 3     | Developing  | Functional but needs refinement, minor issues present |
| 4     | Strong      | Professional quality, minor polish only      |
| 5     | Exceptional | Outstanding, publication-ready               |

**Pass threshold:** Overall score of **4** or higher required to pass.

### 4.3 Standard Rubric Dimensions by Content Type

#### Shot Expansion (Director)
1. **Visual Clarity** – Can this be visualized/rendered precisely?
2. **Cinematic Technique** – Camera, lighting, composition integrated?
3. **Emotional Resonance** – Mood and atmosphere palpable?
4. **Narrative Coherence** – Advances story, character, theme?
5. **Technical Completeness** – All metadata present and tagged?

#### Story Outline (Writer)
1. **Structural Integrity** – Clear beginning, middle, end with turning points?
2. **Character Arcs** – Compelling character transformations?
3. **Thematic Depth** – Rich thematic exploration?
4. **Pacing & Tension** – Masterful escalation with varied rhythm?
5. **Originality** – Surprising, inventive, memorable?

#### Scene Prose (Writer)
1. **Prose Quality** – Vivid, precise, literary-quality writing?
2. **Sensory Immersion** – Full sensory engagement?
3. **Character Voice** – Each character has unique voice?
4. **Emotional Authenticity** – Deep psychological truth?
5. **Scene Purpose** – Every beat serves story/character/theme?

### 4.4 Judgment Output Format

All evaluations return structured JSON:

```json
{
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
    "Visual Clarity: Good specificity in describing scene elements",
    "Cinematic Technique: Excellent use of lighting and camera direction",
    "Narrative Coherence: Connection to broader story could be stronger"
  ],
  "concerns": [
    "Character motivation not clearly reflected in visual direction"
  ],
  "recommended_action": "approve"
}
```

**Recommended actions:**
- `approve` – Ready for use
- `revise_minor` – Small adjustments needed
- `revise_major` – Significant rework required
- `reject` – Start over

### 4.5 Self-Revision Loop Pattern

After generating an output, the agent should:

1. **Evaluate** using the appropriate rubric via `LLMJudge.evaluate()`
2. **Check** if `result.passed` is True (overall_score >= 4)
3. **If failed**, use `result.detailed_feedback` and `result.concerns` to guide revision
4. **Revise once** focusing on the weakest dimensions
5. **Re-evaluate** and output both the final artifact and judgment

Example usage:

```python
from llm_judge import LLMJudge, RubricType, format_judgment_display

judge = LLMJudge(llm_call_fn, "gemini-2.5-pro")
result = judge.evaluate(content, RubricType.SHOT_EXPANSION)

if not result.passed:
    # Revise based on feedback
    revised = revise_content(content, result.detailed_feedback, result.concerns)
    result = judge.evaluate(revised, RubricType.SHOT_EXPANSION)

print(format_judgment_display(result))
```

---

## 5. AGENTIC & MULTI-MODEL PATTERNS

### 5.1 Micro-Tasking

- Process **one unit at a time** (one story, one beat list, one shot, or one frame).
- Apply full deliberation and scoring to that unit before proceeding.
- Avoid batching that causes shallow coverage.

### 5.2 Multi-Model Verification (LLM-as-a-Judge)

When integrating multiple models (e.g., Claude, Gemini, GPT):

1. **Primary Model** generates the artifact.
2. **Judge Model** evaluates using `LLMJudge` with the appropriate rubric.
3. If `result.passed` is False or `result.concerns` contains critical issues:
   - Primary model revises based on `result.detailed_feedback`
   - Re-evaluate until passed or max iterations reached

Outputs should include the full judgment:

```json
{
  "model_verification": {
    "generator_model": "gpt-4.1",
    "judge_model": "gemini-2.5-pro",
    "judgment": {
      "overall_score": 4,
      "dimension_scores": {"Visual Clarity": 4, "Cinematic Technique": 5, "...": "..."},
      "passed": true,
      "recommended_action": "approve",
      "concerns": []
    },
    "iterations": 1
  }
}
```

### 5.3 Error-Handling Pattern

If critical input is missing, contradictory, or overlong:
- **Prefer asking a targeted clarification question** over hallucinating.
- If clarification is impossible (e.g., system prompt-only mode), explicitly:
  - State assumptions being made.
  - Limit scope rather than guessing full details.

---

## 6. TOKEN & FORMAT GUIDELINES

- Keep base system prompts **under ~800 tokens** where possible.
- Use **headings + concise bullets** instead of long prose paragraphs.
- Prefer **YAML/JSON blocks** for any structured data.
- Reuse schemas and patterns from this REFERENCE instead of inventing new ones.

---

## 7. HOW OTHER DOCS SHOULD REFERENCE THIS FILE

When another spec needs tags, schemas, or scoring rules, it should:

- Link to this file, e.g.: 
  - "See `REFERENCE.md` §2 for tag formats and rules."
  - "Scoring uses the standard rubric in `REFERENCE.md` §4."
- Only add **delta rules** specific to that system, not redefine global ones.

