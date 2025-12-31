"""Emotional Library API endpoints - 500-point emotional grid."""
from typing import List, Optional
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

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


def calculate_color(valence: float, arousal: float, stakes: float = 0.5) -> str:
    """Calculate display color for emotional point."""
    # Hue from valence (-1 to 1 -> 240 to 0)
    hue = int(120 - valence * 120)
    if hue < 0:
        hue += 360
    
    # Saturation from arousal
    saturation = int(20 + arousal * 80)
    
    # Lightness from stakes
    lightness = int(30 + stakes * 40)
    
    return f"hsl({hue}, {saturation}%, {lightness}%)"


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


# Pre-generate the 500-point emotional library
EMOTIONAL_LIBRARY = {}
VALENCE_STEPS = 25
AROUSAL_STEPS = 20

EMOTION_NAMES = {
    "Q1_POSITIVE_HIGH": ["excited", "elated", "triumphant", "ecstatic", "thrilled"],
    "Q2_NEGATIVE_HIGH": ["angry", "afraid", "alarmed", "terrified", "enraged"],
    "Q3_NEGATIVE_LOW": ["sad", "depressed", "tired", "melancholic", "despairing"],
    "Q4_POSITIVE_LOW": ["calm", "content", "peaceful", "serene", "relaxed"]
}

for v_idx in range(VALENCE_STEPS):
    for a_idx in range(AROUSAL_STEPS):
        valence = -1.0 + (v_idx / (VALENCE_STEPS - 1)) * 2.0
        arousal = a_idx / (AROUSAL_STEPS - 1)
        point_id = f"E_{v_idx:02d}{a_idx:02d}"
        quadrant = get_quadrant(valence, arousal)
        
        # Get emotion name based on quadrant and position
        emotion_list = EMOTION_NAMES[quadrant]
        emotion_idx = int((abs(valence) + arousal) / 2 * (len(emotion_list) - 1))
        emotion_name = emotion_list[min(emotion_idx, len(emotion_list) - 1)]
        
        EMOTIONAL_LIBRARY[point_id] = EmotionalPoint(
            id=point_id,
            valence=round(valence, 3),
            arousal=round(arousal, 3),
            name=emotion_name,
            description=f"{emotion_name.title()} (V:{valence:.2f}, A:{arousal:.2f})",
            color=calculate_color(valence, arousal),
            quadrant=quadrant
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
    """Recognize emotion in text (placeholder for RAG integration)."""
    # TODO: Implement with RAG/LLM
    return {
        "text": text,
        "recognized_point": "E_1210",
        "confidence": 0.75,
        "message": "RAG integration pending"
    }

