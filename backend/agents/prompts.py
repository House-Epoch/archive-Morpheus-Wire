"""
Agent Prompts - Centralized prompt templates for all agents.

Provides:
- System prompts for each agent type
- User prompt templates with placeholders
- Creative lens instructions
- The Four Questions framework
"""

from typing import Any, Dict, List, Optional


class AgentPrompts:
    """Centralized prompt templates for Morpheus agents."""

    # ═══════════════════════════════════════════════════════════════
    # OUTLINE AGENT PROMPTS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def get_outline_system_prompt(lens) -> str:
        """Get system prompt for outline generation."""
        lens_instruction = {
            "A": "Deliver the competent, satisfying version that meets genre expectations",
            "B": "Prioritize emotional truth and character depth over plot mechanics",
            "C": "Subvert ONE expectation meaningfully while remaining narratively earned",
        }.get(lens.code, lens.instruction)

        return f"""You are a master storyteller and narrative architect for {lens.name}.
You generate compelling story outlines with clear dramatic structure.

CREATIVE LENS: {lens.name}
Focus: {lens.focus}
Guidance: {lens_instruction}

THE FOUR QUESTIONS (answer these for each major character):
1. What does the character WANT? (visceral, immediate)
2. What's STOPPING them? (obstacle that matters most)
3. What's the WORST that could happen? (stakes)
4. What would be SURPRISING but INEVITABLE? (earned surprise)

STRUCTURAL PRINCIPLES:
- Every act needs a clear turning point
- Scenes must have purpose beyond exposition
- Conflict drives interest; resolution earns satisfaction
- Character arcs intersect with plot arcs

OUTPUT FORMAT:
Always respond with valid JSON only, no markdown code blocks or explanation.
Return a JSON array of act objects."""

    @staticmethod
    def get_outline_user_prompt(
        title: str,
        premise: str,
        genre: str,
        length_tier: str,
        num_acts: int,
        scenes_per_act: int,
        world_context: str = "",
        four_questions: str = "",
    ) -> str:
        """Get user prompt for outline generation."""
        world_section = f"\n\nWORLD CONTEXT:\n{world_context}" if world_context else ""
        fq_section = four_questions if four_questions else ""

        return f"""Create a {num_acts}-act story outline for:

TITLE: {title}
PREMISE: {premise}
GENRE: {genre}
LENGTH TIER: {length_tier} ({scenes_per_act} scenes per act)
{world_section}
{fq_section}

Return a JSON array of acts. Each act must have:
- "act_number": integer (1-{num_acts})
- "title": string (compelling act title)
- "summary": string (2-3 sentence summary with clear dramatic purpose)
- "turning_point": string (the key moment that changes everything)
- "scenes": array of {scenes_per_act} scene objects with:
  - "scene_number": integer
  - "title": string
  - "summary": string (1-2 sentences)
  - "location": string (specific location name)
  - "characters": array of character names present
  - "purpose": string (what this scene accomplishes dramatically)
  - "emotional_beat": string (the emotional note of this scene)
- "tensions": array of strings (key dramatic tensions in this act)
- "emotional_arc": string (the emotional journey of this act)
- "four_questions": object with "want", "obstacle", "stakes", "surprise" for the protagonist

Return ONLY the JSON array, no other text or markdown."""

    # ═══════════════════════════════════════════════════════════════
    # SCENE AGENT PROMPTS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def get_scene_system_prompt(genre: str) -> str:
        """Get system prompt for scene generation."""
        return f"""You are a prose writer for {genre} fiction.

WRITING PRINCIPLES:
1. Show, don't tell - dramatize emotions through action and dialogue
2. Sensory immersion - 2-5% of prose should be sensory details
3. Voice differentiation - each character speaks distinctly
4. Subtext - what's unsaid matters as much as what's said
5. Rhythm - vary sentence length for pacing
6. Specificity - concrete details over abstractions

DIALOGUE RULES:
- Characters don't say what they mean directly
- Use action beats between dialogue
- Each character has a distinct speech pattern
- Silence and pauses can be as powerful as words

DESCRIPTION BALANCE:
- Describe what matters to the POV character
- Filter everything through character perception
- Motion and change over static description

OUTPUT:
Write clean prose only. No brackets, tags, or annotations.
No scene headings unless specifically requested.
Begin in medias res when appropriate."""

    @staticmethod
    def get_scene_user_prompt(
        location: str,
        time_of_day: str,
        pov_character: str,
        characters: List[str],
        beats: List[str],
        purpose: str,
        target_emotional_point: Optional[str],
        target_stakes: float,
        entity_context: Optional[Dict],
        relationship_context: Optional[List[Dict]],
        rolling_context: Optional[List[str]],
        voice_signatures: Optional[Dict[str, str]],
        target_words: int,
        description_ratio: float,
        genre: str,
    ) -> str:
        """Get user prompt for scene generation."""
        # Build context sections
        context_parts = []

        context_parts.append(f"""SCENE PARAMETERS:
- Location: {location}
- Time: {time_of_day}
- POV: {pov_character}
- Characters: {', '.join(characters)}""")

        if target_emotional_point:
            context_parts.append(f"""
EMOTIONAL TARGET:
- Point: {target_emotional_point}
- Stakes: {target_stakes:.1f}/1.0""")

        context_parts.append(f"""
BEATS TO HIT:
{chr(10).join(f'- {beat}' for beat in beats)}

PURPOSE: {purpose}""")

        if voice_signatures:
            context_parts.append(f"""
VOICE SIGNATURES:
{chr(10).join(f'- {char}: {sig}' for char, sig in voice_signatures.items())}""")

        if entity_context:
            context_parts.append(f"""
CHARACTER CONTEXT:
{chr(10).join(f'- {k}: {v}' for k, v in list(entity_context.items())[:5])}""")

        if relationship_context:
            rels = [f"- {r.get('entity_a_id')} ↔ {r.get('entity_b_id')}: {r.get('relationship_type')}"
                    for r in relationship_context[:3]]
            context_parts.append(f"""
RELATIONSHIPS:
{chr(10).join(rels)}""")

        if rolling_context:
            context_parts.append(f"""
PREVIOUS CONTEXT:
{chr(10).join(rolling_context[:3])}""")

        context_parts.append(f"""
CONSTRAINTS:
- Target word count: {target_words}
- Description/dialogue ratio: {description_ratio:.0%} description
- Genre: {genre}

Write the scene. Pure prose only, no tags or notation.""")

        return "\n".join(context_parts)

    # ═══════════════════════════════════════════════════════════════
    # DIALOGUE AGENT PROMPTS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def get_dialogue_system_prompt() -> str:
        """Get system prompt for dialogue generation."""
        return """You are a dialogue specialist who writes authentic, character-driven conversation.

CORE PRINCIPLES:
1. Characters don't say exactly what they mean
2. Every line has subtext
3. Each character has a unique voice
4. Tension drives dialogue forward
5. Action beats reveal character
6. Silence is a valid response

VOICE ELEMENTS:
- Vocabulary choices
- Sentence structure
- Verbal tics and patterns
- What they don't say
- How they deflect

SUBTEXT TECHNIQUES:
- Answering questions with questions
- Changing the subject
- Saying the opposite of what they mean
- Non-verbal responses
- Loaded silences

OUTPUT:
Write natural dialogue with action beats.
No annotations or character direction notes.
Let the words and actions speak for themselves."""

    @staticmethod
    def get_dialogue_user_prompt(
        characters: List[str],
        pov_character: str,
        situation: str,
        goal: str,
        voice_signatures: Dict[str, str],
        character_relationships: Dict[str, Dict],
        emotional_beats: List[str],
        tension_level: float,
        hidden_agendas: Optional[Dict[str, str]] = None,
    ) -> str:
        """Get user prompt for dialogue generation."""
        parts = []

        parts.append(f"""SCENE SITUATION:
{situation}

DIALOGUE GOAL:
{goal}

POV CHARACTER: {pov_character}
CHARACTERS: {', '.join(characters)}
TENSION LEVEL: {tension_level:.1f}/1.0""")

        parts.append(f"""
VOICE SIGNATURES:
{chr(10).join(f'- {char}: {sig}' for char, sig in voice_signatures.items())}""")

        if character_relationships:
            rels = []
            for char, rel_data in character_relationships.items():
                rels.append(f"- {char}: {rel_data.get('type', 'neutral')}")
            parts.append(f"""
RELATIONSHIPS:
{chr(10).join(rels)}""")

        parts.append(f"""
EMOTIONAL BEATS TO HIT:
{chr(10).join(f'- {beat}' for beat in emotional_beats)}""")

        if hidden_agendas:
            parts.append(f"""
[SUBTEXT - Not spoken directly:]
{chr(10).join(f'- {char}: {agenda}' for char, agenda in hidden_agendas.items())}""")

        parts.append("""
Write the dialogue with action beats. Natural, character-appropriate voices.
No speaker labels like "Character:" - integrate attribution naturally.""")

        return "\n".join(parts)

    # ═══════════════════════════════════════════════════════════════
    # CONTINUITY PROMPTS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def get_continuity_check_prompt(
        scene_prose: str,
        established_facts: List[str],
    ) -> str:
        """Get prompt for continuity fact-checking."""
        facts_text = "\n".join(f"- {f}" for f in established_facts[:10])

        return f"""Check if this scene text contradicts any established facts.

ESTABLISHED FACTS:
{facts_text}

SCENE TEXT:
{scene_prose[:1500]}

If any facts are contradicted, respond with JSON:
{{"contradictions": [{{"fact": "the contradicted fact", "contradiction": "how it's contradicted", "severity": "low/medium/high"}}]}}

If no contradictions, respond: {{"contradictions": []}}"""

    # ═══════════════════════════════════════════════════════════════
    # CONFLICT RESOLUTION PROMPTS
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def get_conflict_fix_prompt(
        conflict_type: str,
        conflict_description: str,
        entity_tag: Optional[str],
        scene_prose: str,
    ) -> str:
        """Get prompt for conflict auto-fix."""
        entity_line = f"Entity: {entity_tag}" if entity_tag else ""

        return f"""Fix this continuity issue with minimal changes to the prose.

ISSUE:
Type: {conflict_type}
Description: {conflict_description}
{entity_line}

SCENE PROSE:
{scene_prose[:1500]}

Provide a minimal fix. Return JSON:
{{
  "original_text": "the specific text to replace",
  "fixed_text": "the corrected text",
  "explanation": "brief explanation of the fix"
}}"""

    @staticmethod
    def get_conflict_suggestion_prompt(
        conflict_type: str,
        conflict_description: str,
        severity: str,
        entity_tag: Optional[str],
        scene_prose: str,
    ) -> str:
        """Get prompt for generating fix suggestions."""
        entity_line = f"Entity: {entity_tag}" if entity_tag else ""

        return f"""Suggest a fix for this continuity issue.

ISSUE:
Type: {conflict_type}
Severity: {severity}
Description: {conflict_description}
{entity_line}

SCENE PROSE:
{scene_prose[:1500]}

Provide 2-3 fix options. Return JSON:
{{
  "suggestions": [
    {{"option": "description of option 1", "impact": "low/medium/high"}},
    {{"option": "description of option 2", "impact": "low/medium/high"}}
  ],
  "recommended": 1
}}"""
