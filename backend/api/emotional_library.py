"""Emotional Library API endpoints - 500-point emotional grid."""
import logging
from typing import List, Optional
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from core.colors import valence_arousal_to_hex

logger = logging.getLogger("morpheus.api.emotional_library")
router = APIRouter()


class EmotionalPoint(BaseModel):
    """A single emotional point in the 500-point grid."""
    id: str
    valence: float
    arousal: float
    name: str
    description: str
    color: str
    quadrant: str
    synonyms: List[str] = []
    narrative_use: str = ""


def calculate_color(valence: float, arousal: float, stakes: float = 0.5) -> str:
    """Calculate display color for emotional point."""
    return valence_arousal_to_hex(valence, arousal, stakes)


def get_quadrant(valence: float, arousal: float) -> str:
    """Get quadrant name for emotional point."""
    if valence >= 0 and arousal >= 0.5:
        return "Q1_POSITIVE_HIGH"
    elif valence < 0 and arousal >= 0.5:
        return "Q2_NEGATIVE_HIGH"
    elif valence < 0 and arousal < 0.5:
        return "Q3_NEGATIVE_LOW"
    else:
        return "Q4_POSITIVE_LOW"


# Extended emotion vocabulary with narrative uses
EMOTION_DATA = {
    "Q1_POSITIVE_HIGH": {
        "emotions": [
            ("excited", ["eager", "enthusiastic", "animated"], "opening hooks, reveals"),
            ("elated", ["jubilant", "overjoyed", "exultant"], "victories, achievements"),
            ("triumphant", ["victorious", "conquering", "prevailing"], "climax moments"),
            ("ecstatic", ["rapturous", "blissful", "euphoric"], "peak emotional moments"),
            ("thrilled", ["exhilarated", "electrified", "invigorated"], "discoveries, surprises"),
            ("passionate", ["ardent", "fervent", "intense"], "romantic peaks, convictions"),
            ("delighted", ["charmed", "enchanted", "pleased"], "pleasant surprises"),
            ("inspired", ["motivated", "driven", "awakened"], "character transformation"),
        ],
        "arousal_threshold": 0.5
    },
    "Q2_NEGATIVE_HIGH": {
        "emotions": [
            ("angry", ["irate", "furious", "incensed"], "confrontations, betrayals"),
            ("afraid", ["frightened", "scared", "terrified"], "danger, suspense"),
            ("alarmed", ["startled", "shocked", "panicked"], "sudden threats"),
            ("terrified", ["horrified", "petrified", "aghast"], "horror beats, mortal danger"),
            ("enraged", ["livid", "seething", "wrathful"], "revenge, injustice"),
            ("desperate", ["frantic", "frenzied", "wild"], "high stakes escapes"),
            ("anxious", ["worried", "nervous", "uneasy"], "building tension"),
            ("disgusted", ["revolted", "repulsed", "sickened"], "moral violations"),
        ],
        "arousal_threshold": 0.5
    },
    "Q3_NEGATIVE_LOW": {
        "emotions": [
            ("sad", ["sorrowful", "mournful", "dejected"], "loss, separation"),
            ("depressed", ["despondent", "hopeless", "defeated"], "low points, despair"),
            ("tired", ["exhausted", "weary", "drained"], "aftermath, consequences"),
            ("melancholic", ["wistful", "nostalgic", "pensive"], "reflection, memory"),
            ("despairing", ["forlorn", "desolate", "bereft"], "darkest hour"),
            ("lonely", ["isolated", "abandoned", "forsaken"], "alienation arcs"),
            ("ashamed", ["humiliated", "mortified", "guilty"], "moral failure"),
            ("empty", ["hollow", "numb", "void"], "emotional aftermath"),
        ],
        "arousal_threshold": 0.5
    },
    "Q4_POSITIVE_LOW": {
        "emotions": [
            ("calm", ["composed", "tranquil", "untroubled"], "resolution, peace"),
            ("content", ["satisfied", "fulfilled", "gratified"], "quiet victories"),
            ("peaceful", ["placid", "restful", "at ease"], "endings, acceptance"),
            ("serene", ["tranquil", "still", "undisturbed"], "meditation, clarity"),
            ("relaxed", ["comfortable", "at rest", "unbothered"], "recovery beats"),
            ("hopeful", ["optimistic", "encouraged", "expectant"], "new beginnings"),
            ("grateful", ["thankful", "appreciative", "blessed"], "recognition moments"),
            ("tender", ["gentle", "soft", "affectionate"], "intimate scenes"),
        ],
        "arousal_threshold": 0.5
    }
}

# Pre-generate the 500-point emotional library
EMOTIONAL_LIBRARY = {}
VALENCE_STEPS = 25
AROUSAL_STEPS = 20

for v_idx in range(VALENCE_STEPS):
    for a_idx in range(AROUSAL_STEPS):
        valence = -1.0 + (v_idx / (VALENCE_STEPS - 1)) * 2.0
        arousal = a_idx / (AROUSAL_STEPS - 1)
        point_id = f"E_{v_idx:02d}{a_idx:02d}"
        quadrant = get_quadrant(valence, arousal)

        # Get emotion data from extended vocabulary
        quad_data = EMOTION_DATA[quadrant]
        emotion_list = quad_data["emotions"]

        # Select emotion based on intensity (distance from center of quadrant)
        intensity = (abs(valence) + arousal) / 2
        emotion_idx = int(intensity * (len(emotion_list) - 1))
        emotion_idx = min(emotion_idx, len(emotion_list) - 1)

        emotion_name, synonyms, narrative_use = emotion_list[emotion_idx]

        EMOTIONAL_LIBRARY[point_id] = EmotionalPoint(
            id=point_id,
            valence=round(valence, 3),
            arousal=round(arousal, 3),
            name=emotion_name,
            description=f"{emotion_name.title()} (V:{valence:.2f}, A:{arousal:.2f})",
            color=calculate_color(valence, arousal),
            quadrant=quadrant,
            synonyms=synonyms,
            narrative_use=narrative_use
        )


@router.get("", response_model=List[EmotionalPoint])
async def get_emotional_library():
    """Get all 500 emotional points."""
    return list(EMOTIONAL_LIBRARY.values())


@router.get("/{point_id}", response_model=EmotionalPoint)
async def get_emotional_point(point_id: str):
    """Get a single emotional point."""
    if point_id not in EMOTIONAL_LIBRARY:
        raise HTTPException(status_code=404, detail=f"Point {point_id} not found")
    return EMOTIONAL_LIBRARY[point_id]


@router.get("/search/")
async def search_emotions(q: str = Query(..., min_length=2)):
    """Search emotional points by term."""
    results = []
    q_lower = q.lower()
    for point in EMOTIONAL_LIBRARY.values():
        if q_lower in point.name.lower() or q_lower in point.description.lower():
            results.append(point)
    return results[:20]


@router.get("/suggest-transition/")
async def suggest_transition(from_id: str = Query(...)):
    """Suggest valid emotional transitions from a point."""
    if from_id not in EMOTIONAL_LIBRARY:
        raise HTTPException(status_code=404, detail=f"Point {from_id} not found")
    
    from_point = EMOTIONAL_LIBRARY[from_id]
    suggestions = []
    
    for point in EMOTIONAL_LIBRARY.values():
        # Calculate emotional distance
        v_diff = abs(point.valence - from_point.valence)
        a_diff = abs(point.arousal - from_point.arousal)
        distance = (v_diff ** 2 + a_diff ** 2) ** 0.5
        
        # Suggest points within reasonable transition distance
        if 0.1 < distance < 0.5:
            suggestions.append({
                "point": point,
                "distance": round(distance, 3),
                "transition_type": "gradual" if distance < 0.3 else "moderate"
            })
    
    # Sort by distance and return top 10
    suggestions.sort(key=lambda x: x["distance"])
    return suggestions[:10]


@router.post("/recognize")
async def recognize_emotion(text: str):
    """Recognize emotion in text using LLM."""
    from core.llm import call_grok

    logger.info(f"[API] Recognizing emotion in text: {text[:50]}...")

    try:
        # Use LLM to analyze the emotional content
        system_prompt = """You are an emotion analyst. Analyze the given text and identify the primary emotion.
Return a JSON object with:
- "emotion": the primary emotion name (e.g., "excited", "sad", "angry")
- "valence": emotional valence from -1.0 (negative) to 1.0 (positive)
- "arousal": emotional intensity from 0.0 (calm) to 1.0 (intense)
- "confidence": your confidence in this analysis from 0.0 to 1.0
- "reasoning": brief explanation

Return ONLY the JSON object."""

        response = await call_grok(
            prompt=f"Analyze the emotion in this text:\n\n\"{text}\"",
            system_prompt=system_prompt,
            temperature=0.3,
            max_tokens=200
        )

        # Parse response
        import json
        import re

        cleaned = response.strip()
        if "```" in cleaned:
            code_block_pattern = r"```(?:json)?\s*([\s\S]*?)```"
            matches = re.findall(code_block_pattern, cleaned)
            if matches:
                cleaned = max(matches, key=len).strip()

        first_brace = cleaned.find('{')
        last_brace = cleaned.rfind('}')
        if first_brace != -1 and last_brace != -1:
            cleaned = cleaned[first_brace:last_brace + 1]

        result = json.loads(cleaned)

        # Find closest point in library
        target_valence = result.get("valence", 0)
        target_arousal = result.get("arousal", 0.5)

        closest_point = None
        min_distance = float("inf")

        for point in EMOTIONAL_LIBRARY.values():
            v_diff = point.valence - target_valence
            a_diff = point.arousal - target_arousal
            distance = (v_diff ** 2 + a_diff ** 2) ** 0.5

            if distance < min_distance:
                min_distance = distance
                closest_point = point

        return {
            "text": text[:100],
            "recognized_emotion": result.get("emotion", "neutral"),
            "valence": result.get("valence", 0),
            "arousal": result.get("arousal", 0.5),
            "confidence": result.get("confidence", 0.5),
            "reasoning": result.get("reasoning", ""),
            "matched_point": closest_point.model_dump() if closest_point else None,
            "matched_point_id": closest_point.id if closest_point else None
        }

    except Exception as e:
        logger.error(f"[API] Emotion recognition failed: {e}")
        # Fallback to simple keyword matching with consistent response schema
        text_lower = text.lower()

        # Simple keyword-based fallback
        if any(word in text_lower for word in ["happy", "joy", "excited", "love"]):
            return {
                "text": text[:100],
                "recognized_emotion": "joyful",
                "valence": 0.8,
                "arousal": 0.7,
                "confidence": 0.5,
                "reasoning": "",
                "matched_point": None,
                "matched_point_id": "E_2015",
                "fallback": True
            }
        elif any(word in text_lower for word in ["sad", "cry", "grief", "loss"]):
            return {
                "text": text[:100],
                "recognized_emotion": "sad",
                "valence": -0.7,
                "arousal": 0.3,
                "confidence": 0.5,
                "reasoning": "",
                "matched_point": None,
                "matched_point_id": "E_0505",
                "fallback": True
            }
        elif any(word in text_lower for word in ["angry", "rage", "furious"]):
            return {
                "text": text[:100],
                "recognized_emotion": "angry",
                "valence": -0.8,
                "arousal": 0.8,
                "confidence": 0.5,
                "reasoning": "",
                "matched_point": None,
                "matched_point_id": "E_0515",
                "fallback": True
            }
        else:
            return {
                "text": text[:100],
                "recognized_emotion": "neutral",
                "valence": 0.0,
                "arousal": 0.5,
                "confidence": 0.3,
                "reasoning": "",
                "matched_point": None,
                "matched_point_id": "E_1210",
                "fallback": True
            }

