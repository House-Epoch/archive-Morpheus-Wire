"""
Live pipeline smoke test.

This test makes real generation calls through the running MorpheusWire sidecar
only after proving the gateway is connected to Supabase. It writes a fresh
inspection fixture to:
    tests/projects/test-<timestamp>/

It intentionally has no fixture-reuse, mock API, no-Supabase mode, or local
fallback mode. It is opt-in because it makes real image/video generation calls
and requires a running gateway + sidecar.

It intentionally exercises the current graph-driven path:
    graph -> materialize -> prompt assembly -> reference asset generation ->
    frame generation -> video generation

G-C4: seeds BeatNode with frame_ids / primary_location (v1 beat-as-scene).
"""

from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.ontology_v1

import httpx
from dotenv import load_dotenv

from pipeline.graph.api import get_frame_context
from pipeline.graph.materializer import materialize_all
from pipeline.graph.prompt_assembler import assemble_all_prompts
from pipeline.graph.schema import (
    CastFrameRole,
    CastIdentity,
    CastNode,
    CastVoice,
    FrameDialogueTurn,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    NarrativeRole,
    Posture,
    ProjectNode,
    PropFrameRole,
    PropNode,
    Provenance,
    BeatNode,
    TimeOfDay,
    FrameCastVisible,
    FramePropVisible,
)
from pipeline.graph.store import GraphStore


REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_local_env_defaults() -> None:
    load_dotenv(REPO_ROOT / ".env")
    load_dotenv(REPO_ROOT / ".env.local", override=True)
    aliases = {
        "SUPABASE_URL": ("MORPHEUSWIRE_SUPABASE_URL", "VITE_SUPABASE_URL"),
        "SUPABASE_ANON_KEY": ("MORPHEUSWIRE_SUPABASE_ANON_KEY", "VITE_SUPABASE_ANON_KEY"),
        "SUPABASE_SERVICE_ROLE_KEY": ("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY",),
        "TEST_ACCOUNT_USER": ("MORPHEUSWIRE_DEV_USER_EMAIL", "TEST_USER_EMAIL"),
        "TEST_USER_PASSWORD": ("MORPHEUSWIRE_DEV_USER_PASSWORD", "TEST_ACCOUNT_PASSWORD"),
    }
    for canonical, fallbacks in aliases.items():
        if os.getenv(canonical):
            continue
        for fallback in fallbacks:
            if os.getenv(fallback):
                os.environ[canonical] = str(os.environ[fallback])
                break


_load_local_env_defaults()

SERVER_URL = (os.getenv("MORPHEUSWIRE_PIPELINE_SMOKE_SIDECAR_URL") or "http://127.0.0.1:8000").rstrip("/")
GATEWAY_URL = (os.getenv("MORPHEUSWIRE_PIPELINE_SMOKE_GATEWAY_URL") or "http://127.0.0.1:3000").rstrip("/")
IMAGE_TIMEOUT_SECONDS = 600
VIDEO_TIMEOUT_SECONDS = 900
MIN_IMAGE_BYTES = 10_000
MIN_VIDEO_BYTES = 100_000

TIMESTAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
TESTS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = TESTS_DIR / "projects" / f"test-{TIMESTAMP}"
SUMMARY_PATH = PROJECT_DIR / "smoke_summary.json"
STYLE_PREFIX = (
    "live action, clinical midnight thriller photography with hard edge practicals "
    "and cool city spill carving subjects out of shadow. "
)
LIVE_SMOKE_FLAG = "MORPHEUSWIRE_RUN_LIVE_PIPELINE_SMOKE"
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}

# Base story + frame budget of record for the smoke. Defaults: the Orchid story
# at 30 frames. Override with MORPHEUSWIRE_SMOKE_BASE_STORY (a .md path) and
# MORPHEUSWIRE_SMOKE_FRAME_BUDGET. The hand-built graph below is the minimal
# render-fidelity subset; scripts/live_pipeline_probe.py is the full
# story->N-frame live path.
SMOKE_BASE_STORY_PATH = Path(
    os.getenv("MORPHEUSWIRE_SMOKE_BASE_STORY")
    or "/home/nikoles16/Documents/scripts/the_orchid_and_the_florist.md"
)
SMOKE_FRAME_BUDGET = int(os.getenv("MORPHEUSWIRE_SMOKE_FRAME_BUDGET") or "30")

_FALLBACK_PITCH = (
    "Nova holds the roofline, the pager vibrates early, and the warning pushes "
    "her into motion before the watchers can close the gap."
)


def _load_smoke_base_story() -> str:
    try:
        text = SMOKE_BASE_STORY_PATH.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:  # noqa: bare-except-ok - fall back to the built-in pitch
        text = ""
    return text or _FALLBACK_PITCH


def _live_smoke_requested() -> bool:
    # Smoke defaults to LIVE (real API + LLM usage). Opt OUT by setting the flag
    # to 0/false/no/off. (Previously this was opt-IN.)
    return str(os.getenv(LIVE_SMOKE_FLAG) or "").strip().lower() not in FALSE_VALUES


def _prov(chunk: str, generated_by: str = "pipeline_smoke_live") -> Provenance:
    return Provenance(
        source_prose_chunk=chunk,
        generated_by=generated_by,
        confidence=1.0,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def _write_text(project_dir: Path, rel_path: str, text: str) -> None:
    path = project_dir / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _require_env() -> None:
    missing = [
        name
        for name in (
            "SUPABASE_URL",
            "SUPABASE_ANON_KEY",
            "SUPABASE_SERVICE_ROLE_KEY",
            "TEST_ACCOUNT_USER",
            "TEST_USER_PASSWORD",
            "REPLICATE_API_TOKEN",
            "XAI_API_KEY",
        )
        if not str(os.getenv(name) or "").strip()
    ]
    if missing:
        # Credential-gated live smoke. Skip (not error) when secrets are absent
        # so the unit CI job stays green; run it where the env is provisioned.
        raise unittest.SkipTest(f"Live smoke requires env vars: {', '.join(missing)}")
    if os.getenv("MORPHEUSWIRE_PIPELINE_SMOKE_PROJECT_DIR"):
        raise RuntimeError("MORPHEUSWIRE_PIPELINE_SMOKE_PROJECT_DIR fixture reuse is no longer supported")


def _require_live_stack() -> None:
    try:
        ready = httpx.get(f"{GATEWAY_URL}/readyz", timeout=10)
        ready.raise_for_status()
        ready_payload = ready.json()
        if ready_payload.get("supabaseStatus") != "ok":
            raise RuntimeError(f"gateway Supabase readiness is {ready_payload.get('supabaseStatus')!r}")

        auth_config = httpx.get(f"{GATEWAY_URL}/auth/config", timeout=10)
        auth_config.raise_for_status()
        config_payload = auth_config.json()
        if not config_payload.get("authEnabled"):
            raise RuntimeError("gateway authEnabled is false")

        auth = httpx.post(
            f"{os.environ['SUPABASE_URL'].rstrip('/')}/auth/v1/token?grant_type=password",
            headers={"apikey": os.environ["SUPABASE_ANON_KEY"], "Content-Type": "application/json"},
            json={"email": os.environ["TEST_ACCOUNT_USER"], "password": os.environ["TEST_USER_PASSWORD"]},
            timeout=30,
        )
        if auth.status_code >= 400:
            raise RuntimeError(f"Supabase test-user sign-in returned {auth.status_code}: {auth.text[:500]}")
        access_token = str(auth.json().get("access_token") or "")
        if not access_token:
            raise RuntimeError("Supabase test-user sign-in returned no access token")

        bootstrap = httpx.get(
            f"{GATEWAY_URL}/auth/bootstrap",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        bootstrap.raise_for_status()
        bootstrap_payload = bootstrap.json()
        if not bootstrap_payload.get("authenticated"):
            raise RuntimeError("gateway did not authenticate the Supabase test-user session")
        if not (bootstrap_payload.get("viewer") or {}).get("allowed"):
            raise RuntimeError("authenticated test user is not allowed by access grants")

        sidecar = httpx.get(f"{SERVER_URL}/docs", timeout=10)
        sidecar.raise_for_status()
    except Exception as exc:
        raise RuntimeError(
            f"Live smoke requires gateway {GATEWAY_URL} with Supabase auth and sidecar {SERVER_URL}: {exc}"
        ) from exc


def _post_json(url: str, body: dict, timeout: int) -> dict:
    response = httpx.post(url, json=body, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _ensure_seed_files(project_dir: Path) -> None:
    for rel_dir in [
        "source_files",
        "graph",
        "logs/scene_coordinator",
        "logs/pipeline",
    ]:
        (project_dir / rel_dir).mkdir(parents=True, exist_ok=True)

    _write_text(
        project_dir,
        "project_manifest.json",
        json.dumps(
            {
                "projectId": "sw_pipeline_smoke_live",
                "projectName": "Pipeline Smoke Live",
                "status": "phase_3_ready",
                "version": 3,
                "phases": {
                    "phase_0": {"status": "complete"},
                    "phase_1": {"status": "complete"},
                    "phase_2": {"status": "complete"},
                    "phase_3": {"status": "ready"},
                },
            },
            indent=2,
        ),
    )
    _write_text(
        project_dir,
        "source_files/onboarding_config.json",
        json.dumps(
            {
                "projectName": "Pipeline Smoke Live",
                "projectId": "sw_pipeline_smoke_live",
                "mediaStyle": "live_clear",
                "mediaStylePrefix": STYLE_PREFIX,
                "aspectRatio": "16:9",
                "frameBudget": str(SMOKE_FRAME_BUDGET),
            },
            indent=2,
        ),
    )
    # Base story of record for the smoke: the configured story file (default the
    # Orchid story), written as the project's source pitch.
    _write_text(project_dir, "source_files/pitch.md", _load_smoke_base_story())


def build_live_smoke_graph(project_dir: Path) -> NarrativeGraph:
    _ensure_seed_files(project_dir)

    graph = NarrativeGraph(
        project=ProjectNode(
            project_id="sw_pipeline_smoke_live",
            title="Pipeline Smoke Live",
            media_style="live_clear",
            media_style_prefix=STYLE_PREFIX,
            aspect_ratio="16:9",
            source_files=["source_files/pitch.md"],
        ),
    )

    cast = CastNode(
        cast_id="cast_nova",
        name="Nova",
        identity=CastIdentity(
            age_descriptor="30s",
            gender="female",
            build="lean",
            hair_color="auburn",
            hair_length="shoulder-length",
            physical_description="lean woman with shoulder-length auburn hair and a hard watchful stare",
            wardrobe_description="weatherproof black coat over a charcoal sweater",
            clothing=["weatherproof black coat", "charcoal sweater"],
        ),
        voice=CastVoice(
            voice_description="low controlled alto with clipped urgency",
            tone="guarded",
            delivery_style="precise",
            tempo="measured",
        ),
        role=NarrativeRole.PROTAGONIST,
        composite_path="cast/composites/cast_nova_ref.png",
        composite_status="pending",
        provenance=_prov("Nova is the rooftop lookout carrying the pager."),
    )
    graph.cast[cast.cast_id] = cast

    location = LocationNode(
        location_id="loc_rooftop",
        name="Service Rooftop",
        description="a narrow rooftop service lane boxed by vents, antennas, and a low concrete ledge",
        atmosphere="cold, elevated, exposed",
        scenes_used=["scene_01"],
        primary_image_path="locations/primary/loc_rooftop.png",
        image_status="pending",
        provenance=_prov("The rooftop overlooks the surveillance district."),
    )
    graph.locations[location.location_id] = location

    prop = PropNode(
        prop_id="prop_signal_pager",
        name="signal pager",
        description="a scratched black pager with a cracked green screen and a pulsing alert light",
        associated_cast=[cast.cast_id],
        scenes_used=["scene_01"],
        introduction_frame="f_002",
        image_path="props/generated/prop_signal_pager.png",
        provenance=_prov("Nova carries a pager that starts vibrating too early."),
    )
    graph.props[prop.prop_id] = prop

    beat = BeatNode(
        beat_id="scene_01",
        primary_location=location.location_id,
        time_of_day="night",
        cast_present=[cast.cast_id],
        props_present=[prop.prop_id],
        frame_ids=["f_001", "f_002"],
        provenance=_prov("Nova catches the warning before the contact arrives."),
    )
    graph.beats[beat.beat_id] = beat
    graph.beat_order.append(beat.beat_id)

    frame_1 = FrameNode(
        frame_id="f_001",
        scene_id=beat.beat_id,
        sequence_index=1,
        narrative_beat="Nova scans the district from the rooftop ledge.",
        source_text="Nova holds the roofline and watches the district for movement.",
        location_id=location.location_id,
        time_of_day=TimeOfDay.NIGHT,
        sfx_description="distant traffic wash",
        atmospheric_sound_description="distant tower beacons pulsing through haze",
        shot_description=(
            "wide establishing shot | eye_level | static | character focus | "
            "establish the watch position before the warning lands | "
            "The silence is about to break | POV owner: cast_nova | "
            "Nova is exposed on the roof with no cover | "
            "She is waiting for a signal that does not come fast enough | "
            "Hold the whole roof to expose how alone she is"
        ),
        lighting=(
            "side_right harsh cool_blue light motivated by district signage reflecting off steel housings; "
            "hard vent shadows cutting across the roof surface"
        ),
        action_summary="Nova scans the district from the rooftop ledge.",
        suggested_duration=5,
        next_frame_id="f_002",
        provenance=_prov("Nova scans the district from the rooftop ledge."),
    )
    frame_2 = FrameNode(
        frame_id="f_002",
        scene_id=beat.beat_id,
        sequence_index=2,
        narrative_beat="The pager vibrates and Nova reads the warning.",
        source_text="The pager vibrates in Nova's hand and she mutters that they are early.",
        location_id=location.location_id,
        time_of_day=TimeOfDay.NIGHT,
        is_dialogue=True,
        dialogue_ids=["dlg_001"],
        sfx_description="distant traffic wash",
        atmospheric_sound_description="the pager's alert light strobing against damp concrete",
        shot_description=(
            "medium close-up | eye_level | slow_push | prop focus | "
            "pivot from surveillance into immediate threat | Nova understands the watchers are moving early | "
            "POV owner: cast_nova | The warning has arrived too late to feel safe | "
            "The unseen watchers hold the tempo | The pager compresses the time Nova has left | "
            "Push toward the pager as the warning lands | Let Nova's hands absorb the shock of the alert | "
            "coat pocket to eye line | reaction target: prop_signal_pager"
        ),
        lighting=(
            "side_right soft cool_green light motivated by pager screen spill against Nova's hands; "
            "soft ledge shadows around her coat sleeves"
        ),
        action_summary="Nova pulls the pager from her coat and reads the alert.",
        suggested_duration=5,
        continuity_chain=True,
        previous_frame_id="f_001",
        provenance=_prov("Nova reads the pager warning and says they are early."),
    )
    graph.frames[frame_1.frame_id] = frame_1
    graph.frames[frame_2.frame_id] = frame_2
    graph.frame_order.extend([frame_1.frame_id, frame_2.frame_id])

    frame_2.dialogue.append(FrameDialogueTurn(
        speaker_tag=cast.name,
        cast_id=cast.cast_id,
        tone_delivery="hushed",
        text="They're early.",
        text_coordinate="dlg_001",
    ))
    frame_2.dialogue_environment.intensity = "quiet"
    frame_2.dialogue_environment.atmosphere = ["traffic wash"]
    graph.dialogue_order.append("dlg_001")

    frame_1.cast_visible.append(FrameCastVisible(
        cast_id=cast.cast_id,
        frame_id="f_001",
        frame_role=CastFrameRole.SUBJECT,
        posture=Posture.STANDING,
        emotion="wary",
        position="frame_left",
        screen_position="frame_left",
        looking_at="distance",
    ))
    frame_1.cast_ids.append(cast.cast_id)
    frame_2.cast_visible.append(FrameCastVisible(
        cast_id=cast.cast_id,
        frame_id="f_002",
        frame_role=CastFrameRole.SUBJECT,
        posture=Posture.STANDING,
        action="reading the vibrating pager",
        emotion="determined",
        position="frame_center",
        screen_position="frame_center",
        props_held=[prop.prop_id],
    ))
    frame_2.cast_ids.append(cast.cast_id)
    frame_2.prop_visible.append(FramePropVisible(
        prop_id=prop.prop_id,
        frame_id="f_002",
        holder_cast_id=cast.cast_id,
        spatial_position="in_hand",
        frame_role=PropFrameRole.ACTIVE_HELD,
    ))
    frame_2.prop_ids.append(prop.prop_id)
    frame_2.location_atmosphere_override = "colder and more compressed as the pager lights her face"
    frame_2.location_condition_modifiers = ["fresh rain beads on the ledge"]
    frame_2.location_lighting_override = "the pager glow adds a sharp green accent to the roofline"

    return graph


def _materialize_and_prompt(graph: NarrativeGraph, project_dir: Path) -> tuple[dict, dict]:
    return materialize_all(graph, project_dir), assemble_all_prompts(graph, project_dir)


def _generate_image_from_prompt(prompt_data: dict, project_dir: Path) -> dict:
    output_path = project_dir / prompt_data["out_path"]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    reference_images = []
    for ref in prompt_data.get("ref_images", []):
        ref_path = project_dir / ref
        if ref_path.exists():
            reference_images.append(str(ref_path))

    body = {
        "prompt": prompt_data["prompt"],
        "image_size": prompt_data.get("size", "landscape_16_9"),
        "output_path": str(output_path),
        "output_format": "png",
        "reference_images": reference_images,
    }
    result = _post_json(f"{SERVER_URL}/internal/generate-frame", body, IMAGE_TIMEOUT_SECONDS)
    return {
        "response": result,
        "output_path": str(output_path),
        "size_bytes": output_path.stat().st_size,
    }


def _generate_video_from_prompt(prompt_data: dict, project_dir: Path) -> dict:
    output_path = project_dir / "video" / "clips" / f"{prompt_data['frame_id']}.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    image_path = project_dir / prompt_data["input_image_path"]
    body = {
        "model": "xai/grok-imagine-r2v",
        "prompt": prompt_data["prompt"],
        "reference_images": [
            str(project_dir / ref)
            for ref in prompt_data.get("reference_images", [])
        ],
        "prompt_sheet_video_text": prompt_data.get("prompt_sheet_video_text", ""),
        "output_path": str(output_path),
        "duration": int(prompt_data["duration"]),
        "image_path": str(image_path),
        "resolution": "720p",
        "extra_params": {},
    }
    result = _post_json(f"{SERVER_URL}/internal/generate-video", body, VIDEO_TIMEOUT_SECONDS)
    return {
        "response": result,
        "output_path": str(output_path),
        "size_bytes": output_path.stat().st_size,
    }


def _write_summary(
    project_dir: Path,
    materialize_counts: dict,
    prompt_counts: dict,
    responses: dict,
) -> None:
    image_prompt = _read_json(project_dir / "frames" / "prompts" / "f_002_image.json")
    video_prompt = _read_json(project_dir / "video" / "prompts" / "f_002_video.json")
    manifest = _read_json(project_dir / "project_manifest.json")

    summary = {
        "project_dir": str(project_dir),
        "materialize_counts": materialize_counts,
        "prompt_counts": prompt_counts,
        "manifest_status": manifest.get("status"),
        "responses": responses,
        "key_expectations": {
            "frame_prompt_ref_images": image_prompt["ref_images"],
            "video_prompt_input_image_path": video_prompt["input_image_path"],
            "video_prompt_dialogue_line": video_prompt["dialogue_line"],
        },
    }
    _write_text(project_dir, SUMMARY_PATH.name, json.dumps(summary, indent=2))


class PipelineSmokeE2ETest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Smoke now runs LIVE by default (real API + LLM usage). Opt out with
        # MORPHEUSWIRE_RUN_LIVE_PIPELINE_SMOKE=0. Per the "no rail" directive
        # there is no dry-run/cost prompt — but env or stack ABSENCE is a clean
        # SKIP (not an error) so a plain `pytest tests/` on a machine without the
        # gateway/sidecar/keys up doesn't turn red. Bring the stack up (and set
        # the keys) and it runs live automatically.
        if not _live_smoke_requested():
            raise unittest.SkipTest(
                f"Live pipeline smoke opted OUT via {LIVE_SMOKE_FLAG}=0."
            )
        try:
            _require_env()
            _require_live_stack()
        except RuntimeError as exc:
            raise unittest.SkipTest(
                f"Live pipeline smoke stack/env not available (defaults to live when present): {exc}"
            )

        PROJECT_DIR.mkdir(parents=True, exist_ok=True)

        graph = build_live_smoke_graph(PROJECT_DIR)
        cls.store = GraphStore(PROJECT_DIR)
        cls.store.save(graph)
        graph = cls.store.load()

        cls.materialize_counts, cls.prompt_counts = _materialize_and_prompt(graph, PROJECT_DIR)
        cls.responses = {}

        cls.responses["cast_nova"] = _generate_image_from_prompt(
            _read_json(PROJECT_DIR / "cast" / "prompts" / "cast_nova_composite.json"),
            PROJECT_DIR,
        )
        cls.responses["loc_rooftop"] = _generate_image_from_prompt(
            _read_json(PROJECT_DIR / "locations" / "prompts" / "loc_rooftop_location.json"),
            PROJECT_DIR,
        )
        cls.responses["prop_signal_pager"] = _generate_image_from_prompt(
            _read_json(PROJECT_DIR / "props" / "prompts" / "prop_signal_pager_prop.json"),
            PROJECT_DIR,
        )

        cls.responses["frame_f_002"] = _generate_image_from_prompt(
            _read_json(PROJECT_DIR / "frames" / "prompts" / "f_002_image.json"),
            PROJECT_DIR,
        )

        graph = cls.store.load()
        graph.frames["f_002"].composed_image_path = "frames/composed/f_002_gen.png"
        graph.frames["f_002"].status = "generated"
        cls.store.save(graph)
        graph = cls.store.load()

        cls.materialize_counts, cls.prompt_counts = _materialize_and_prompt(graph, PROJECT_DIR)

        cls.responses["video_f_002"] = _generate_video_from_prompt(
            _read_json(PROJECT_DIR / "video" / "prompts" / "f_002_video.json"),
            PROJECT_DIR,
        )

        graph = cls.store.load()
        graph.frames["f_002"].video_path = "video/clips/f_002.mp4"
        cls.store.save(graph)
        cls.graph = cls.store.load()
        cls.materialize_counts, cls.prompt_counts = _materialize_and_prompt(cls.graph, PROJECT_DIR)
        _write_summary(PROJECT_DIR, cls.materialize_counts, cls.prompt_counts, cls.responses)

    def test_live_media_outputs_exist(self) -> None:
        for rel_path in [
            "cast/composites/cast_nova_ref.png",
            "locations/primary/loc_rooftop.png",
            "props/generated/prop_signal_pager.png",
            "frames/composed/f_002_gen.png",
            "video/clips/f_002.mp4",
        ]:
            self.assertTrue((PROJECT_DIR / rel_path).exists(), rel_path)

        for rel_path in [
            "cast/composites/cast_nova_ref.png",
            "locations/primary/loc_rooftop.png",
            "props/generated/prop_signal_pager.png",
            "frames/composed/f_002_gen.png",
        ]:
            self.assertGreater((PROJECT_DIR / rel_path).stat().st_size, MIN_IMAGE_BYTES, rel_path)

        self.assertGreater(
            (PROJECT_DIR / "video" / "clips" / "f_002.mp4").stat().st_size,
            MIN_VIDEO_BYTES,
        )

    def test_prompt_assembly_matches_live_graph_connections(self) -> None:
        context = get_frame_context(self.graph, "f_002")
        manifest = _read_json(PROJECT_DIR / "project_manifest.json")
        frames = {frame["frameId"]: frame for frame in manifest["frames"]}
        image_prompt = _read_json(PROJECT_DIR / "frames" / "prompts" / "f_002_image.json")
        video_prompt = _read_json(PROJECT_DIR / "video" / "prompts" / "f_002_video.json")

        self.assertEqual(len(context["cast_states"]), 1)
        self.assertEqual(len(context["prop_states"]), 1)
        self.assertEqual(
            context["location_state"]["lighting_override"],
            "the pager glow adds a sharp green accent to the roofline",
        )

        self.assertCountEqual(
            image_prompt["ref_images"],
            [
                "locations/primary/loc_rooftop.png",
                "props/generated/prop_signal_pager.png",
            ],
        )
        self.assertEqual(image_prompt["reference_manifest"]["cast_composites"], [])
        self.assertIn("SHOT DESCRIPTION:", image_prompt["prompt"])
        self.assertNotIn("CONTINUITY:", image_prompt["prompt"])
        self.assertIn("reading the vibrating pager", image_prompt["prompt"])
        self.assertIn("pivot from surveillance into immediate threat", image_prompt["prompt"])

        self.assertEqual(video_prompt["input_image_path"], "frames/composed/f_002_gen.png")
        self.assertEqual(video_prompt["dialogue_line"], "They're early.")
        self.assertEqual(video_prompt["target_api"], "grok-r2v")
        self.assertIn("DIALOGUE:", video_prompt["prompt"])
        self.assertIn("DIALOGUE COVERAGE:", video_prompt["prompt"])
        self.assertIn('Nova: "They\'re early."', video_prompt["prompt"])

        self.assertEqual(frames["f_002"]["castIds"], ["cast_nova"])
        self.assertEqual(frames["f_002"]["propIds"], ["prop_signal_pager"])
        self.assertEqual(
            frames["f_002"]["castBibleSnapshot"]["characters"][0]["appearance_notes"]["composite_path"],
            "cast/composites/cast_nova_ref.png",
        )
        self.assertEqual(frames["f_002"]["generatedImagePath"], "frames/composed/f_002_gen.png")
        self.assertEqual(frames["f_002"]["videoPath"], "video/clips/f_002.mp4")

    def test_summary_records_real_generation_metadata(self) -> None:
        summary = _read_json(SUMMARY_PATH)

        self.assertEqual(summary["project_dir"], str(PROJECT_DIR))
        for key in [
            "cast_nova",
            "loc_rooftop",
            "prop_signal_pager",
            "frame_f_002",
            "video_f_002",
        ]:
            self.assertIn(key, summary["responses"])
            self.assertIn("response", summary["responses"][key])

        # All active generation steps are API-generated in the current runtime.
        for key in ["cast_nova", "loc_rooftop", "prop_signal_pager", "frame_f_002", "video_f_002"]:
            self.assertIn("prediction_id", summary["responses"][key]["response"])


if __name__ == "__main__":
    unittest.main()
