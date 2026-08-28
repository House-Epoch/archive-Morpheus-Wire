"""Frozen-graph hash stability: serialized graph-v5 checkpoints must keep verifying.

The fixture is a frozen phase-5 graph-v5 checkpoint (historically produced by
the retired deterministic testbed lane). The 'graph content hash' check reloads
a stored checkpoint, restamps it, and compares hashes — so ANY model change
that alters ``model_dump`` output for previously stored graphs (for example
adding a new defaulted field, which pydantic includes in dumps) shifts the hash
of every graph already on disk. That is why ``ProjectNode`` keeps a scalar
``scope`` and the full multi-scope list lives only in onboarding_config: a
measured ``scopes`` field with a default changed the restamped hash of exactly
this fixture.

What that costs in production: ``content_hash`` is provenance — recorded in
reports and plan evidence — but ``authoring_hash`` comes from the same dump and
gates spend-plan idempotency (``pipeline/ensemble/spend.py``
``_stage_authoring_hash``), so a drift invalidates already-approved plans and
forces re-approval.

**Re-stamping the fixture is the deliberate signal.** A model change that
shifts the hash is allowed; it just has to be a decision somebody made, and
updating this file is how that decision gets recorded. What is not allowed is
leaving the check red, because a red guard protects nothing.

It had gone red for exactly that reason: the assertion printed two
64-character hashes and nothing else, so there was no way to see WHAT had
drifted, and these fields accumulated unnoticed across several changes —

    beats[].atmosphere                          cast[].uploaded_base_identity
    frames[].atmosphere                         cast[].states[].user_uploaded_reference
    frames[].authored_camera.facing_view        props[].uploaded_base_identity
    frames[].authored_camera.facing_direction   props[].states[].user_uploaded_reference
    frames[].authored_camera.facing_description story.narratives[].title

    pre-drift content_hash:   4ec51565d7e7d084677d54bbd1de1f9f25e6622f55e3f91db37427996f45d581
    pre-drift authoring_hash: d2ba6ad44a6d7c9d2ba8e546043f3b63d20f1da92db8e76d1cc2b4d1f61467c8

:func:`describe_model_dump_drift` now names the paths, so the next change says
which field moved instead of only that something did.

Re-stamped since, deliberately:

    frames[].dialogue_ids

    pre-drift content_hash:   6c24698ac877b6ce804182f85d764abbfcce0e507bbf9ae111eb915d48fd75fa
    pre-drift authoring_hash: ae372327a760a0d62fe65c949ae47bf023356582a02a20bab396ac0da81ae164

Story Atom places every spoken line on the moment that speaks it — a comic
panel, a cut's shot — and builds the beat rollup from those. The wire read only
the rollup, so it knew what a beat said and not which picture said it, and the
page renderer put every line on the first panel. Binding the lines to the frame
is what a page needs to be drawn with its balloons where they were written, and
it cannot be carried anywhere else: the beat is the container above the moment,
which is the placement the dialogue contract calls unplaceable.

Re-stamped since, deliberately:

    injects

    pre-drift content_hash:   8b2640b4a25b489f122911e536eea6325ce421dcdca654aa3d77c8ad05f1bc84
    pre-drift authoring_hash: 8bd5b321231ccfe945f56a7e8c6d0a7fd523d900259ffc62cb13199c2942b3a0

Morpheus edits Story Atom's output by injection rather than in place, so an
agent edit survives a phase re-run instead of being overwritten by it. The
records live on the graph because the project directory is a hydrated cache
rebuilt from asset rows — anything outside the graph artifact is not
guaranteed to come back, and an edit layer that loses edits is worse than none.

``content_hash`` moves because the file genuinely gained a field.
``authoring_hash`` does NOT: ``stamp_content_hash`` pops ``injects`` before
computing it, because an override is not part of what Story Atom authored.
Letting it count would mean every agent edit invalidated an approved spend
plan and demanded re-approval for work the user had already authorized.

Re-stamped since, deliberately:

    frames[].sound_prompt
    frames[].sound_ambience
    frames[].motion_prompt

    pre-drift content_hash:   6ebc937aa0b6fd44c0a71f8d82ccf1df3062c0b487d416aca4fe8fb1f3766b4d
    pre-drift authoring_hash: 7c8c03f0ea20c2730917a50a83eaa4f81329b8cb3cb1384ce137feeeba64d469

Story Atom's wave-8 package writes three leaves per picture -- image_, sound_
and video_ -- and only image_ had somewhere to land. The other two were dropped
at translate, so the sound bed SA wrote for each picture and its per-picture
motion block never reached the graph at all.

These two are carried, not spent: MW has no sound lane yet, and the clip path
assembles timed prose from the wave-9 brief rather than sending SA's machine
grammar. So they are excluded from the authoring hash in ``stamp_content_hash``
-- folding them in would re-hash every graph already on disk and force
re-approval of spend the user had already authorized, for output that cannot
change. ``authoring_hash`` above is therefore UNCHANGED by this re-stamp; only
``content_hash`` moved. ``image_prompt`` stays inside the hash, because it is
what actually gets rendered.

Re-stamped since, deliberately:

    cast[].base_reference_artifact_id

    pre-drift content_hash:   f2b06cb47a1455322255462907803ac58ecacb3709b5a8c63619472c62381803
    pre-drift authoring_hash: 7c8c03f0ea20c2730917a50a83eaa4f81329b8cb3cb1384ce137feeeba64d469

The crowd base plate. A crowd has no states to hold a reference, so the render
stamps the plate on the cast node itself -- which put a *generated* path inside
``cast``. ``cast`` sits in the common block of every paid stage in
``_stage_authoring_hash``, so merely rendering references moved the frames and
clips hashes, and the authorization the user had already given stopped matching
at ``pipeline/ensemble/spend.py`` (``record["authoringHash"] ==
plan.authoring_hash``). They were sent back to re-approve spend for authored
content that had not changed -- the exact failure the ``injects`` note above
says must not happen.

Closed in both places that compute the hash: ``stamp_content_hash`` pops it off
each cast member, and ``_without_generated_media`` in ``spend.py`` lists it as
generated. ``authoring_hash`` is therefore UNCHANGED by this re-stamp -- it is
byte-identical to the pre-drift value recorded above, and that identity is the
proof the leak is closed rather than merely re-baselined. Only ``content_hash``
moves, because the file genuinely gained a field.

Re-stamped since, deliberately:

    frames[].reuse_of_frame_id
    frames[].reuse_same
    frames[].reuse_difference

    pre-drift content_hash:   f7663c51ca56db1e6b2f27c3be6d7bbeb8b1a29d2a1bfd443da2ea4fb58c984b
    pre-drift authoring_hash: 7c8c03f0ea20c2730917a50a83eaa4f81329b8cb3cb1384ce137feeeba64d469

Story Atom authors continuity reuse explicitly: the prior picture identity,
the similarity percentage, and the precise delta are provider-facing creative
instructions. Unlike generated artifact paths, changing these fields can
change the paid output, so they intentionally remain inside the authoring hash.
Existing spend authorization must be refreshed when this authored direction
changes. Re-stamping records that schema migration and restores the frozen
checkpoint guard for subsequent accidental drift.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pipeline.graph.v5.models import NarrativeGraphV5, ProjectNode, stamp_content_hash

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"


def describe_model_dump_drift(stored: Any, current: Any, path: str = "") -> list[str]:
    """Field-level differences between a stored payload and today's dump.

    List entries collapse to one report per path: a field added to a model
    shows up on every element, and thirty identical lines say no more than one.
    """
    out: list[str] = []
    if isinstance(stored, dict) and isinstance(current, dict):
        for key in sorted(set(stored) | set(current)):
            here = f"{path}.{key}" if path else key
            if key not in stored:
                out.append(f"ADDED   {here} = {json.dumps(current[key])[:80]}")
            elif key not in current:
                out.append(f"REMOVED {here}")
            else:
                out.extend(describe_model_dump_drift(stored[key], current[key], here))
    elif isinstance(stored, list) and isinstance(current, list):
        if len(stored) != len(current):
            out.append(f"LENGTH  {path}: {len(stored)} -> {len(current)}")
        for item_stored, item_current in zip(stored, current):
            out.extend(describe_model_dump_drift(item_stored, item_current, f"{path}[]"))
    elif stored != current:
        out.append(f"CHANGED {path}: {json.dumps(stored)[:60]} -> {json.dumps(current)[:60]}")
    return list(dict.fromkeys(out))


# encoding='utf-8' on BOTH ends is load-bearing, not decoration. The test reads
# the fixture as utf-8; on a platform whose default codec is not utf-8 (any
# Windows checkout) a re-stamp without it rewrites every non-ASCII character as
# different bytes, so the hash the fixture stores is not the hash the test
# computes and the guard stays red for a reason that has nothing to do with the
# model change being re-stamped.
_RESTAMP_HINT = (
    "python -c \"import json,pathlib;"
    "from pipeline.graph.v5.models import NarrativeGraphV5,stamp_content_hash;"
    "p=pathlib.Path('tests/fixtures/graph_v5/smoke_project_graph.v5.json');"
    "g=stamp_content_hash(NarrativeGraphV5.model_validate_json(p.read_text(encoding='utf-8')));"
    "p.write_text(json.dumps(json.loads(g.model_dump_json()),indent=2,ensure_ascii=False)+chr(10),encoding='utf-8')\""
)


def test_frozen_smoke_graph_loads_and_content_hash_verifies_after_restamp() -> None:
    raw = FIXTURE.read_text(encoding="utf-8")
    graph = NarrativeGraphV5.model_validate_json(raw)

    restamped = stamp_content_hash(graph)

    assert graph.content_hash, "fixture must carry a stored content hash"

    drift = describe_model_dump_drift(
        json.loads(raw), json.loads(restamped.model_dump_json())
    )
    assert restamped.content_hash == graph.content_hash, (
        "The models no longer dump previously stored graphs byte-for-byte, so every "
        "graph on disk now hashes differently than when it was saved — which "
        "invalidates approved spend plans (spend.py _stage_authoring_hash).\n\n"
        "If the model change is intended, re-stamp the fixture and record why in "
        "this module's docstring:\n  " + _RESTAMP_HINT + "\n\n"
        "What drifted:\n  "
        + "\n  ".join(drift or ["(nothing in the dump — check content_hash_payload)"])
    )
    assert restamped.authoring_hash == graph.authoring_hash


def test_restamping_is_idempotent() -> None:
    # A second stamp over the first must not move the hash. If it does, the
    # hashed payload includes something the stamp itself writes, and then no
    # stored graph could ever verify — the failure mode the check above would
    # report as permanent drift with nothing to point at.
    graph = NarrativeGraphV5.model_validate_json(FIXTURE.read_text(encoding="utf-8"))

    once = stamp_content_hash(graph)
    twice = stamp_content_hash(once)

    assert twice.content_hash == once.content_hash
    assert twice.authoring_hash == once.authoring_hash


def test_drift_reporter_names_the_field_that_moved() -> None:
    # The reporter is what makes a future failure actionable, so it is covered
    # rather than trusted.
    assert describe_model_dump_drift({"a": 1}, {"a": 1}) == []
    assert describe_model_dump_drift({}, {"atmosphere": ""}) == ['ADDED   atmosphere = ""']
    assert describe_model_dump_drift({"gone": 1}, {}) == ["REMOVED gone"]
    assert describe_model_dump_drift({"n": 1}, {"n": 2}) == ["CHANGED n: 1 -> 2"]
    # One report per path, not one per list element.
    assert describe_model_dump_drift(
        {"beats": [{}, {}, {}]}, {"beats": [{"atmosphere": ""}] * 3}
    ) == ['ADDED   beats[].atmosphere = ""']
    assert describe_model_dump_drift({"beats": []}, {"beats": [{}]}) == [
        "LENGTH  beats: 0 -> 1"
    ]


def test_project_node_keeps_scalar_scope_only() -> None:
    # Decision record (Tranche 2): the multi-scope list is execution-time
    # config, not graph schema. Growing the model instead requires a real
    # migration that keeps the fixture test above green.
    assert "scope" in ProjectNode.model_fields
    assert "scopes" not in ProjectNode.model_fields
