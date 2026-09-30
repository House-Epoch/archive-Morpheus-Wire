"""Exact versioned director assembly; no hidden instruction suffixes."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "agent_prompts/runtime-ms-handoff"
RELEASE = "ms.directors/1.2.0"
PREVIOUS_RELEASE = "ms.directors/1.1.0"
LEGACY_RELEASE = "ms.directors/1.0.0"
VIDEO_RELEASE = "ms.video-tools/2.0.0"
SEMANTICS_RELEASE = "ms.director-semantics/2.0.4"
PREVIOUS_SEMANTICS_RELEASE = "ms.director-semantics/2.0.3"
LEGACY_SEMANTICS_RELEASE = "ms.director-semantics/2.0.2"
SEMANTICS_RELEASES = frozenset({SEMANTICS_RELEASE, PREVIOUS_SEMANTICS_RELEASE,
    LEGACY_SEMANTICS_RELEASE})
FRAME_TURN_RELEASE = 'morpheus.frame-director-turn/2'
LEGACY_FRAME_TURN_RELEASE = 'morpheus.frame-director-turn/1'
SEMANTICS_SPEC = ROOT / "agent_prompts/releases/ms.director-semantics-2.0.4"
PREVIOUS_SEMANTICS_SPEC = ROOT / "agent_prompts/releases/ms.director-semantics-2.0.3"
LEGACY_SEMANTICS_SPEC = ROOT / "agent_prompts/releases/ms.director-semantics-2.0.2"
VIDEO_SPEC = SPEC / "amendments/video-tools-v2"
LEGACY_FRAME_ROOT = ROOT / "agent_prompts/releases/ms.directors-1.0.0/frame_director_agent"
AGENTS = {"image_director": "frame_director_agent", "video_director": "video_director_agent"}
COMMON_SECTIONS = {"CALL", "PROJECT", "STORY_SLICE", "CATALOG", "LOOK", "CONTINUITY", "MEDIA", "BOARDS", "EXECUTION", "USER_NOTES"}


class DirectorInputError(ValueError):
    pass


def release_path(relative: str, prompt_release: str = RELEASE) -> Path:
    if relative == "contracts/handoff-v1.schema.json":
        return ROOT / "vendors/story_atom/storyatom/contracts/handoff-v1.schema.json"
    if relative.startswith("agent_prompts/"):
        if (
            prompt_release == LEGACY_RELEASE
            and relative.startswith("agent_prompts/agents/frame_director_agent/")
        ):
            return LEGACY_FRAME_ROOT / Path(relative).name
        if (prompt_release in {LEGACY_RELEASE, PREVIOUS_RELEASE}
                and relative == "agent_prompts/agents/video_director_agent/3_thinking.md"):
            return ROOT / "agent_prompts/releases/ms.directors-1.1.0/video_director_agent/3_thinking.md"
        return ROOT / relative
    return SPEC / relative


def verify_release(prompt_release: str = RELEASE) -> dict:
    if prompt_release in {FRAME_TURN_RELEASE, LEGACY_FRAME_TURN_RELEASE}:
        root = ROOT / 'agent_prompts/releases' / (
            'ms.frame-director-turn-2.0.0' if prompt_release == FRAME_TURN_RELEASE
            else 'ms.frame-director-turn-1.0.0')
        release = json.loads((root / 'release.json').read_text(encoding='utf-8'))
        if release.get('release') != prompt_release:
            raise DirectorInputError('Unexpected Morpheus Frame Director turn release')
        expected_leaves = (['1_role.md', '3_thinking.md', '2_emit.md']
                           if prompt_release == FRAME_TURN_RELEASE else ['frame.md'])
        if [entry.get('path') for entry in release.get('files', [])] != expected_leaves:
            raise DirectorInputError('Frame Director turn release leaves differ from assembly')
        for entry in release.get('files', []):
            path = (root / entry['path']).resolve()
            if not path.is_relative_to(root.resolve()):
                raise DirectorInputError('Invalid Frame Director turn release leaf')
            content = path.read_bytes().replace(b'\r\n', b'\n')
            if hashlib.sha256(content).hexdigest() != entry['sha256']:
                raise DirectorInputError('Frame Director turn prompt release drift')
        return release
    if prompt_release in SEMANTICS_RELEASES:
        root = {SEMANTICS_RELEASE: SEMANTICS_SPEC,
            PREVIOUS_SEMANTICS_RELEASE: PREVIOUS_SEMANTICS_SPEC,
            LEGACY_SEMANTICS_RELEASE: LEGACY_SEMANTICS_SPEC}[prompt_release]
        release = json.loads((root / 'release.json').read_text(encoding='utf-8'))
        if release['release'] != prompt_release:
            raise DirectorInputError('Unexpected semantics prompt release')
        for entry in release['files']:
            path = (root / entry['path']).resolve()
            if not path.is_relative_to(root.resolve()):
                raise DirectorInputError('Invalid semantics release leaf')
            if hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest() != entry['sha256']:
                raise DirectorInputError('Director semantics prompt release drift')
        return release
    if prompt_release == VIDEO_RELEASE:
        release = json.loads((VIDEO_SPEC / "release.json").read_text(encoding="utf-8"))
        if release["release"] != VIDEO_RELEASE:
            raise DirectorInputError("Unexpected video prompt release")
        for entry in release["files"]:
            path = (VIDEO_SPEC / entry["path"]).resolve()
            if not path.is_relative_to(VIDEO_SPEC.resolve()):
                raise DirectorInputError("Invalid release leaf path")
            content = path.read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha256(content).hexdigest() != entry["sha256"]:
                raise DirectorInputError("Video director release drift: " + entry["path"])
        return release
    if prompt_release not in {RELEASE, PREVIOUS_RELEASE, LEGACY_RELEASE}:
        raise DirectorInputError("Unknown director prompt release")
    manifest = {
        RELEASE: "director-prompt-release.json",
        PREVIOUS_RELEASE: "director-prompt-release-1.1.0.json",
        LEGACY_RELEASE: "director-prompt-release-1.0.0.json",
    }[prompt_release]
    release = json.loads((SPEC / "contracts" / manifest).read_text(encoding="utf-8"))
    if release["prompt_release"] != prompt_release:
        raise DirectorInputError("Unexpected director prompt release")
    for entry in release["files"]:
        content = release_path(entry["path"], prompt_release).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(content).hexdigest() != entry["sha256"]:
            raise DirectorInputError("Director release drift: " + entry["path"])
    return release


@dataclass(frozen=True)
class AssembledDirector:
    instruction: str
    task_json: str
    prompt_release: str
    instruction_sha256: str
    task_sha256: str


def assemble(role: str, task: dict) -> AssembledDirector:
    if role not in AGENTS:
        raise DirectorInputError("Unknown director role")
    target = "TARGET_FRAME" if role == "image_director" else "TARGET_CLIP"
    if set(task) != COMMON_SECTIONS | {target}:
        raise DirectorInputError("Task must supply the exact director input sections")
    call = task["CALL"]
    prompt_release = call.get("prompt_release")
    verify_release(prompt_release)
    from pipeline.directing.director_moments import FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT
    frame_turn_contract = call.get('frame_turn_contract')
    frame_turn = role == 'image_director' and frame_turn_contract in {
        FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT}
    if prompt_release in {FRAME_TURN_RELEASE, LEGACY_FRAME_TURN_RELEASE} and not frame_turn:
        raise DirectorInputError('Frame Director turn release requires its Morpheus runtime contract')
    if (
        call.get("agent_role") != role
        or role == "image_director"
        and prompt_release not in {RELEASE, LEGACY_RELEASE, *SEMANTICS_RELEASES,
                                   FRAME_TURN_RELEASE, LEGACY_FRAME_TURN_RELEASE}
    ):
        raise DirectorInputError("CALL release/role mismatch")
    if call.get("execution_mode") not in ("production", "evaluation"):
        raise DirectorInputError("Explicit execution mode required")
    if not call.get("decision_id") or not isinstance(call.get("reference_binding_ids"), list):
        raise DirectorInputError("Scheduler decision and binding IDs required")
    if not isinstance(call.get("context_manifest"), dict):
        raise DirectorInputError("Pinned context manifest required")
    bindings = call["reference_binding_ids"]
    if len(bindings) != len(set(bindings)):
        raise DirectorInputError("Duplicate scheduler binding IDs")
    options = task["EXECUTION"].get("operation_options", [])
    if prompt_release == VIDEO_RELEASE or prompt_release in SEMANTICS_RELEASES and role == "video_director":
        identities = [(option.get("route_id"), option.get("request_profile_id")) for option in options]
        if any(not all(isinstance(value, str) and value for value in identity) for identity in identities):
            raise DirectorInputError("Video route/profile identities required")
        if len(identities) != len(set(identities)):
            raise DirectorInputError("Ambiguous video route/profile identity")
    else:
        operations = [option["capability"]["operation"] for option in options]
        if len(operations) != len(set(operations)):
            raise DirectorInputError("Ambiguous routes: at most one capability per operation")
    agent = AGENTS[role]
    leaves = ["1_role", "3_thinking", "2_emit"]
    if role == "image_director" and prompt_release == RELEASE:
        leaves.append("4_renderer_prompt")
    paths = [
        release_path("prompts/SHARED-CONTRACT.md", prompt_release),
        *(
            release_path(
                f"agent_prompts/agents/{agent}/{leaf}.md",
                prompt_release,
            )
            for leaf in leaves
        ),
    ]
    if prompt_release == VIDEO_RELEASE:
        paths = [
            VIDEO_SPEC / "SHARED-CONTRACT.md",
            *(
                VIDEO_SPEC / f"agent_prompts/agents/{agent}/{leaf}.md"
                for leaf in ("1_role", "3_thinking", "2_emit")
            ),
        ]
    if prompt_release in SEMANTICS_RELEASES:
        from pipeline.directing.contract_version import DIRECTOR_V2, require_same_version
        if require_same_version(call, task[target]['intent']) != DIRECTOR_V2:
            raise DirectorInputError('New prompt requires explicit frozen v2 authority')
        from pipeline.directing.reference_bindings import validate_candidates
        validate_candidates(call)
        root = {SEMANTICS_RELEASE: SEMANTICS_SPEC,
            PREVIOUS_SEMANTICS_RELEASE: PREVIOUS_SEMANTICS_SPEC,
            LEGACY_SEMANTICS_RELEASE: LEGACY_SEMANTICS_SPEC}[prompt_release]
        paths = [root / 'shared.md', root / ('frame.md' if role == 'image_director' else 'video.md'),
                 root / 'emit.md']
    elif frame_turn:
        expected_release = (FRAME_TURN_RELEASE if frame_turn_contract == FRAME_TURN_CONTRACT
                            else LEGACY_FRAME_TURN_RELEASE)
        if prompt_release != expected_release or task[target].get('contract') != frame_turn_contract:
            raise DirectorInputError('Frame Director turn contract and prompt release differ')
        from pipeline.directing.director_moments import FRAME_TURN_SCHEMA, LEGACY_FRAME_TURN_SCHEMA
        expected_schema = (FRAME_TURN_SCHEMA if frame_turn_contract == FRAME_TURN_CONTRACT
                           else LEGACY_FRAME_TURN_SCHEMA)
        if task['EXECUTION'].get('director_response_schema') != expected_schema:
            raise DirectorInputError('Frame Director turn requires its exact versioned response schema')
        root = ROOT / 'agent_prompts/releases' / (
            'ms.frame-director-turn-2.0.0' if prompt_release == FRAME_TURN_RELEASE
            else 'ms.frame-director-turn-1.0.0')
        paths = ([root / leaf for leaf in ('1_role.md', '3_thinking.md', '2_emit.md')]
                 if prompt_release == FRAME_TURN_RELEASE else [root / 'frame.md'])
    instruction = "\n\n".join(path.read_text(encoding="utf-8") for path in paths)
    from pipeline.directing.direction_content import content_policy
    if content_policy(task):
        content = task['EXECUTION'].get('direction_content')
        if not isinstance(content, dict) or not isinstance(content.get('instruction'), str):
            raise DirectorInputError('Director content policy requires its frozen prepared contract')
        instruction += "\n\n" + content['instruction']
    if role == "video_director" and prompt_release not in SEMANTICS_RELEASES:
        from pipeline.directing.director_renderer_prompt import instruction_for
        instruction += instruction_for(task)
    task_json = json.dumps(task, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return AssembledDirector(
        instruction,
        task_json,
        prompt_release,
        hashlib.sha256(instruction.encode()).hexdigest(),
        hashlib.sha256(task_json.encode()).hexdigest(),
    )
