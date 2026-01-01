"""
Morpheus Creative Mechanics Module.

Components:
- FourQuestions: Creative foundation framework
- CreativeLenses: A/B/C variance generation
- CreativeConstraints: Generative constraints library
- QualityScorer: Creative quality assessment
- TemperatureControl: Dynamic temperature adjustment
"""

from .four_questions import FourQuestions, generate_four_questions
from .lenses import CreativeLens, CREATIVE_LENSES, get_lens
from .constraints import CreativeConstraint, CONSTRAINT_LIBRARY, apply_constraints
from .quality_scorer import QualityScorer, QualityDimension, QualityReport
from .temperature_control import TemperatureController, TemperatureProfile

__all__ = [
    # Four Questions
    "FourQuestions",
    "generate_four_questions",
    # Lenses
    "CreativeLens",
    "CREATIVE_LENSES",
    "get_lens",
    # Constraints
    "CreativeConstraint",
    "CONSTRAINT_LIBRARY",
    "apply_constraints",
    # Quality
    "QualityScorer",
    "QualityDimension",
    "QualityReport",
    # Temperature
    "TemperatureController",
    "TemperatureProfile",
]
