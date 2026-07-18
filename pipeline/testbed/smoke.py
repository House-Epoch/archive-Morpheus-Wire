"""Deterministic provider substitute for the isolated testbed smoke lane.

The smoke lane deliberately uses a fixed, repository-owned story.  It proves
the complete Phase 0-5 graph-v5 authoring and mechanical pipeline without
network access, credentials, shared-backend writes, or billable media calls.
It is not available to the production runner.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from pipeline.ensemble.spec import PIPELINE_ENGINE


SMOKE_SOURCE = (
    "Mara enters the observatory carrying a lantern. "
    "She lights it beside the brass telescope."
)


def smoke_document_id() -> str:
    return "source_" + hashlib.sha256(b"source_files/pitch.md").hexdigest()[:16]


def create_smoke_project(project_dir: Path, *, run_id: str) -> Path:
    """Create a minimal isolated graph-v5 project owned by one smoke run."""

    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True, exist_ok=False)
    (source_dir / "pitch.md").write_text(SMOKE_SOURCE, encoding="utf-8")
    config = {
        "projectName": "Pipeline Testbed Smoke",
        "projectId": f"testbed_{run_id}",
        "creativeFreedom": "strict",
        "projectScope": "film",
        "beatBudget": "auto",
        "frameBudget": "auto",
        "framesPerBeat": 6,
        "mediaStyle": "live_clear",
        "mediaStylePrefix": "cinematic live action",
        "pipeline": "terminal_testbed",
        "pipelineEngine": PIPELINE_ENGINE,
        "aspectRatio": "16:9",
        "sourceFiles": ["source_files/pitch.md"],
        "runId": run_id,
    }
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(config, indent=2) + "\n", encoding="utf-8"
    )
    return project_dir


_RESPONSES: dict[str, dict[str, Any]] = {
    "world_schema": {
        "world": {
            "era": "near future",
            "advancements": "precision astronomy",
            "principles": [
                {"tag": "principle_observation", "description": "Measure before acting."}
            ],
            "species_records": [
                {"species_id": "species_human", "description": "Human"}
            ],
        },
        "locations": [
            {
                "id": "loc_observatory",
                "name": "Observatory",
                "classification": "named",
                "description": "A brass-telescope observatory.",
                "evidence": [{"document_id": "DOC", "excerpt": "observatory"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["world and location coverage"],
        "logic_checks": ["world/location handoff is coherent"],
    },
    "story_schema": {
        "synopsis": "Mara lights a lantern at an observatory.",
        "key_events": [
            {
                "id": "evt_mara_lights_lantern",
                "summary": "Mara enters and lights the lantern.",
                "evidence": [{"document_id": "DOC", "excerpt": SMOKE_SOURCE}],
            }
        ],
        "narratives": [
            {
                "id": "nar_main",
                "description": "Arrival and illumination",
                "events": ["evt_mara_lights_lantern"],
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["ordered event and narrative coverage"],
        "logic_checks": ["event order and narrative references are coherent"],
    },
    "scene_schema": {
        "scenes": [
            {
                "id": "scene_observatory_arrival",
                "number": 1,
                "title": "Arrival",
                "start": "Mara enters carrying an unlit lantern.",
                "events": ["evt_mara_lights_lantern"],
                "end_fulfillment": "The lantern is lit beside the telescope.",
                "cast_present": ["cast_mara"],
                "locations": ["loc_observatory"],
                "sublocations": [],
                "props_present": ["prop_lantern"],
                "dialogue": [],
                "narrative": "nar_main",
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["scene dependency coverage"],
        "logic_checks": ["scene references are coherent"],
    },
    "cast_schema": {
        "cast": [
            {
                "id": "cast_mara",
                "name": "Mara",
                "tier": "key",
                "genotype": {
                    "gender": "woman",
                    "hair_color": "dark",
                    "eye_color": "brown",
                    "species": "human",
                },
                "age": "adult",
                "phenotype": {
                    "hair_length": "shoulder",
                    "height": "average",
                    "stature": "lean",
                },
                "states": [
                    {
                        "tag": "base",
                        "trigger": "scene start",
                        "wardrobe": {
                            "headwear": "none",
                            "top": "work coat",
                            "bottom": "trousers",
                            "footwear": "boots",
                            "accessories": "none",
                            "hair_style": "loose",
                        },
                        "description": "Mara's base appearance.",
                    }
                ],
                "evidence": [{"document_id": "DOC", "excerpt": "Mara"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["cast identity and state coverage"],
        "logic_checks": ["cast states are bindable"],
    },
    "prop_schema": {
        "props": [
            {
                "id": "prop_lantern",
                "name": "Lantern",
                "appearance": "A practical lantern.",
                "function": "Provides light.",
                "states": [
                    {
                        "tag": "base",
                        "appearance_delta": "unlit",
                        "trigger": "scene start",
                    }
                ],
                "evidence": [{"document_id": "DOC", "excerpt": "lantern"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["required prop and state coverage"],
        "logic_checks": ["props are placeable and stateful"],
    },
    "spatial_3d_location_schema": {
        "locations_3d": [
            {
                "location_id": "loc_observatory",
                "build_source": (
                    "W seed=7 u=m tod=night\n"
                    "P bx prop_lantern @0,0,0\n"
                    "C Mara @prop_lantern\n"
                ),
                "map": {"structures": [], "navigable_areas": ["main floor"]},
                "prop_placements": [
                    {"prop_id": "prop_lantern", "entity_path": "prop_lantern"}
                ],
                "camera_anchors": [
                    {"name": "center", "entity_path": "prop_lantern"}
                ],
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["location build coverage"],
        "logic_checks": ["spatial source is registry-valid"],
    },
    "beat_schema": {
        "scene_id": "scene_observatory_arrival",
        "beats": [
            {
                "id": "beat_light_lantern",
                "order": 1,
                "location_id": "loc_observatory",
                "sublocation_id": "",
                "time_of_day": "night",
                "initial_action": "Mara stands beside the unlit lantern.",
                "resolving_action": "Mara lights the lantern.",
                "performance": [
                    {"cast_id": "cast_mara", "note": "Careful and deliberate."}
                ],
                "dialogue_ids": [],
                "cast_states": [
                    {"entity_id": "cast_mara", "state_tag": "base", "base_reset": False}
                ],
                "prop_states": [
                    {
                        "entity_id": "prop_lantern",
                        "state_tag": "base",
                        "base_reset": False,
                    }
                ],
                "duration_target": 5.0,
                "narration": "",
                "act": {
                    "t": 0.0,
                    "lines": ["A @t=0 Mara pose=idle", "A @t=2 Mara pose=idle"],
                },
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["scene progression coverage"],
        "logic_checks": ["beat act is compilable"],
    },
    "spatial_act_schema": {
        "beat_id": "beat_light_lantern",
        "t": 0.0,
        "lines": ["A @t=0 Mara pose=idle", "A @t=2 Mara pose=idle"],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["cast-only executable staging for the approved beat"],
        "logic_checks": ["A statements compile against the canonical world"],
    },
}


class SmokeStructuredClient:
    """Strict deterministic client used only by ``pipeline.testbed --smoke``."""

    def __init__(self, document_id: str) -> None:
        self.document_id = document_id
        self.calls: list[str] = []

    def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        schema_name = str(kwargs["schema_name"])
        if schema_name not in _RESPONSES:
            raise ValueError(f"smoke lane has no fixture for schema {schema_name!r}")
        self.calls.append(schema_name)
        callback = kwargs.get("usage_callback")
        if callback:
            callback(
                {
                    "provider": "testbed-smoke",
                    "model": "deterministic-smoke-v1",
                    "response_id": f"smoke-{len(self.calls)}",
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "reasoning_tokens": 0,
                    "cached_input_tokens": 10,
                    "total_tokens": 125,
                    "estimated_cost_usd": 0.0,
                    "provider_reported_cost_usd": 0.0,
                    "cost_source": "test_fixture",
                }
            )
        payload = copy.deepcopy(_RESPONSES[schema_name])
        return json.loads(json.dumps(payload).replace("DOC", self.document_id))


__all__ = [
    "SMOKE_SOURCE",
    "SmokeStructuredClient",
    "create_smoke_project",
    "smoke_document_id",
]
