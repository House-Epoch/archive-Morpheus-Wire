"""Read-only access to the official Higgsfield CLI's own OAuth session.

Credentials stay with the CLI. Connection checks cannot authorize paid media.
The subscription CLI is a different transport from the paid REST executor.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import unquote, urlparse
from urllib.request import urlopen

from pipeline.handlers.models import (
    CastImageInput,
    CastImageOutput,
    LocationGridInput,
    LocationGridOutput,
    FrameInput,
    FrameOutput,
    VideoClipInput,
    VideoClipOutput,
)
from pipeline.media.higgsfield_ratios import select_reference_ratio
from pipeline.media.higgsfield_routes import (
    HIGGSFIELD_MEDIA_ROUTES,
    has_video_ingredient,
    is_video_ingredient,
    partition_video_ingredients,
    route_for_media,
)
from pipeline.directing.event_location import SEEDANCE_MAX_REFERENCES
from pipeline.local_media_state import (
    LocalMediaLedger,
    LocalMediaStateError,
    agreed_video_duration_seconds,
    style_brief_handoff,
)


# Image quality by purpose. GPT Image defaults to "low"; Soul renders at 2k.
IMAGE_QUALITY = {
    "gpt_image_2_5": {"frame": "high", "reference": "medium"},
    "text2image_soul_v2": {"frame": "2k", "reference": "2k"},
    "soul_cinematic": {"frame": "2k", "reference": "2k"},  # not routed; kept for old ledgers
}


class HiggsfieldProviderError(RuntimeError):
    """The provider/model failed to return a usable generation result."""


# When a render is rejected or fails at the provider, the job goes on to the next model that can do it:
# first the caller's own fallback, then these, in order, skipping any already tried. The two families
# never mix: first images (text only) are Soul 2 or Z Image; anything made from an input image (edits,
# variants, Director Boards) is GPT Image 2.5 Flare or Nano Banana 2.1.
IMAGE_RECOVERY = {
    "create": ("text2image_soul_v2", "z_image"),     # nothing to edit from
    "edit": ("gpt_image_2_5", "nano_banana_2_1"),    # edits keep their input image
}
EDIT_MODELS = frozenset(IMAGE_RECOVERY["edit"])
RECOVERY_ARGS = {"text2image_soul_v2": ["--quality", "2k"], "gpt_image_2_5": ["--variant", "flare", "--quality", "medium"]}
# Models that take a ``--resolution`` (1k, 2k, 4k); the job's own resolution carries to them.
RESOLUTION_MODELS = frozenset({"gpt_image_2_5", "nano_banana_2_1"})


def recovery_attempts(tried: list[str], args: list[str], *, editing: bool) -> list[tuple[str, list[str]]]:
    """The models still left to try, each with the job's aspect ratio and resolution, and the job's quality
    on GPT Image (else that model's own quality flag)."""
    value = lambda flag: next((args[i + 1] for i, a in enumerate(args[:-1]) if a == flag), "")  # noqa: E731
    ratio, resolution, quality = value("--aspect_ratio"), value("--resolution"), value("--quality")
    attempts = []
    for model in IMAGE_RECOVERY["edit" if editing else "create"]:
        if model in tried:
            continue
        extra = list(RECOVERY_ARGS.get(model, []))
        if model == "gpt_image_2_5" and quality in {"low", "medium", "high", "xhigh", "max"}:
            extra = ["--variant", "flare", "--quality", quality]
        attempts.append((model, [*(["--aspect_ratio", ratio] if ratio else []),
                                 *(["--resolution", resolution] if resolution and model in RESOLUTION_MODELS else []),
                                 *extra]))
    return attempts


# Windows caps a whole command line near 32,767 characters, and a Director Board prompt (the preset, the board
# and six directed cells) passes that. A long prompt goes to the CLI as ``--prompt @file``: the CLI reads the
# file as JSON, so it holds the prompt as one JSON string.
INLINE_PROMPT_LIMIT = 4000


@contextmanager
def prompt_arg(prompt: str) -> Iterator[str]:
    """The ``--prompt`` value: the prompt itself, or ``@`` a temporary JSON file holding it."""
    if len(prompt) <= INLINE_PROMPT_LIMIT:
        yield prompt
        return
    handle, name = tempfile.mkstemp(prefix="morpheus_prompt_", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(prompt, stream, ensure_ascii=False)
        yield "@" + name
    finally:
        Path(name).unlink(missing_ok=True)


def cli_reason(response: subprocess.CompletedProcess) -> str:
    """What the CLI said about a failed job: its last error line, or the job's status and error fields."""
    try:
        payload = json.loads(response.stdout or "")
        job = payload[0] if isinstance(payload, list) and payload else payload
        if isinstance(job, dict):
            said = [str(job.get(k)) for k in ("status", "error", "message", "detail") if job.get(k)]
            if said:
                return ": ".join(said)[:300]
    except ValueError:
        pass
    lines = [line.strip() for line in f"{response.stderr or ''}\n{response.stdout or ''}".splitlines() if line.strip()]
    return (lines[-1] if lines else "")[:300]


def _with_style_reference(destination: Path, references: Any) -> list[Path]:
    """A project job's input images with the project's STYLE REFERENCE last (see reference_plates.style_last)."""
    from pipeline.media.reference_plates import style_last

    root = next((p for p in [Path(destination).parent, *Path(destination).parents] if (p / "project.json").is_file()), None)
    return style_last(root, references) if root is not None else [Path(r) for r in references]


def _keep_last(images: list[Any], cap: int) -> list[Any]:
    """At most ``cap`` images; over the cap the last one (the style reference) still goes."""
    return images if len(images) <= cap else [*images[:cap - 1], images[-1]]


def quality_args(model: str, purpose: str) -> list[str]:
    quality = IMAGE_QUALITY.get(model, {}).get(purpose)
    return ["--quality", quality] if quality else []


def build_seedance_video_args(
    *,
    references: list[Path | str] | tuple[Path | str, ...] = (),
    video_references: list[Path | str] | tuple[Path | str, ...] = (),
    audio_references: list[Path | str] | tuple[Path | str, ...] = (),
    duration: int | float | None = None,
    resolution: str = "480p",
    bitrate_mode: str = "standard",
    generate_audio: bool = True,
) -> dict[str, Any]:
    """Deterministically build Seedance 2.5 CLI args, mode, and API path from ingredients.

    - If any video ingredient is present (in ``references`` or ``video_references``):
      uses ``--mode video_edit``, ``--video-references <video>``, and API path
      ``bytedance/seedance-2.5/video-edit``.
    - Otherwise (image/audio ingredients only):
      uses ``--mode omni_reference``, ``--image-references <image>``, and API path
      ``bytedance/seedance-2.5/reference-to-video`` (or ``t2v`` when no ingredients).
    """
    image_refs, video_refs, audio_refs = partition_video_ingredients(
        references,
        video_references=video_references,
        audio_references=audio_references,
    )
    editing = bool(video_refs)
    route = route_for_media(media_kind="video", has_base_video=editing)
    dur_args = ["--duration", str(int(round(duration)))] if duration is not None else []
    shared = ["--resolution", resolution, *dur_args]

    if editing:
        # Seedance 2.5 CEL rule: mode 'video_edit' requires exactly one video reference,
        # and at most 30 image references.
        primary_video = video_refs[0]
        selected_images = _keep_last(image_refs, 30)
        selected_audios = audio_refs[:10]
        mode = str(route.get("mode") or "video_edit")
        api_path = str(route.get("api_path") or "bytedance/seedance-2.5/video-edit")
        primary_args = [
            *shared,
            "--bitrate_mode", bitrate_mode,
            "--mode", mode,
            "--generate_audio", "true" if generate_audio else "false",
            "--video-references", str(primary_video),
        ]
        for img in selected_images:
            primary_args += ["--image-references", str(img)]
        for aud in selected_audios:
            primary_args += ["--audio-references", str(aud)]
        fallback_model = str(route.get("fallback") or "kling_video_edit")
        fallback_args = ["--mode", "pro", "--video-references", str(primary_video)]
        for img in selected_images:
            fallback_args += ["--image-references", str(img)]
        all_refs = [primary_video, *selected_images, *selected_audios]
    else:
        selected_images = _keep_last(image_refs, SEEDANCE_MAX_REFERENCES)
        selected_audios = audio_refs[:10]
        has_refs = bool(selected_images or selected_audios)
        mode = str(route.get("mode") or "omni_reference") if has_refs else "t2v"
        api_path = (
            str(route.get("api_path") or "bytedance/seedance-2.5/reference-to-video")
            if has_refs
            else str(route.get("t2v_api_path") or "bytedance/seedance-2.5/text-to-video")
        )
        primary_args = [
            *shared,
            "--bitrate_mode", bitrate_mode,
            "--mode", mode,
            "--generate_audio", "true" if generate_audio else "false",
        ]
        for img in selected_images:
            primary_args += ["--image-references", str(img)]
        for aud in selected_audios:
            primary_args += ["--audio-references", str(aud)]
        fallback_model = str(route.get("fallback") or "grok_video_v15")
        fallback_args = list(shared)
        for img in selected_images:
            fallback_args += ["--image-references", str(img)]
        for aud in selected_audios:
            fallback_args += ["--audio-references", str(aud)]
        all_refs = [*selected_images, *selected_audios]

    return {
        "editing": editing,
        "model": str(route["model"]),
        "mode": mode,
        "api_path": api_path,
        "primary_args": primary_args,
        "fallback_model": fallback_model,
        "fallback_args": fallback_args,
        "image_references": selected_images,
        "video_references": [video_refs[0]] if editing else [],
        "audio_references": selected_audios,
        "all_references": all_refs,
    }


class HiggsfieldCLIAdapter:
    """Paid Higgsfield transport through the official CLI only.

    The CLI owns authentication and billing. This adapter only translates the
    Morpheus typed image contracts to the documented CLI job contract and
    persists the returned ``result_url`` into the caller's canonical path.
    """

    # Model ids come from the route table so the UI, docs and adapter agree.
    cast_model = HIGGSFIELD_MEDIA_ROUTES["initial_image"]["model"]
    cast_model_fallback = HIGGSFIELD_MEDIA_ROUTES["initial_image"]["fallback"]
    cast_edit_model = HIGGSFIELD_MEDIA_ROUTES["base_image_edit"]["model"]
    cast_edit_model_fallback = HIGGSFIELD_MEDIA_ROUTES["base_image_edit"]["fallback"]
    comic_model = HIGGSFIELD_MEDIA_ROUTES["comic_page"]["model"]
    prop_model = "z_image"
    location_model = HIGGSFIELD_MEDIA_ROUTES["initial_image"]["model"]
    video_model = HIGGSFIELD_MEDIA_ROUTES["video"]["model"]
    video_model_fallback = HIGGSFIELD_MEDIA_ROUTES["video"]["fallback"]
    video_edit_model = HIGGSFIELD_MEDIA_ROUTES["video_edit"]["model"]
    video_edit_mode = HIGGSFIELD_MEDIA_ROUTES["video_edit"]["mode"]
    video_edit_api_path = HIGGSFIELD_MEDIA_ROUTES["video_edit"]["api_path"]
    video_edit_fallback = HIGGSFIELD_MEDIA_ROUTES["video_edit"]["fallback"]
    video_resolution = "480p"
    video_bitrate = "standard"

    async def __aenter__(self) -> "HiggsfieldCLIAdapter":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    def locate_binary(self) -> str | None:
        # Never use `hf`: it commonly resolves to Hugging Face on this machine.
        candidate = shutil.which("higgsfield")
        if candidate:
            path = Path(candidate)
            if path.suffix.lower() in {".cmd", ".ps1"}:
                # Official npm wrapper delegates to this native binary. Resolve it
                # directly so neither shell interpolation nor wrapper grandchildren
                # are involved in OAuth cancellation.
                path = path.parent / "node_modules" / "@higgsfield" / "cli" / "vendor" / "hf.exe"
            if path.is_file():
                return str(path.resolve())
        home = Path.home()
        for fallback in (
            home / "AppData" / "Roaming" / "npm" / "node_modules" / "@higgsfield" / "cli" / "vendor" / "hf.exe",
            home / ".local" / "bin" / "higgsfield",
        ):
            if fallback.is_file():
                return str(fallback.resolve())
        return None

    def authorize_browser(self) -> dict[str, Any]:
        """Launch browser OAuth authorization via Higgsfield CLI to connect personal subscription credits."""
        binary = self.locate_binary()
        if not binary:
            return {"success": False, "message": "Higgsfield CLI executable not found."}
        try:
            # Non-blocking browser spawn
            subprocess.Popen([binary, "auth", "login"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return {
                "success": True,
                "status": "browser_launched",
                "message": "Opened Higgsfield authorization page in default web browser. Log in to connect your personal subscription credits.",
            }
        except Exception as e:
            return {"success": False, "message": f"Failed to launch browser login: {e}"}

    @staticmethod
    def _run(binary: str, args: list[str], timeout: int = 20) -> subprocess.CompletedProcess:
        # The CLI never needs input; an inherited pipe can make it wait forever.
        return subprocess.run([binary, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
            encoding="utf-8", errors="replace", timeout=timeout, shell=False,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def status(self, *, live: bool = False) -> dict[str, Any]:
        result: dict[str, Any] = {"installed": False, "authenticated": None,
            "state": "missing", "message": "Install the official @higgsfield/cli, then restart Studio.",
            "version": None, "path": None, "paid_generation_verified": False}
        binary = self.locate_binary()
        if not binary:
            return result
        try:
            version = self._run(binary, ["version"], 5)
            match = re.match(r"^higgsfield (\d+\.\d+\.\d+)\b", version.stdout.strip())
            if version.returncode != 0 or not match:
                result.update(state="unsupported", message="The installed executable did not identify as Higgsfield CLI.")
                return result
            result.update(installed=True, version=match[1], path=binary, state="unchecked",
                message="CLI installed. Check account connection or sign in through your browser.")
            if live:
                probe = self._run(binary, ["account", "status", "--json"])
                if probe.returncode == 0:
                    account = json.loads(probe.stdout)
                    if not isinstance(account, dict) or not account:
                        raise ValueError
                    result.update(authenticated=True, state="authenticated",
                        message="Account connection confirmed. Paid media generation has not been checked.")
                else:
                    # Do not return account output, OAuth URLs, or raw errors.
                    if "No workspace selected" in probe.stderr:
                        result.update(authenticated=None, state="workspace_required", exit_code=probe.returncode,
                            message="Higgsfield requires a selected billing workspace before the account check. "
                                "Use the official CLI workspace list and workspace set commands, then retry. "
                                "No media was submitted.")
                    elif "no response received" in probe.stderr:
                        result.update(authenticated=None, state="connection_failed", exit_code=probe.returncode,
                            message="Higgsfield CLI received no provider response. Check connectivity, then retry.")
                    elif re.search(r"not authenticated|session expired|unauthorized", probe.stderr, re.I):
                        result.update(authenticated=False, state="auth_required", exit_code=probe.returncode,
                            message="Higgsfield CLI authentication is required. Sign in through your browser.")
                    else:
                        result.update(authenticated=None, state="probe_failed", exit_code=probe.returncode,
                            message=f"Account check failed (CLI exit {probe.returncode}). Retry the check.")
        except subprocess.TimeoutExpired:
            result.update(state="timed_out", message="Higgsfield CLI account check timed out. Retry the check.")
        except (OSError, ValueError):
            result.update(state="probe_failed", message="Higgsfield CLI could not return a valid account check.")
        return result

    def model_catalog(self) -> Any:
        """Let local pipeline planning inspect the authenticated provider catalog.

        This is read-only; paid submission still needs the executor's durable
        intent, authorization, and recovery contract before changing transports.
        """
        status = self.status()
        if not status["installed"]:
            raise RuntimeError(status["message"])
        response = self._run(status["path"], ["model", "list", "--json"])
        if response.returncode:
            raise RuntimeError(f"Higgsfield model catalog failed (CLI exit {response.returncode}).")
        try:
            return json.loads(response.stdout)
        except ValueError:
            raise RuntimeError("Higgsfield model catalog returned invalid JSON.") from None

    def account_status(self) -> dict[str, Any]:
        status = self.status()
        if not status["installed"]:
            raise RuntimeError(status["message"])
        response = self._run(status["path"], ["account", "status", "--json"])
        if response.returncode:
            raise RuntimeError("Higgsfield account status failed (CLI exit %s)." % response.returncode)
        payload = json.loads(response.stdout)
        if not isinstance(payload, dict) or not isinstance(payload.get("credits"), (int, float)):
            raise RuntimeError("Higgsfield account status returned no reliable credit balance.")
        return {"credits": float(payload["credits"]), "subscription_plan_type": payload.get("subscription_plan_type")}

    def estimate_cost(self, *, model: str, prompt: str, extra_args: list[str] | None = None) -> dict[str, Any]:
        status = self.status()
        if not status["installed"]:
            raise RuntimeError(status["message"])
        with prompt_arg(prompt) as value:
            response = self._run(status["path"], ["generate", "cost", model, "--prompt", value, *(extra_args or []), "--json"])
        if response.returncode:
            reason = cli_reason(response)
            raise HiggsfieldProviderError(f"Higgsfield cost estimate for {model} failed (CLI exit {response.returncode})"
                                          + (f": {reason}" if reason else "."))
        payload = json.loads(response.stdout)
        if not isinstance(payload, dict) or not isinstance(payload.get("credits"), (int, float)):
            raise RuntimeError("Higgsfield cost estimate returned no reliable credit value.")
        return {"model": model, "credits": float(payload["credits"]), "approximate": False}

    def model_capabilities(self, model: str) -> dict[str, Any]:
        status = self.status()
        if not status["installed"]:
            raise RuntimeError(status["message"])
        response = self._run(status["path"], ["model", "get", model, "--json"])
        if response.returncode:
            raise RuntimeError(f"Higgsfield model capability lookup failed (CLI exit {response.returncode}).")
        payload = json.loads(response.stdout)
        if not isinstance(payload, dict):
            raise RuntimeError("Higgsfield model capability lookup returned invalid JSON.")
        return payload

    def _supported_ratios(self, model: str) -> list[str]:
        payload = self.model_capabilities(model)
        for param in payload.get("params", []):
            if isinstance(param, dict) and param.get("name") == "aspect_ratio":
                values = param.get("enum")
                if isinstance(values, list) and all(isinstance(v, str) for v in values):
                    return values
        raise RuntimeError(f"Higgsfield model {model} exposes no aspect_ratio capability.")

    @staticmethod
    def _result_url(payload: Any) -> str:
        if isinstance(payload, list):
            if len(payload) != 1:
                raise RuntimeError("Higgsfield CLI returned an unexpected job batch.")
            payload = payload[0]
        if not isinstance(payload, dict):
            raise RuntimeError("Higgsfield CLI returned a non-object job response.")
        value = payload.get("result_url")
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError("Higgsfield CLI job completed without result_url.")
        return value.strip()

    @staticmethod
    def _persist_result(result_url: str, destination: Path) -> Path:
        parsed = urlparse(result_url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(f".{destination.name}.dl")  # short: Windows paths stop at 260
        if parsed.scheme == "file":
            raw_path = unquote(parsed.path)
            if os.name == "nt" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                raw_path = raw_path[1:]
            source = Path(raw_path)
            if os.name == "nt" and parsed.netloc:
                source = Path(f"\\\\{parsed.netloc}{unquote(parsed.path)}")
            if not source.is_file():
                raise RuntimeError("Higgsfield result_url file does not exist.")
            temporary.write_bytes(source.read_bytes())
        else:
            with urlopen(result_url, timeout=120) as response, temporary.open("wb") as stream:
                stream.write(response.read())
        temporary.replace(destination)
        return destination

    def _create_image_job(self, *, model: str, prompt: str, references: list[Path], extra_args: list[str] | None = None) -> dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Official Higgsfield CLI is not installed.")
        started = time.monotonic()
        with prompt_arg(prompt) as value:
            args = ["generate", "create", model, "--prompt", value, *(extra_args or []), "--wait", "--json"]
            for reference in references:
                args.extend(["--image-references", str(reference)])
            response = self._run(binary, args, timeout=1800)
        if response.returncode:
            reason = cli_reason(response)
            raise HiggsfieldProviderError(f"Higgsfield CLI generation failed (exit {response.returncode})"
                                          + (f": {reason}" if reason else "."))
        try:
            payload = json.loads(response.stdout)
        except ValueError as exc:
            raise HiggsfieldProviderError("Higgsfield CLI generation returned invalid JSON.") from exc
        try:
            result_url = self._result_url(payload)
        except RuntimeError as exc:
            reason = cli_reason(response)
            raise HiggsfieldProviderError("Higgsfield CLI generation returned no usable result"
                                          + (f": {reason}" if reason else ".")) from exc
        normalized = payload[0] if isinstance(payload, list) else payload
        normalized["_elapsed_s"] = time.monotonic() - started
        normalized["_result_url"] = result_url
        return normalized

    def _prepare_submission(self, *, model: str, prompt: str, extra_args: list[str], destination: Path, job_key: str, duration_seconds: float | None = None) -> tuple[LocalMediaLedger, float]:
        if os.getenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") != "1":
            raise LocalMediaStateError("Explicit local media authorization is required before Higgsfield submission.")
        project_root = next((parent for parent in [destination.parent, *destination.parents] if (parent / "project.json").is_file()), None)
        if project_root is None:
            raise LocalMediaStateError("Project manifest is missing before Higgsfield submission.")
        if duration_seconds is not None and duration_seconds > agreed_video_duration_seconds(project_root):
            raise LocalMediaStateError("Requested video duration exceeds the project agreement; user scope expansion is required.")
        ledger = LocalMediaLedger(project_root)
        if job_key.startswith(("moodboard:", "cover:")):
            # Style samples and cover art may run before any chronology. They bind the agreed brief until a CHR
            # handoff replaces it.
            if ledger.handoff_kind() == "chr" and ledger.current_handoff():
                handoff = ledger.current_handoff()
            else:
                handoff = style_brief_handoff(project_root)
                if ledger.current_handoff() != handoff:
                    ledger.bind_handoff(handoff, kind="style_brief")
        else:
            handoff = ledger.current_handoff() if ledger.handoff_kind() == "chr" else ""
            if not handoff:
                raise LocalMediaStateError("A current CHR-bound local media ledger is required before Higgsfield submission.")
        quote = self.estimate_cost(model=model, prompt=prompt, extra_args=extra_args)["credits"]
        ledger.reserve(job_key, handoff_sha256=handoff, quote=quote)
        return ledger, float(quote)

    @staticmethod
    def job_signature(model: str, prompt: str, args: list[str], references: list[Path] | tuple[Path, ...] = ()) -> str:
        """The exact job: model, prompt, settings and the bytes of every input image."""
        hashed = [hashlib.sha256(Path(r).read_bytes()).hexdigest() if Path(r).is_file() else str(r) for r in references]
        return hashlib.sha256(json.dumps([model, prompt, args, hashed], ensure_ascii=False).encode("utf-8")).hexdigest()

    def _paid_result(self, destination: Path, job_key: str, signature: str, kind: str) -> Path | None:
        """A job Higgsfield finished and billed but we failed to save: fetch it again instead of paying twice."""
        project_root = next((p for p in [destination.parent, *destination.parents] if (p / "project.json").is_file()), None)
        if project_root is None:
            return None
        ledger = LocalMediaLedger(project_root)
        item = ledger.get(job_key) or {}
        for record in reversed([*(item.get("history") or []), item]):
            meta = record.get("metadata") or {}
            if record.get("status") != "failed" or meta.get("signature") != signature or not meta.get("result_url"):
                continue
            try:
                path = self._persist_result(str(meta["result_url"]), destination)
            except Exception:  # noqa: BLE001 - an expired link means rendering again
                continue
            ledger.reserve(job_key, handoff_sha256=ledger.current_handoff(), quote=0.0)
            self._complete_submission(ledger, job_key, path, 0.0, {"kind": kind, "model": meta.get("model"),
                                                                    "recovered_job_id": meta.get("job_id")})
            return path
        return None

    def render_image(self, *, model: str, prompt: str, destination: Path, job_key: str,
                     references: list[Path] | tuple[Path, ...] = (), extra_args: list[str] | None = None,
                     fallback: str | None = None, fallback_args: list[str] | None = None) -> Path:
        """One image through the CLI: reserve on the ledger, render, save, receipt.

        A rejected or failed job moves on: to ``fallback``, then down ``IMAGE_RECOVERY`` (edits stay edits),
        until one model returns an image. Local failures stop at once; they would only fail again, paid.
        The family is the primary model's: a board or edit never falls back to a text-only model.
        """
        editing = model in EDIT_MODELS or bool(references)
        if references and model not in EDIT_MODELS:
            raise ValueError(f"{job_key}: {model} renders from text only; an image made from inputs is an edit "
                             f"({' or '.join(IMAGE_RECOVERY['edit'])}).")
        if editing:
            references = _with_style_reference(destination, references)
        attempts = [(model, list(extra_args or []))] + ([(fallback, list(fallback_args or []))] if fallback else [])
        if any((m in EDIT_MODELS) != editing for m, _ in attempts):
            raise ValueError(f"{job_key}: its fallback crosses image families ({model} -> {fallback}).")
        attempts += recovery_attempts([m for m, _ in attempts], list(extra_args or []), editing=editing)
        last: Exception | None = None
        failures: list[str] = []
        kind = job_key.split(":", 1)[0]
        for attempt_model, args in attempts:
            signature = self.job_signature(attempt_model, prompt, args, references)
            recovered = self._paid_result(destination, job_key, signature, kind)
            if recovered:
                return recovered
            try:
                ledger, quote = self._prepare_submission(model=attempt_model, prompt=prompt, extra_args=args,
                                                         destination=destination, job_key=job_key)
            except HiggsfieldProviderError as exc:  # this model will not take the job; nothing was spent
                failures.append(f"{attempt_model}: {exc}")
                last = exc
                continue
            try:
                payload = self._create_image_job(model=attempt_model, prompt=prompt, references=list(references), extra_args=args)
            except HiggsfieldProviderError as exc:
                ledger.fail(job_key=job_key, error=str(exc), metadata={"model": attempt_model})
                failures.append(f"{attempt_model}: {exc}")
                last = exc
                continue
            except Exception as exc:  # local failures must not trigger another paid render
                ledger.fail(job_key=job_key, error=str(exc))
                raise
            try:
                path = self._persist_result(payload["_result_url"], destination)
            except Exception as exc:  # paid but not saved: keep the result so a retry fetches it, never re-renders it
                ledger.fail(job_key=job_key, error=str(exc), metadata={
                    "model": attempt_model, "signature": signature, "result_url": payload["_result_url"],
                    "job_id": payload.get("id")})
                raise
            self._complete_submission(ledger, job_key, path, quote, {"kind": kind, "model": attempt_model})
            return path
        raise RuntimeError(f"{job_key} could not be rendered by any model: " + " | ".join(failures or [str(last)]))

    def render_video(self, *, prompt: str, destination: Path, job_key: str,
                     references: list[Path] | tuple[Path, ...] = (),
                     duration: int,
                     video_references: list[Path] | tuple[Path, ...] = (),
                     audio_references: list[Path] | tuple[Path, ...] = ()) -> Path:
        """Render or edit one Seedance 2.5 clip at 480p economy.

        Deterministically selects ``--mode video_edit`` + ``--video-references`` (and API path
        ``bytedance/seedance-2.5/video-edit``) whenever a video ingredient is part of the
        ingredients; otherwise uses ``--mode omni_reference`` + ``--image-references``.
        """
        references = _with_style_reference(destination, references)
        spec = build_seedance_video_args(
            references=references,
            video_references=video_references,
            audio_references=audio_references,
            duration=int(duration),
            resolution=self.video_resolution,
            bitrate_mode=self.video_bitrate,
            generate_audio=True,
        )
        model = os.getenv("MORPHEUS_HIGGSFIELD_VIDEO_MODEL", spec["model"])
        selected_references = spec["all_references"]
        primary_args = spec["primary_args"]
        fallback_model = spec["fallback_model"]
        fallback_args = spec["fallback_args"]
        attempts = [(model, primary_args)]
        if model != fallback_model:
            attempts.append((fallback_model, fallback_args))
        last: Exception | None = None
        failures: list[str] = []
        kind = "video_edit" if spec["editing"] else "video"
        for attempt_model, args in attempts:
            signature = self.job_signature(attempt_model, prompt, args, selected_references)
            recovered = self._paid_result(destination, job_key, signature, kind)
            if recovered:
                return recovered
            try:
                ledger, quote = self._prepare_submission(model=attempt_model, prompt=prompt, extra_args=args,
                    destination=destination, job_key=job_key, duration_seconds=int(duration))
            except HiggsfieldProviderError as exc:  # this model will not take the job; nothing was spent
                failures.append(f"{attempt_model}: {exc}")
                last = exc
                continue
            try:
                payload = self._create_video_job(model=attempt_model, prompt=prompt, extra_args=args)
            except HiggsfieldProviderError as exc:
                ledger.fail(job_key=job_key, error=str(exc), metadata={"model": attempt_model, "mode": spec["mode"], "api_path": spec["api_path"]})
                failures.append(f"{attempt_model}: {exc}")
                last = exc
                continue
            except Exception as exc:  # local failures must not trigger another paid render
                ledger.fail(job_key=job_key, error=str(exc))
                raise
            try:
                path = self._persist_result(payload["_result_url"], destination)
            except Exception as exc:  # paid but not saved: keep the result so a retry fetches it, never re-renders it
                ledger.fail(job_key=job_key, error=str(exc), metadata={
                    "model": attempt_model, "mode": spec["mode"], "api_path": spec["api_path"],
                    "signature": signature, "result_url": payload["_result_url"],
                    "job_id": payload.get("id")})
                raise
            self._complete_submission(ledger, job_key, path, quote, {
                "kind": kind, "model": attempt_model, "mode": spec["mode"], "api_path": spec["api_path"],
            })
            return path
        raise RuntimeError(f"{job_key} could not be rendered by any model: " + " | ".join(failures or [str(last)]))

    @staticmethod
    def _complete_submission(ledger: LocalMediaLedger, job_key: str, artifact: Path, quote: float, metadata: dict[str, Any]) -> None:
        ledger.checkpoint(job_key, artifact=artifact, metadata={"quoted_credits": quote, **metadata})

    async def generate(self, inp: Any) -> CastImageOutput | LocationGridOutput:
        if isinstance(inp, (CastImageInput, LocationGridInput, FrameInput, VideoClipInput)) and os.getenv("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") != "1":
            raise LocalMediaStateError("Explicit local media authorization is required before Higgsfield submission.")
        if isinstance(inp, CastImageInput):
            destination = inp.output_path or (inp.output_dir / "cast" / "composites" / f"{inp.cast_id}_ref.png")
            references = [inp.base_image] if inp.base_image else []
            model = self.cast_edit_model if inp.base_image else os.getenv("MORPHEUS_HIGGSFIELD_CAST_MODEL", self.cast_model)
            ratio = select_reference_ratio("cast", self._supported_ratios(model))["selected"]
            extra = ["--aspect_ratio", str(inp.aspect_ratio or ratio), *quality_args(model, "reference")]
            if inp.base_image and model == "gpt_image_2_5":
                extra.insert(0, "flare")
                extra.insert(0, "--variant")
            ledger, quote = self._prepare_submission(model=model, prompt=inp.prompt, extra_args=extra, destination=destination, job_key=f"cast:{inp.cast_id}:{destination.name}")
            try:
                payload = self._create_image_job(model=model, prompt=inp.prompt, references=references, extra_args=extra)
                path = self._persist_result(payload["_result_url"], destination)
                self._complete_submission(ledger, f"cast:{inp.cast_id}:{destination.name}", path, quote, {"kind": "cast", "model": model})
            except Exception as exc:
                ledger.fail(job_key=f"cast:{inp.cast_id}:{destination.name}", error=str(exc))
                raise
            return CastImageOutput(success=True, model_used=model, elapsed_s=payload["_elapsed_s"], cast_id=inp.cast_id, image_path=path)
        if isinstance(inp, LocationGridInput):
            destination = inp.output_dir / "locations" / f"{inp.location_id}_grid.png"
            references = [inp.base_image] if inp.base_image else []
            model = self.cast_edit_model if inp.base_image else os.getenv("MORPHEUS_HIGGSFIELD_LOCATION_MODEL", self.location_model)
            ratio = select_reference_ratio("location", self._supported_ratios(model))["selected"]
            extra = ["--aspect_ratio", str(ratio), *quality_args(model, "reference")]
            if inp.base_image and model == "gpt_image_2_5":
                extra.insert(0, "flare")
                extra.insert(0, "--variant")
            ledger, quote = self._prepare_submission(model=model, prompt=inp.prompt, extra_args=extra, destination=destination, job_key=f"location:{inp.location_id}:{destination.name}")
            try:
                payload = self._create_image_job(model=model, prompt=inp.prompt, references=references, extra_args=extra)
                path = self._persist_result(payload["_result_url"], destination)
                self._complete_submission(ledger, f"location:{inp.location_id}:{destination.name}", path, quote, {"kind": "location", "model": model})
            except Exception as exc:
                ledger.fail(job_key=f"location:{inp.location_id}:{destination.name}", error=str(exc)); raise
            return LocationGridOutput(success=True, model_used=model, elapsed_s=payload["_elapsed_s"], location_id=inp.location_id, image_path=path)
        if isinstance(inp, FrameInput):
            destination = inp.output_dir / "frames" / "composed" / f"{inp.frame_id}.png"
            ratio = select_reference_ratio("location", self._supported_ratios("gpt_image_2_5"))["selected"]
            extra = ["--variant", "flare", "--aspect_ratio", str(ratio), *quality_args("gpt_image_2_5", "frame")]
            ledger, quote = self._prepare_submission(model="gpt_image_2_5", prompt=inp.prompt, extra_args=extra, destination=destination, job_key=f"frame:{inp.frame_id}:{destination.name}")
            try:
                payload = self._create_image_job(model="gpt_image_2_5", prompt=inp.prompt, references=inp.reference_images, extra_args=extra)
                path = self._persist_result(payload["_result_url"], destination)
                self._complete_submission(ledger, f"frame:{inp.frame_id}:{destination.name}", path, quote, {"kind": "frame", "model": "gpt_image_2_5"})
            except Exception as exc:
                ledger.fail(job_key=f"frame:{inp.frame_id}:{destination.name}", error=str(exc)); raise
            return FrameOutput(success=True, model_used="gpt_image_2_5", elapsed_s=payload["_elapsed_s"], frame_id=inp.frame_id, image_path=path,
                resolution="1K", refs_used=[str(p) for p in inp.reference_images])
        if isinstance(inp, VideoClipInput):
            explicit_videos = ([inp.base_video_path] if inp.base_video_path else []) + list(inp.reference_videos or [])
            combined_refs = ([inp.frame_image_path] if inp.frame_image_path else []) + list(inp.reference_images or [])
            has_video = bool(explicit_videos) or has_video_ingredient(combined_refs)
            if not has_video and (not inp.frame_image_path or not inp.frame_image_path.is_file()):
                raise ValueError("Higgsfield video requires the accepted Frame Director image.")
            destination = inp.output_dir / "video" / "clips" / f"{inp.frame_id}.mp4"
            spec = build_seedance_video_args(
                references=combined_refs,
                video_references=explicit_videos,
                duration=inp.suggested_duration,
                resolution="480p",
                bitrate_mode="standard",
                generate_audio=True,
            )
            args = spec["primary_args"]
            prompt = inp.motion_prompt.strip()
            if inp.dialogue_text.strip():
                prompt = f"{prompt}\nSpoken dialogue: {inp.dialogue_text.strip()}"
            model = os.getenv("MORPHEUS_HIGGSFIELD_VIDEO_MODEL", spec["model"])
            kind = "video_edit" if spec["editing"] else "video"
            ledger, quote = self._prepare_submission(model=model, prompt=prompt, extra_args=args, destination=destination, job_key=f"video:{inp.frame_id}:{destination.name}", duration_seconds=inp.suggested_duration)
            try:
                payload = self._create_video_job(model=model, prompt=prompt, extra_args=args)
                path = self._persist_result(payload["_result_url"], destination)
                self._complete_submission(ledger, f"video:{inp.frame_id}:{destination.name}", path, quote, {
                    "kind": kind, "model": model, "mode": spec["mode"], "api_path": spec["api_path"],
                })
            except Exception as exc:
                ledger.fail(job_key=f"video:{inp.frame_id}:{destination.name}", error=str(exc)); raise
            return VideoClipOutput(success=True, model_used="seedance_2_5", elapsed_s=payload["_elapsed_s"], frame_id=inp.frame_id,
                video_path=path, duration=inp.suggested_duration, resolution="480p", provider_url=payload["_result_url"],
                provider_receipt={"mode": spec["mode"], "api_path": spec["api_path"]})
        raise TypeError(f"Higgsfield CLI adapter does not support {type(inp).__name__}.")

    def _create_video_job(self, *, model: str, prompt: str, extra_args: list[str]) -> dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Official Higgsfield CLI is not installed.")
        started = time.monotonic()
        with prompt_arg(prompt) as value:
            response = self._run(binary, ["generate", "create", model, "--prompt", value, *extra_args, "--wait", "--json"],
                                 timeout=1800)
        if response.returncode:
            reason = cli_reason(response)
            raise HiggsfieldProviderError(f"Higgsfield CLI video generation failed (exit {response.returncode})"
                                          + (f": {reason}" if reason else "."))
        try:
            payload = json.loads(response.stdout)
        except ValueError as exc:
            raise HiggsfieldProviderError("Higgsfield CLI video generation returned invalid JSON.") from exc
        try:
            result_url = self._result_url(payload)
        except RuntimeError as exc:
            reason = cli_reason(response)
            raise HiggsfieldProviderError("Higgsfield CLI video generation returned no usable result"
                                          + (f": {reason}" if reason else ".")) from exc
        normalized = payload[0] if isinstance(payload, list) else payload
        normalized["_elapsed_s"] = time.monotonic() - started
        normalized["_result_url"] = result_url
        return normalized
