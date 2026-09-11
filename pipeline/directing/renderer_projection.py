"""Versioned renderer labels with complete canonical bindings outside the prompt."""

from __future__ import annotations

import json
import re
from copy import deepcopy

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import canonical, digest

POLICY = {
    "format": "ms.renderer_projection_policy/v1",
    "projection": "ms.named_renderer_bindings/v1",
    "compiled_format": "ms.compiled-video/3.0.0",
    "preserve_complete_semantic_content": True,
}
_BODY_KEYS = (
    "visual_input_mode",
    "visual_guidance",
    "creative_direction",
    "authored_intent",
    "dialogue_verbatim",
    "approved_look",
    "render_locks",
)
_COMPONENTS = {
    "age_": ("age", "band"),
    "state_": ("state", "name"),
    "mode_": ("mode", "name"),
    "subloc_": ("sublocation", "name"),
}


def validate_policy(value):
    if value != POLICY:
        raise DirectorInputError("Unknown or modified renderer projection policy")
    return deepcopy(POLICY)


def _label(value, identity):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value == identity
        or value != value.strip()
    ):
        raise DirectorInputError(
            "Renderer subject/component needs an explicit unambiguous source-owned label: "
            + identity
        )
    return value


def _derive(record):
    from pipeline.directing.video_compile import _catalog

    entities, variants = _catalog({"CATALOG": {"snapshot": record["catalog_snapshot"]}})
    sources = {row["object_id"]: row for row in record["authored_sources"]}
    if len(sources) != len(record["authored_sources"]):
        raise DirectorInputError(
            "Renderer source labels contain ambiguous canonical records"
        )
    aliases, by_identity, named_entities, variants_by_label = [], {}, {}, {}

    def subjects(rows):
        result = []
        for subject in rows:
            entity_id = subject["entity_id"]
            entity = entities.get(entity_id)
            if not entity or subject["display_name"] != entity["display_name"]:
                raise DirectorInputError(
                    "Renderer subject name differs from its canonical catalog"
                )
            name = _label(entity["display_name"], entity_id)
            if (
                name.casefold() in named_entities
                and named_entities[name.casefold()] != entity_id
            ):
                raise DirectorInputError(
                    "Different canonical subjects have ambiguous renderer names"
                )
            named_entities[name.casefold()] = entity_id
            for variant in subject["variants"] or [None]:
                variant_id = variant["variant_id"] if variant else None
                identity = (entity_id, variant_id)
                components, labels = [], {}
                if variant is not None:
                    found = variants.get(variant_id)
                    if (
                        not found
                        or found[0]["entity_id"] != entity_id
                        or variant["component_ids"] != found[1]["component_ids"]
                    ):
                        raise DirectorInputError(
                            "Renderer variant composition differs from its canonical catalog"
                        )
                    components = variant["component_ids"]
                    if entity_id not in components:
                        raise DirectorInputError(
                            "Renderer variant must retain its canonical owning subject"
                        )
                    for component in components:
                        if component == entity_id:
                            continue  # Owning subject is already named; its ID remains in the exact mapping.
                        spec = next(
                            (
                                value
                                for prefix, value in _COMPONENTS.items()
                                if component.startswith(prefix)
                            ),
                            None,
                        )
                        source = sources.get(component)
                        if (
                            not spec
                            or not source
                            or source.get("stale")
                            or not isinstance(source.get("fields"), dict)
                        ):
                            raise DirectorInputError(
                                "Renderer component label requires current canonical source: "
                                + component
                            )
                        kind, field = spec
                        label = _label(source["fields"].get(field), component)
                        if kind in labels:
                            raise DirectorInputError(
                                "Renderer variant contains ambiguous component kinds"
                            )
                        labels[kind] = label
                label_key = (entity_id, tuple(sorted(labels.items())))
                if (
                    label_key in variants_by_label
                    and variants_by_label[label_key] != variant_id
                ):
                    raise DirectorInputError(
                        "Distinct canonical variants require distinct source-owned renderer labels"
                    )
                variants_by_label[label_key] = variant_id
                if identity not in by_identity:
                    alias = "S" + str(len(aliases) + 1)
                    rendered = {"subject": alias, "name": name, **labels}
                    item = {
                        "alias": alias,
                        "entity_id": entity_id,
                        "variant_id": variant_id,
                        "component_ids": components,
                        "renderer_subject": rendered,
                    }
                    aliases.append(item)
                    by_identity[identity] = item
                result.append(deepcopy(by_identity[identity]["renderer_subject"]))
        return result

    projected = []
    for index, binding in enumerate(record["canonical_inputs"], 1):
        if binding["input_index"] != index:
            raise DirectorInputError("Renderer binding order changed")
        item = {
            key: deepcopy(binding[key])
            for key in ("input_index", "provider_input_path", "role", "reason")
        }
        if "provider_alias" in binding:
            item["provider_alias"] = binding["provider_alias"]
        item["subjects"] = subjects(binding["pictured_subjects"])
        if "board" in binding:
            item["board"] = {
                "annotation_mode": binding["board"]["annotation_mode"],
                "cells_in_reading_order": [
                    {
                        "cell": cell_index,
                        "bbox": deepcopy(cell["bbox"]),
                        "subjects": subjects(cell["pictured_subjects"]),
                    }
                    for cell_index, cell in enumerate(
                        binding["board"]["cells_in_reading_order"], 1
                    )
                ],
            }
        projected.append(item)
    return aliases, projected


def projection_prompt(record):
    from pipeline.directing.director_renderer_prompt import FORMAT, record_prompt
    if record.get('format') == FORMAT:
        return record_prompt(record)
    from pipeline.directing.video_compile import _json

    required = {
        "format",
        "policy",
        "provenance",
        "catalog_snapshot",
        "authored_sources",
        "canonical_inputs",
        "semantic_body",
        "aliases",
        "projected_inputs",
    }
    if set(record) != required or record["format"] != POLICY["projection"]:
        raise DirectorInputError("Unknown or incomplete renderer binding projection")
    validate_policy(record["policy"])
    provenance = record["provenance"]
    if (
        any(
            not isinstance(provenance.get(key), str)
            or not re.fullmatch(r"[0-9a-f]{64}", provenance[key])
            for key in (
                "director_input_digest",
                "decision_digest",
                "catalog_sha256",
                "authored_sources_sha256",
            )
        )
        or provenance["catalog_sha256"] != digest(record["catalog_snapshot"])
        or provenance["authored_sources_sha256"] != digest(record["authored_sources"])
        or len(provenance["reference_artifacts"]) != len(record["canonical_inputs"])
    ):
        raise DirectorInputError(
            "Renderer projection provenance differs from its exact source bindings"
        )
    if set(record["semantic_body"]) != set(_BODY_KEYS):
        raise DirectorInputError(
            "Renderer projection cannot drop a required semantic section"
        )
    aliases, inputs = _derive(record)
    if aliases != record["aliases"] or inputs != record["projected_inputs"]:
        raise DirectorInputError(
            "Renderer alias mapping differs from exact canonical bindings"
        )
    body = {key: deepcopy(record["semantic_body"][key]) for key in _BODY_KEYS}
    body["visual_inputs_in_order"] = inputs
    # Storage canonicalizes object keys. New-version provider text must not
    # depend on the in-memory insertion order before that cold round trip.
    # Arrays retain their authored/input order; every string stays exact.
    return _json(json.loads(canonical(body)))


def project_renderer_body(task, body, *, input_digest, decision_digest, references):
    validate_policy(task["EXECUTION"]["renderer_projection"])
    record = {
        "format": POLICY["projection"],
        "policy": deepcopy(POLICY),
        "provenance": {
            "director_input_digest": input_digest,
            "decision_digest": decision_digest,
            "catalog_reference": deepcopy(task["CATALOG"]["reference"]),
            "look_reference": deepcopy(task["LOOK"]["reference"]),
            "source_reference": deepcopy(task["STORY_SLICE"]["source_reference"]),
            "graph_reference": deepcopy(task["STORY_SLICE"]["graph_reference"]),
            "revision_stamp": deepcopy(task["CALL"]["context_manifest"]["revision"]),
            "catalog_sha256": digest(task["CATALOG"]["snapshot"]),
            "authored_sources_sha256": digest(task["STORY_SLICE"]["authored_sources"]),
            "reference_artifacts": [
                {
                    key: deepcopy(value)
                    for key, value in reference.items()
                    if key != "uri"
                }
                for reference in references
            ],
        },
        "catalog_snapshot": deepcopy(task["CATALOG"]["snapshot"]),
        "authored_sources": deepcopy(task["STORY_SLICE"]["authored_sources"]),
        "canonical_inputs": deepcopy(body["visual_inputs_in_order"]),
        "semantic_body": {key: deepcopy(body[key]) for key in _BODY_KEYS},
    }
    record["aliases"], record["projected_inputs"] = _derive(record)
    return record, projection_prompt(record)


def clip_authoring_constraints(config, reference, runtime):
    from pipeline.directing.video_compile import _json, renderer_envelope_floor
    from pipeline.directing.visual_capacity import renderer_constraints

    constraints = renderer_constraints(
        config,
        reference,
        runtime.get("spend_authorization") or runtime["budget_plan"],
        evidence_format="ms.visual_renderer_constraints/v2",
    )
    return {
        "format": "ms.clip_renderer_authoring_constraints/v1",
        "renderer_projection": deepcopy(POLICY),
        "executor_reference": reference,
        "profile_constraints": constraints,
        "coverage_sha256": digest(runtime["coverage_plan"]),
        "look_snapshots_sha256": digest(runtime["look_snapshots"]),
        "scene_bounds": [
            {
                "scene_id": scene,
                "look_snapshot_id": look["snapshot_id"],
                "minimum_envelope_characters": len(
                    _json(renderer_envelope_floor(look["values"]))
                ),
                "remaining_characters_upper_bounds": [
                    {
                        **profile,
                        "remaining": max(
                            0,
                            profile["maximum_characters"]
                            - len(_json(renderer_envelope_floor(look["values"]))),
                        ),
                    }
                    for profile in constraints["profiles"]
                ],
            }
            for scene, look in sorted(runtime["look_snapshots"].items())
        ],
        "complete_compiled_prompt_required": True,
        "frame_bindings_and_clip_content_excluded_from_bound": True,
    }
