"""Complete still-plan reference bounds; never remove an authored reference."""

from __future__ import annotations

from copy import deepcopy

from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest


def catalog_selections(catalog: dict, intent: dict) -> list[ImageSelection]:
    """The runtime's exact approved variant expansion, shared with preflight."""
    wanted = set(intent["eligible_variant_ids"])
    required = set(intent["required_variant_ids"])
    merged = {}
    for entry in catalog["entries"]:
        for variant in entry["variants"]:
            if variant["variant_id"] not in wanted:
                continue
            usable = [
                asset
                for asset in variant["assets"]
                if asset["approval"] == "approved"
                and asset["look_revision"] == catalog["look_revision"]
                and asset["role"] in {"identity", "state", "place", "look"}
            ]
            if variant["variant_id"] in required and (
                variant["availability"] != "ready" or not usable
            ):
                raise DirectorInputError(
                    "Required variant lacks current approved cloud reference: "
                    + variant["variant_id"]
                )
            for asset in usable:
                ref = asset["artifact"]
                row = merged.setdefault(
                    ref["artifact_id"], {"reference": ref, "ids": [], "roles": []}
                )
                if row["reference"] != ref:
                    raise DirectorInputError(
                        "Catalog maps one artifact identity to different bytes"
                    )
                row["ids"] = list(
                    dict.fromkeys(
                        [
                            *row["ids"],
                            entry["entity_id"],
                            variant["variant_id"],
                            *variant["component_ids"],
                        ]
                    )
                )
                row["roles"] = list(dict.fromkeys([*row["roles"], asset["role"]]))
    return [
        ImageSelection(
            deepcopy(row["reference"]), tuple(row["ids"]), tuple(row["roles"])
        )
        for row in merged.values()
    ]


#: The three attach regimes the frames lane can actually perform.
#:
#: ``v1`` — no rolling board: catalog + the immediately preceding accepted
#: still. ``v2`` — pre-#816 rolling board: every earlier accepted original in
#: the current scene is attached in full, plus the analysis board. ``v3`` —
#: the post-#816 Visual Chronicle: older originals are represented by labelled
#: board cells, so only one direct predecessor and one board are attached.
LINEAR_ATTACH = 'ms.coverage_observer_constraints/v1'
ROLLING_SCENE_ATTACH = 'ms.coverage_observer_constraints/v2'
CHRONICLE_ATTACH = 'ms.coverage_observer_constraints/v3'
ATTACH_FORMATS = (LINEAR_ATTACH, ROLLING_SCENE_ATTACH, CHRONICLE_ATTACH)

ROLLING_SCENE_HISTORY = {
    'all_prior_accepted_scene_originals': True,
    'analysis_board_when_scene_history_nonempty': 1,
    'global_predecessor_when_outside_current_scene': 1,
    'originals_are_never_replaced_by_board': True,
}
CHRONICLE_LINEAGE = {
    'accepted_predecessor_after_first_slot': 1,
    'analysis_board_when_lineage_nonempty': 1,
    'older_originals_are_board_cells_not_attachments': True,
    'board_never_replaces_the_direct_predecessor': True,
}


def coverage_attach_format(context: dict) -> str:
    """The attach arithmetic this exact run will perform, never a preference.

    ``prepare_rolling_frame_board`` builds a board whenever the run is
    automatic_clear *or* carries a Director contract version. Sequential
    ``automatic_clear`` must use Chronicle attach math even when the frozen
    contract version is absent: the pre-#816 rolling-scene charge attaches
    every accepted original and parks new projects mid-lane on
    authored_input_invalid. Charging that constant to sequential production
    falsely blocks long scenes at lane registration.
    """
    return CHRONICLE_ATTACH


def coverage_constraints(
    *,
    config: dict,
    executor_reference: dict,
    catalog: dict,
    catalog_reference: dict,
    plan: dict,
    attach_format: str = LINEAR_ATTACH,
) -> dict:
    if attach_format not in ATTACH_FORMATS:
        raise DirectorInputError('Coverage capacity requires an explicit known attach format')
    maximum = config["limits"]["images"]["max_images"]
    if type(maximum) is not int or maximum < 1:
        raise DirectorInputError("The exact frozen executor image limit is required")
    from pipeline.production.retry_policy import MAX_ATTEMPTS
    # Exceptional retry may attach one rejected still. This is not a user
    # repair-reserve allotment.
    retakes = MAX_ATTEMPTS > 1
    variants = []
    for entry in catalog["entries"]:
        for variant in entry["variants"]:
            selections = catalog_selections(
                catalog,
                {
                    "eligible_variant_ids": [variant["variant_id"]],
                    "required_variant_ids": [],
                },
            )
            variants.append(
                {
                    "variant_id": variant["variant_id"],
                    "availability": variant["availability"],
                    "approved_artifacts": [item.reference for item in selections],
                }
            )
    result = {
        "format": attach_format,
        "executor_reference": executor_reference,
        "executor_sha256": digest(config),
        "catalog_reference": catalog_reference,
        "catalog_sha256": digest(catalog),
        "authorization_sha256": digest(plan),
        "maximum_images": maximum,
        "catalog_variants": variants,
        "previous_accepted_after_first_slot": 1,
        "generated_still": 1,
        "latest_rejected_still_when_retakes_authorized": 1 if retakes else 0,
        "unknown_future_pixels_assumed_distinct": True,
        "optional_references_require_explicit_owner_selection": True,
    }
    if attach_format == ROLLING_SCENE_ATTACH:
        result['rolling_scene_history'] = dict(ROLLING_SCENE_HISTORY)
    elif attach_format == CHRONICLE_ATTACH:
        result['chronicle_lineage'] = dict(CHRONICLE_LINEAGE)
    return result


def coverage_capacity(coverage: dict, catalog: dict, constraints: dict) -> dict:
    attach_format = constraints.get("format")
    if attach_format not in ATTACH_FORMATS or constraints["catalog_sha256"] != digest(catalog):
        raise DirectorInputError(
            "Coverage capacity requires exact frozen catalog constraints"
        )
    known = {
        variant["variant_id"]
        for entry in catalog["entries"]
        for variant in entry["variants"]
    }
    frames, issues = [], []
    maximum = constraints["maximum_images"]
    for index, intent in enumerate(coverage["frame_intents"]):
        required, eligible = (
            set(intent["required_variant_ids"]),
            set(intent["eligible_variant_ids"]),
        )
        if not required <= eligible or not eligible <= known:
            raise DirectorInputError(
                "Coverage references must retain all required canonical variants"
            )
        selected = catalog_selections(catalog, intent)
        required_selected = catalog_selections(
            catalog, {**intent, "eligible_variant_ids": intent["required_variant_ids"]}
        )
        previous = constraints["previous_accepted_after_first_slot"] if index else 0
        board = 0
        if attach_format == CHRONICLE_ATTACH:
            if constraints.get('chronicle_lineage') != CHRONICLE_LINEAGE:
                raise DirectorInputError('Exact full Chronicle lineage capacity contract required')
            # Sequential frames attach two PDF page-image streams: the
            # reference catalog and the accepted-frames storyboard. Plate
            # count and scene length must not charge one image each.
            from pipeline.export_archives import STORYBOARD_PANELS_PER_PAGE
            def _pages(count: int) -> int:
                return (count + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE if count else 0
            previous = 0
            board = 0
            # The runtime survey contains all approved plates, not just
            # this intent's eligible subset.
            survey_ids = {asset['artifact']['artifact_id'] for entry in catalog['entries']
                for variant in entry['variants'] for asset in variant['assets']}
            plate_pages = _pages(len(survey_ids))
            storyboard_pages = _pages(index)
            initial = plate_pages + storyboard_pages + constraints["generated_still"]
            repair = initial + constraints["latest_rejected_still_when_retakes_authorized"]
        elif attach_format == ROLLING_SCENE_ATTACH:
            if constraints.get('rolling_scene_history') != ROLLING_SCENE_HISTORY:
                raise DirectorInputError('Exact full rolling scene capacity contract required')
            scene_count = sum(item['scene_id'] == intent['scene_id'] for item in coverage['frame_intents'][:index])
            previous = scene_count + int(index > 0 and coverage['frame_intents'][index-1]['scene_id'] != intent['scene_id'])
            board = int(scene_count > 0)
        if attach_format != CHRONICLE_ATTACH:
            initial = len(selected) + previous + board + constraints["generated_still"]
            repair = initial + constraints["latest_rejected_still_when_retakes_authorized"]
        row = {
            "frame_id": intent["frame_id"],
            "slot_index": index,
            "required_variant_ids": intent["required_variant_ids"],
            "eligible_variant_ids": intent["eligible_variant_ids"],
            "catalog_artifacts": [item.reference for item in selected],
            "required_catalog_artifacts": [
                item.reference for item in required_selected
            ],
            "initial_observation_images": initial,
            "repair_observation_images": repair,
            "maximum_images": maximum,
            "initial_fits": initial <= maximum,
            "repair_fits": repair <= maximum,
        }
        if attach_format != LINEAR_ATTACH:
            row.update(accepted_original_images=previous, rolling_analysis_board_images=board)
        frames.append(row)
        if repair > maximum:
            issues.append(
                {
                    "code": "COVERAGE_OBSERVER_CAPACITY",
                    "frame_id": intent["frame_id"],
                    "pointer": f"/frame_intents/{index}/eligible_variant_ids",
                    "message": f"Frame {intent['frame_id']} needs {initial} image slots initially and {repair} with authorized retake evidence; "
                    f"the complete observer limit is {maximum}. Ask the source owner to narrow optional eligible references while "
                    "preserving every required variant and story constraint. No reference was removed.",
                }
            )
    return {
        "format": "ms.coverage_observer_capacity/v1",
        "coverage_sha256": digest(coverage),
        "constraints_sha256": digest(constraints),
        "constraints": constraints,
        "frames": frames,
        "blocked": bool(issues),
        "issues": issues,
        "automatic_replan": False,
    }


async def frozen_coverage_capacity(read, context: dict) -> dict | None:
    """Read exact cloud inputs; this evidence never changes the selected IDs."""
    refs = context["refs"]
    if not all(refs.get(key) for key in ("coverage", "catalog", "executor_config")):
        return None
    coverage = await read(refs["coverage"], "intent")
    catalog = await read(refs["catalog"], "catalog")
    config = await read(refs["executor_config"], "manifest")
    constraints = coverage_constraints(
        config=config,
        executor_reference=refs["executor_config"],
        catalog=catalog,
        catalog_reference=refs["catalog"],
        plan=context["plan"],
        attach_format=coverage_attach_format(context),
    )
    return coverage_capacity(coverage, catalog, constraints)


async def check_runtime_coverage_capacity(runtime) -> None:
    evidence = await frozen_coverage_capacity(runtime.read, runtime.context)
    if evidence and evidence["blocked"]:
        raise DirectorInputError(
            "; ".join(issue["message"] for issue in evidence["issues"])
        )


def validate_optional_reference_revision(
    previous: dict, revised: dict, *, revision: str
) -> None:
    """The only authorized semantic change is an ordered optional-ID narrowing."""
    before, after = deepcopy(previous), deepcopy(revised)
    if after.get("coverage_revision") != revision or after.get(
        "parent_revision"
    ) != before.get("coverage_revision"):
        raise DirectorInputError(
            "Coverage repair requires its exact assigned revision and parent"
        )
    after["coverage_revision"], after["parent_revision"] = (
        before["coverage_revision"],
        before["parent_revision"],
    )
    if len(after["frame_intents"]) != len(before["frame_intents"]):
        raise DirectorInputError("Coverage repair cannot change authored frame slots")
    changed = False
    for old, new in zip(before["frame_intents"], after["frame_intents"], strict=True):
        eligible = new["eligible_variant_ids"]
        if not set(old["required_variant_ids"]) <= set(eligible) or eligible != [
            item for item in old["eligible_variant_ids"] if item in eligible
        ]:
            raise DirectorInputError(
                "Coverage repair may only narrow optional references in their original order"
            )
        changed |= old["eligible_variant_ids"] != eligible
        new["eligible_variant_ids"] = old["eligible_variant_ids"]
    if before != after or not changed:
        raise DirectorInputError(
            "Coverage repair must preserve every non-eligibility field and explicitly narrow optional references"
        )
