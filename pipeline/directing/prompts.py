"""Exact versioned director assembly; no hidden instruction suffixes."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from pipeline.directing.frame_prompt_contract import (
    FRAME_PROMPT_RELEASE, FRAME_PROMPT_SCHEMA_ID, FramePromptContractError,
    authored_frame_prompt_enabled,
)

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs/02-redesign/ms-handoff"
RELEASE = "ms.directors/1.1.0"
LEGACY_RELEASE = "ms.directors/1.0.0"
VIDEO_RELEASE = "ms.video-tools/2.0.0"
SEMANTICS_RELEASE = "ms.director-semantics/2.0.1"
SEMANTICS_RELEASES = frozenset({"ms.director-semantics/2.0.0", SEMANTICS_RELEASE})
SEMANTICS_SPEC = ROOT / "agent_prompts/releases/ms.director-semantics-2.0.1"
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
        return ROOT / relative
    return SPEC / relative


def verify_release(prompt_release: str = RELEASE) -> dict:
    if prompt_release == FRAME_PROMPT_RELEASE:
        spec = ROOT / ("agent_prompts/releases/" + prompt_release.replace("/", "-"))
        release = json.loads((spec / "release.json").read_text(encoding="utf-8"))
        if (release.get("release") != FRAME_PROMPT_RELEASE
                or release.get("roles") != ["image_director"]
                or not isinstance(release.get("files"), list)
                or len(release["files"]) != 2
                or {entry.get("path") for entry in release["files"]} != {"shared.md", "frame.md"}):
            raise DirectorInputError("Invalid authored-frame release manifest")
        for entry in release["files"]:
            content = (spec / entry["path"]).read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha256(content).hexdigest() != entry.get("sha256"):
                raise DirectorInputError("Authored-frame prompt release drift")
        return release
    if prompt_release in SEMANTICS_RELEASES:
        spec = ROOT / ('agent_prompts/releases/' + prompt_release.replace('/', '-'))
        release = json.loads((spec / 'release.json').read_text(encoding='utf-8'))
        if release['release'] != prompt_release:
            raise DirectorInputError('Unexpected semantics prompt release')
        for entry in release['files']:
            path = (spec / entry['path']).resolve()
            if not path.is_relative_to(spec.resolve()):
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
    if prompt_release not in {RELEASE, LEGACY_RELEASE}:
        raise DirectorInputError("Unknown director prompt release")
    manifest = (
        "director-prompt-release.json"
        if prompt_release == RELEASE
        else "director-prompt-release-1.0.0.json"
    )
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
    if (
        call.get("agent_role") != role
        or role == "image_director"
        and prompt_release not in {RELEASE, LEGACY_RELEASE, FRAME_PROMPT_RELEASE, *SEMANTICS_RELEASES}
    ):
        raise DirectorInputError("CALL release/role mismatch")
    try:
        authored_frame_prompt_enabled(call)
    except FramePromptContractError as exc:
        raise DirectorInputError(str(exc)) from exc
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
    if prompt_release in SEMANTICS_RELEASES or prompt_release == FRAME_PROMPT_RELEASE:
        from pipeline.directing.contract_version import DIRECTOR_V2, require_same_version
        if require_same_version(call, task[target]['intent']) != DIRECTOR_V2:
            raise DirectorInputError('New prompt requires explicit frozen v2 authority')
        from pipeline.directing.reference_bindings import validate_candidates
        validate_candidates(call)
        spec = ROOT / ('agent_prompts/releases/' + prompt_release.replace('/', '-'))
        paths = [spec / 'shared.md', spec / ('frame.md' if role == 'image_director' else 'video.md')]
        if not isinstance(task['EXECUTION'].get('director_response_schema'), dict):
            raise DirectorInputError('New Director prompt requires its exact versioned response schema')
        if (prompt_release == FRAME_PROMPT_RELEASE
                and task['EXECUTION']['director_response_schema'].get('$id') != FRAME_PROMPT_SCHEMA_ID):
            raise DirectorInputError('Authored-frame request requires the extended response schema')
    instruction = "\n\n".join(path.read_text(encoding="utf-8") for path in paths)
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
