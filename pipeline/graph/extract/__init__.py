"""O2 — deterministic extract (scenes, beats, dialogue, entity census).

Proposal layer only: does not replace hermetic Stage 1 unless wired by flag.
Port lineage: lucid-lines scene-parser / dialogue-parser / fast-extract.
"""

from pipeline.graph.extract.api import (
    det_extract_enabled,
    dialogue_inventory_count,
    run_deterministic_extract,
    write_extract_proposal,
)
from pipeline.graph.extract.dialogue import extract_dialogue
from pipeline.graph.extract.scene_parser import parse_scenes

__all__ = [
    "det_extract_enabled",
    "dialogue_inventory_count",
    "extract_dialogue",
    "parse_scenes",
    "run_deterministic_extract",
    "write_extract_proposal",
]
