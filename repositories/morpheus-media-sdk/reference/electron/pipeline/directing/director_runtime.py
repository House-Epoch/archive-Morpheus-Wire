"""Execute the skill's full director doctrine through the selected local CLI.

The skill emit tables own structure. Pinned story, references and revisions own
identity; model decisions own cinematic direction. Invalid decisions never render.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator, ValidationError

from pipeline.directing.media_revision import digest, file_digest, project_path, read_json, write_json

SKILLS = Path(__file__).resolve().parents[2] / "skills"
PACKS = {"image_director": ("frame_director", "frame_director_agent"),
         "video_director": ("video_director", "video_director_agent")}

# What the directors check every render against: the Director Board spec's six tests, and a clip's
# fidelity to its board. The observed end state carries into the next board or clip.
BOARD_CHECKS = ("story_continuity", "spatial_consistency", "character_consistency", "camera_consistency",
                "environmental_consistency", "instruction_completeness")
CLIP_CHECKS = ("follows_board", "character_consistency", "spoken_lines_present", "no_text_or_board_visible")


def doctrine(role: str) -> str:
    skill, agent = PACKS[role]
    pack = SKILLS / skill / "prompts" / agent
    names = ("1_role.md", "3_thinking.md", "2_emit.md")
    if role == "image_director":
        names += ("4_renderer_prompt.md",)
    texts = [(pack / name).read_text(encoding="utf-8") for name in names]
    extra = "director_board_spec.md" if role == "image_director" else "chatwrite_reference.md"
    return "\n\n".join([*texts, (SKILLS / skill / extra).read_text(encoding="utf-8")])


def doctrine_revision(role: str) -> str:
    return digest(doctrine(role))


def _field_schema(description: str) -> dict[str, Any]:
    text = description.strip()
    if text.startswith("exactly "):
        return {"const": text.removeprefix("exactly ").strip('"`')}
    if text.startswith("one of:"):
        return {"enum": re.findall(r"`([^`]+)`", text)}
    if text.startswith("array of "):
        child = text.removeprefix("array of ").split(";", 1)[0]
        # String-array patterns belong to items, not to the array itself.
        parts = text.split("; ")
        pattern = next((p for p in parts if p.startswith("pattern ")), "")
        item = _field_schema(child + ("; " + pattern if child == "string" and pattern else ""))
        value: dict[str, Any] = {"type": "array", "items": item}
        minimum = re.search(r"minimum (\d+) items", text)
        if minimum:
            value["minItems"] = int(minimum[1])
        if "unique values" in text:
            value["uniqueItems"] = True
        return value
    nullable = "or null" in text or "null otherwise" in text
    if text.startswith("string"):
        value = {"type": "string"}
        pattern = re.search(r"pattern `([^`]+)`", text)
        length = re.search(r"minimum length (\d+)", text)
        if pattern:
            value["pattern"] = pattern[1]
        if length:
            value["minLength"] = int(length[1])
    elif text.startswith("integer"):
        value = {"type": "integer"}
        minimum = re.search(r"minimum (\d+)", text)
        if minimum:
            value["minimum"] = int(minimum[1])
    else:
        target = text.split()[0]
        if not re.fullmatch(r"[A-Z][A-Za-z]+", target):
            raise ValueError(f"Unsupported director contract type: {text}")
        value = {"$ref": f"#/$defs/{target}"}
    return {"anyOf": [value, {"type": "null"}]} if nullable else value


def emit_schema(role: str) -> dict[str, Any]:
    """Compile the exact field contract tables instead of maintaining a second schema."""
    skill, agent = PACKS[role]
    text = (SKILLS / skill / "prompts" / agent / "2_emit.md").read_text(encoding="utf-8")
    definitions: dict[str, Any] = {}
    for name, section in re.findall(r"### ([A-Za-z]+)\n(.*?)(?=\n### |\n## |\Z)", text, re.S):
        fields = {field: _field_schema(description) for field, description in
                  re.findall(r"^\| `([^`]+)` \| (.*?) \|\s*$", section, re.M)}
        if fields:
            definitions[name] = {"type": "object", "properties": fields,
                                 "required": list(fields), "additionalProperties": False}
    if "AgentEnvelope" not in definitions:
        raise ValueError("The director skill has no usable emit contract.")
    if role == "image_director":
        # The bundled release-1.1 amendment extends the older emit table.
        amendment = (SKILLS / skill / "prompts" / agent / "4_renderer_prompt.md").read_text(encoding="utf-8")
        if "| `renderer_prompt` |" not in amendment:
            raise ValueError("The renderer-prompt amendment is missing its required contract.")
        definition = definitions["FrameDirection"]
        definition["properties"]["renderer_prompt"] = {"type": ["string", "null"], "minLength": 1}
        definition["required"].append("renderer_prompt")
    return {"$ref": "#/$defs/AgentEnvelope", "$defs": definitions,
            "allOf": [{"if": {"properties": {"status": {"const": "ready"}}},
                       "then": {"properties": {"result": {"type": "object"},
                                               "missing_ids": {"maxItems": 0}, "errors": {"maxItems": 0}}},
                       "else": {"properties": {"result": {"type": "null"}}}}]}


def json_objects(text: str) -> list[dict[str, Any]]:
    """Every complete top-level JSON object in a reply, in order (prose and fences between them skipped)."""
    decoder = json.JSONDecoder(strict=False)
    found: list[dict[str, Any]] = []
    index = text.find("{")
    while index != -1:
        try:
            value, end = decoder.raw_decode(text, index)
        except ValueError:
            index = text.find("{", index + 1)
            continue
        if isinstance(value, dict):
            found.append(value)
        index = text.find("{", end)
    return found


# Locked bookkeeping the program owns: eight copies of a 64-character revision hash, the intent and look
# digests, and the fixed empty predecessor fields. A model cannot be trusted to copy them character for
# character, and their staleness is already caught by ``context_id``; they are restored from the pinned
# task. The task's identity (decision, frame, context manifest) must still come back exactly.
RUNTIME_OWNED_LOCKS = frozenset({"schema_version", "revision", "intent_sha256", "look_snapshot_id", "operation",
                                 "base_artifact_id", "observed_artifact_ids"})


def validate_decision(role: str, envelope: Any, task: dict[str, Any]) -> dict[str, Any]:
    if isinstance(envelope, dict) and isinstance(envelope.get("result"), dict):
        for key in RUNTIME_OWNED_LOCKS & set(task["locked"]):
            envelope["result"][key] = copy.deepcopy(task["locked"][key])
    Draft202012Validator(emit_schema(role)).validate(envelope)
    if envelope["context_id"] != task["context_id"]:
        raise ValueError("Director returned a stale context identity.")
    if envelope["status"] != "ready":
        raise ValueError(f"Director {envelope['status']}: {envelope['decision_summary']}")
    result = envelope["result"]
    for key, value in task["locked"].items():
        if result.get(key) != value:
            raise ValueError(f"Director changed locked {key}.")
    if result["decision_summary"] != envelope["decision_summary"]:
        raise ValueError("Director decision summaries disagree.")
    library = {item["binding_id"]: item for item in task["reference_library"]}
    used = set()
    for reference in result["references"]:
        candidate = library.get(reference["binding_id"])
        if not candidate or reference["binding_id"] in used:
            raise ValueError("Director returned an unknown or repeated reference binding.")
        used.add(reference["binding_id"])
        if any(reference[k] != candidate[k] for k in ("artifact_id", "variant_id", "role")):
            raise ValueError("Director changed a reference's identity, variant or role.")
    if role == "image_director":
        if not isinstance(result["renderer_prompt"], str) or not result["renderer_prompt"].strip():
            raise ValueError("Generate requires an authored renderer prompt.")
        if result["shot"]["action"] != task["base_shot"]["action"]:
            raise ValueError("Director rewrote the authored action.")
        if not set(result["visible_variant_ids"]).issubset(task["allowed_variant_ids"]):
            raise ValueError("Director introduced an unauthored or future visible variant.")
        if result["base_artifact_id"] is not None or result["observed_artifact_ids"]:
            raise ValueError("No accepted predecessor was supplied for this board cell.")
    elif [r["binding_id"] for r in result["references"]] != list(library):
        raise ValueError("The board-led clip must retain its ordered reference bindings.")
    return result


def reference_library(root: Path, paths: list[str]) -> list[dict[str, Any]]:
    library = []
    for index, relative in enumerate(paths, 1):
        path = project_path(root, relative)
        stem = path.stem
        sheet = "ingredients" in path.parts
        role = ("identity" if sheet and stem.startswith("cast_") else "place" if sheet
                else "storyboard" if "director_boards" in path.parts else "look" if "style" in path.parts
                else "state" if stem.startswith(("state_", "age_", "mode_"))
                else "identity" if "cast" in path.parts else "place")
        library.append({"binding_id": f"ref_{index:02d}", "provider_index": index,
                        "artifact_id": "asset_" + digest([relative, file_digest(path)]),
                        "variant_id": stem if not sheet and stem.startswith(("cast_", "state_", "age_", "mode_", "loc_", "subloc_", "prop_")) else None,
                        "role": role, "path": relative})
    return library


def _record_call(root: Path, entry: dict[str, Any]) -> None:
    """One JSON line per director call in <project>/telemetry/director_runtime_calls.jsonl; never raises."""
    try:
        folder = Path(root) / "telemetry"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "director_runtime_calls.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


class LocalDirector:
    """A read-only reasoning call, with the same subscription selection as authoring."""

    def __init__(self, root: Path, call: Callable[..., Any] | None = None):
        self.root = Path(root).resolve()
        self.call = call or self._run

    def _run(self, *, prompt: str, images: list[str], request_id: str) -> dict[str, Any]:
        from core.local_workspace_registry import DEFAULT_DATABASE, get_global_model_config
        from pipeline.llm.director_chat import PROVIDERS, provider_command, resolve_effort, run_cli

        selection = get_global_model_config(Path(os.getenv("MORPHEUS_LOCAL_WORKSPACE_DB") or DEFAULT_DATABASE))
        if not selection:
            raise ValueError("Choose a local CLI model in Local Providers before directing media.")
        provider = PROVIDERS.get(selection["providerId"])
        if not provider:
            raise ValueError("The selected local CLI is unavailable for media direction.")
        binary = provider.adapter().locate_binary()
        if not binary:
            raise ValueError(f"{provider.label} is not installed.")
        request = project_path(self.root, f"work/director_calls/{request_id}.request.md")
        request.parent.mkdir(parents=True, exist_ok=True)
        request.write_text(prompt, encoding="utf-8")
        # Stdin providers receive all doctrine verbatim. Argv providers read the
        # same complete request file, avoiding Windows command-length truncation.
        launch = prompt if provider.stdin_prompt else (
            f"Read the complete request in {request.relative_to(self.root).as_posix()} and every referenced image. "
            "Return the requested JSON object only. Do not modify files or run media generation.")
        cmd, stdin = provider_command(provider, binary, selection["modelId"],
                                      resolve_effort(provider, selection["reasoningEffort"]), launch,
                                      [project_path(self.root, p) for p in images], self.root)
        started = time.monotonic()
        entry = {"ts": round(time.time(), 3), "request_id": request_id, "provider": selection["providerId"],
                 "model": selection["modelId"], "prompt_chars": len(prompt), "images": len(images)}
        try:
            raw = run_cli(cmd, stdin, self.root, 600)
        except Exception as exc:
            _record_call(self.root, {**entry, "status": "error", "error": str(exc)[:300],
                                     "elapsed_ms": int((time.monotonic() - started) * 1000)})
            raise
        _record_call(self.root, {**entry, "status": "ok", "reply_chars": len(raw),
                                 "elapsed_ms": int((time.monotonic() - started) * 1000)})
        from pipeline.llm.local_cli_adapters import _extract_json_from_text

        value = _extract_json_from_text(raw)
        if not isinstance(value, dict):
            found = json_objects(raw)
            if not found:
                raise ValueError("The local director must return one JSON object.")
            # Several objects (a draft and its correction, or the answer and a note): the fullest, latest is the answer.
            value = max(enumerate(found), key=lambda item: (len(item[1]), item[0]))[1]
        return value

    def decide(self, role: str, task: dict[str, Any]) -> dict[str, Any]:
        content = doctrine(role)
        key = digest({"doctrine": content, "task": task})
        path = project_path(self.root, f"work/director_calls/{key}.decision.json")
        cached = read_json(path)
        if cached:
            return validate_decision(role, cached, task)
        images = [r["path"] for r in task["reference_library"]]
        if role == "image_director":
            heuristic_guide = (
                "### Visual & Photographic Directing Heuristics (Cell within a Composite Director Board)\n"
                "- **Think as a Cinematographer & Blocking Director**: You are directing one of six sequential anchoring "
                "stills (`S01`–`S06`) inside a unified 16:9 Director Board (`BOARD_TIMELINE_CONTEXT`). Read "
                "`BOARD_TIMELINE_CONTEXT` (`all_six_anchor_slots`, `board_moments`, and `directed_preceding_cells`) so your "
                "cell forms a deliberate, escalating visual progression across the entire duration rather than repeating "
                "the same framing or staging.\n"
                "- **Candid In-World Observation & 180-Degree Axis**: Stage subjects with three-quarter, profile, "
                "over-the-shoulder, low/high oblique, or environmental perspectives where eyelines and body weight engage "
                "with scene partners, props, and architecture—never posed frontal portraits staring into the lens unless "
                "dramatically motivated. Respect the 180-degree screen-direction axis established in `directed_preceding_cells`.\n"
                "- **Depth Layering & Lens Intent**: Articulate foreground, midground, and background planes, focal separation, "
                "camera height relative to the subject's posture, and motivated lighting direction.\n"
                "- **Physicality & Motion Phase**: Capture a single decisive instant of physical momentum (weight transfer, "
                "hand-prop contact, breath tension, torso lean, foot plant, turn initiation) that visually anchors its "
                "`[start_sec–end_sec]` timestamp window on the board and maps cleanly to the top-down floor plan (`positions`).\n"
                "- **Author a Rich `renderer_prompt`**: Write a concrete, evocative, photography-grounded `renderer_prompt` "
                "that specifies framing, camera angle/height, subject posture and expression, prop contact, spatial geometry, "
                "and reference-sheet fidelity so the rendered Director Board cell captures every visual nuance."
            )
        else:
            heuristic_guide = (
                "### Visual, Photographic & Timestamped Motion Directing Heuristics (Board-Led Video Clip)\n"
                "- **The Rendered Director Board (`Image 1` / `ref_01`) Is Your Strongest Visual Driver**: Open and study "
                "the rendered Director Board image (`ref_01`), its `BOARD_INSPECTION` report, and the supporting ingredient "
                "sheets (`ref_02+`: cast states, prop modes, location + 6-view tour, style moodboard). Your `START` "
                "(`start_condition`), `END` (`end_condition`), `CAMERA` (`camera_motion`), and `PERFORMANCE` (`performance`) "
                "blocks are appended directly beneath the timestamped `TIMELINE:` prompt to drive Seedance 2.5.\n"
                "- **`start_condition` (`START`)**: Anchor the exact opening frame (`S01`) as drawn on the Director Board—"
                "who is where on screen (screen-left/right/depth), posture, direction of travel, wardrobe/prop grip, light, "
                "and immediate momentum at `0.00s`.\n"
                "- **`end_condition` (`END`)**: Anchor the exact final frame (`S06`) at the end of the clip's duration—where "
                "bodies, eyelines, and props settle or continue moving, so the next clip can cut cleanly from this exit state.\n"
                "- **`camera_motion` (`CAMERA`)**: Write explicit, timecoded camera choreography across `S01`–`S06` (`C1`–`C6` "
                "/ `Cam A`–`Cam F`), detailing for each `[start–end]` window how the camera tracks, holds, pans, cranes, or "
                "cuts between the board's six viewpoints while maintaining lead room, ground connection, and spatial axis.\n"
                "- **`performance` (`PERFORMANCE`)**: Write explicit, timecoded physical choreography across the clip's "
                "duration (`From 0.00 to X.XX seconds...`), translating every `chr_` beat into visible weight transfer, stride, "
                "breathing/exertion, micro-expressions, eyeline shifts, continuous prop handling (no handoffs/duplication), "
                "and environmental interaction (rain, footsteps, fabric response, light)."
            )
        prompt = (content + "\n\n# Local Director Board runtime binding\n"
                  "This task directs one assigned cell or one board-led clip. A cell is a composition proposal "
                  "inside a single composite board request, not a separately accepted image. When "
                  "PREVIOUS_OBSERVATION is supplied it is what the previous accepted board or clip was seen to end "
                  "on: open from that state (positions, wardrobe, props, light) unless the story cuts away. When it "
                  "is absent there is none; never invent one. The locked fields are immutable: copy every field of "
                  "PINNED TASK.locked into result exactly as given (base_artifact_id stays null and "
                  "observed_artifact_ids stays [] when locked that way; they are not the references you looked at). "
                  "Use only the supplied references and return the skill's exact AgentEnvelope, including the "
                  "bundled renderer_prompt amendment for image decisions. Renderer prompts are inserted verbatim "
                  "under their cell in the board request. Reference numbers use provider_index in the complete "
                  "board input order, not a newly numbered subset. "
                  "Do not modify project files or launch generation.\n\n"
                  + heuristic_guide + "\n\nPINNED TASK:\n"
                  + json.dumps(task, ensure_ascii=False, indent=2))
        envelope = self.call(prompt=prompt, images=images, request_id=key)
        try:
            result = validate_decision(role, envelope, task)
        except (ValueError, ValidationError) as exc:
            # A director that says the task cannot be done (needs_replan, blocked) has answered; only a ready
            # answer that broke the contract is asked again.
            if isinstance(envelope, dict) and envelope.get("status") not in (None, "ready"):
                raise
            # One correction, never a silent repair: the director is told exactly why its answer was refused and
            # answers the same pinned task again, which must then pass the same checks.
            reason = str(getattr(exc, "message", None) or exc)[:600]
            note = ("YOUR PREVIOUS ANSWER WAS REFUSED: " + reason + "\nAnswer the same PINNED TASK again. Copy every "
                    "field of PINNED TASK.locked into result exactly as given (base_artifact_id stays null and "
                    "observed_artifact_ids stays [] when they are locked that way); they record what was supplied, "
                    "not what you looked at.")
            envelope = self.call(prompt=prompt.replace("\n\nPINNED TASK:\n", f"\n\n{note}\n\nPINNED TASK:\n", 1),
                                 images=images, request_id=key + "_retry")
            result = validate_decision(role, envelope, task)
        write_json(path, envelope)
        return result

    def inspect(self, kind: str, subject_id: str, images: list[str], context: dict[str, Any]) -> dict[str, Any]:
        """Look at a rendered board (or a clip's frames) and report what is there, as the director's memory.

        Returns ``observation``, ``end_state`` (who is where, wardrobe, props, light at the end),
        ``checks`` (each test passed or not), ``needs_tuning`` and ``tuning_instruction``. Cached by
        the images, so an unchanged render is never inspected twice.
        """
        checks = BOARD_CHECKS if kind == "board" else CLIP_CHECKS
        revision = digest({"kind": kind, "images": {p: file_digest(project_path(self.root, p)) for p in images},
                           "context": context})  # a new take or a new intent is a new look
        path = project_path(self.root, f"work/director_calls/inspect_{subject_id}_{revision[:24]}.json")
        value = read_json(path)
        if value is None:
            inspect_focus = (
                "Verify specifically: (1) all 6 storyboard cells S01–S06 match their timestamped actions, camera angles, "
                "and character blocking without duplicated or missing subjects; (2) the top-down floor plan map (`A1..`, "
                "`C1..C6` / `Cam A..Cam F`) agrees with the 6 cells' geometry and movement paths; (3) character identity, "
                "wardrobe states, and props remain consistent with the ingredient sheets across all panels; and (4) how "
                "frame S06 leaves the scene so the video director and next board can anchor to it."
                if kind == "board" else
                "Verify specifically: (1) the clip's opening, middle, and ending frames faithfully follow the Director Board's "
                "S01–S06 progression, camera blocking, and character paths; (2) character facial identity, wardrobe state, and "
                "prop grip remain continuous; (3) no storyboard grid lines, UI labels, or captions leaked onto the video frame."
            )
            prompt = (
                f"You are the {'frame' if kind == 'board' else 'video'} director inspecting a render you directed. "
                f"Open every image below ({', '.join(images)}) and compare it with the intent.\n"
                f"{inspect_focus}\n\n"
                "INTENT:\n" + json.dumps(context, ensure_ascii=False, indent=2) + "\n\n"
                "Return only one JSON object: {\"observation\": what is actually visible across the frames/panels, concretely; "
                "\"end_state\": where each character is, their facing/momentum, what they wear and hold, prop states and the light at the "
                "end, for the next stage or board to continue from; \"checks\": {" + ", ".join(f'\"{c}\": true|false' for c in checks)
                + "}; \"needs_tuning\": true only when a check failed in a way one image edit can fix; "
                "\"tuning_instruction\": the single concrete visual edit to make, or \"\"}. Do not modify files or run generation.")
            value = self.call(prompt=prompt, images=images, request_id=f"inspect_{subject_id}_{revision[:24]}")
        if not isinstance(value, dict) or not isinstance(value.get("observation"), str):
            raise ValueError("The inspection must report an observation.")
        result = {"observation": str(value.get("observation") or "").strip(),
                  "end_state": str(value.get("end_state") or "").strip(),
                  "checks": {c: bool((value.get("checks") or {}).get(c, True)) for c in checks},
                  "needs_tuning": bool(value.get("needs_tuning")),
                  "tuning_instruction": str(value.get("tuning_instruction") or "").strip(),
                  "images": images}
        write_json(path, result)
        return result

    def describe_style(self, images: list[str]) -> str:
        revision = digest({p: file_digest(project_path(self.root, p)) for p in images})
        path = project_path(self.root, f"work/director_calls/style_{revision}.decision.json")
        value = read_json(path)
        if value is None:
            skill = SKILLS / "media_style_moodboard"
            prompt = ((skill / "SKILL.md").read_text(encoding="utf-8") + "\n\n"
                      + (skill / "emit.md").read_text(encoding="utf-8")
                      + "\nDescribe the visual style of every supplied image: medium, linework, materials, lens, "
                      "palette, light and texture. Exclude its people, objects and story content. Return only "
                      "{\"style_description\": a nonempty detailed string, \"source_images\": the exact paths below}. "
                      "Do not generate media or modify files.\n" + json.dumps(images))
            value = self.call(prompt=prompt, images=images, request_id="style_" + revision)
        if (set(value) != {"style_description", "source_images"} or value["source_images"] != images
                or not isinstance(value["style_description"], str) or len(value["style_description"].strip()) < 20):
            raise ValueError("The style description must identify every supplied image and contain concrete visual detail.")
        write_json(path, value)
        return value["style_description"]
