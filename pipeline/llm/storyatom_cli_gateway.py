"""Explicit local HTTP transport from Story Atom to one selected provider CLI.

Story Atom keeps its normal wave prompts, JSON parser, authoring receipts, Store
writer, package pass and readiness gates. This loopback endpoint only adapts the
existing OpenAI-compatible transport to a selected local CLI process.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from pipeline.llm.local_cli_adapters import (
    StoryAtomCLIError,
    _agy_log_debug,
    _storyatom_context_dirs,
    run_storyatom_agy,
    run_storyatom_cli,
    run_storyatom_codex,
)

logger = logging.getLogger("morpheus.llm.storyatom_cli_gateway")
MAX_BODY_BYTES = 16 * 1024 * 1024
# One JSON line per CLI call, beside the Story Atom sandboxes (<project>/story_atom/).
TELEMETRY_DIR = "telemetry"
TELEMETRY_FILE = "cli_calls.jsonl"


_AGENT_MARKER = re.compile(r"^STORYATOM-AGENT:\s*(?P<agent>[\w.-]+)@(?P<wave>[\w.]+)\s*$", re.M)


def _pack_reads(context_dirs: list[Path], call_id: str, since: float) -> tuple[int, int]:
    """(queries, characters returned) for this call's reads of its context packs.

    Queries are matched on the call id the gateway put in the CLI's environment; a
    log line without one (an older query tool) counts when it is newer than `since`.
    """
    count = chars = 0
    for folder in context_dirs:
        try:
            lines = (folder / "queries.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
                tagged = rec.get("call_id")
                if tagged == call_id or (not tagged and float(rec.get("ts", 0)) >= since):
                    count += 1
                    chars += int(rec.get("out_chars") or 0)
            except (ValueError, AttributeError, TypeError):
                continue
    return count, chars


def _record_call(working_directory: str, record: dict[str, Any]) -> None:
    """Append one call's telemetry; never let telemetry break a call."""
    logger.info("storyatom_cli_call %s", json.dumps(record, ensure_ascii=False))
    if not working_directory:
        return
    try:
        folder = Path(working_directory) / TELEMETRY_DIR
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / TELEMETRY_FILE).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        logger.warning("storyatom_cli_gateway could not write telemetry", exc_info=True)

_MIME_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
}


def _find_matching_project_image(working_directory: str, raw_bytes: bytes, digest: str) -> Path | None:
    """If the base64 image matches an existing file in the project or sandbox, return its real path."""
    if not working_directory:
        return None
    base = Path(working_directory)
    roots = [base]
    for parent in base.parents:
        if (parent / "project.json").is_file() or (parent / "project_manifest.json").is_file():
            roots.insert(0, parent)
            break
    target_size = len(raw_bytes)
    seen: set[Path] = set()
    for root in roots:
        for folder_name in ("references", "source_files", "cast", "locations", "props", "frames", "."):
            folder = root if folder_name == "." else root / folder_name
            if not folder.is_dir():
                continue
            try:
                candidates = folder.rglob("*") if folder_name != "." else folder.glob("*")
                for cand in candidates:
                    if cand in seen or not cand.is_file():
                        continue
                    seen.add(cand)
                    if cand.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                        continue
                    if cand.stat().st_size == target_size and hashlib.sha256(cand.read_bytes()).hexdigest() == digest:
                        return cand.resolve()
            except OSError:
                continue
    return None


def _materialize_image_part(part: dict[str, Any], working_directory: str, index: int) -> Path | None:
    """Translate an OpenAI image part (data URI, file:// URI, or path) into a local image file path."""
    raw_url = ""
    img_field = part.get("image_url") or part.get("input_image") or part.get("image")
    if isinstance(img_field, dict):
        raw_url = str(img_field.get("url") or img_field.get("path") or "").strip()
    elif isinstance(img_field, str):
        raw_url = img_field.strip()
    else:
        raw_url = str(part.get("url") or part.get("path") or "").strip()

    if not raw_url:
        return None

    if raw_url.startswith("data:"):
        header, _, b64_data = raw_url.partition(",")
        if not b64_data:
            return None
        mime_match = re.match(r"^data:([^;]+)", header, re.I)
        mime = (mime_match.group(1).lower() if mime_match else "image/png").strip()
        ext = _MIME_EXT.get(mime, "png")
        try:
            raw_bytes = base64.b64decode(b64_data)
        except Exception:
            return None
        digest = hashlib.sha256(raw_bytes).hexdigest()
        existing = _find_matching_project_image(working_directory, raw_bytes, digest)
        if existing is not None:
            return existing
        base_dir = Path(working_directory).resolve() if working_directory else Path(tempfile.gettempdir())
        out_dir = base_dir / ".storyatom_cli_images"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"reference_{index:02d}_{digest[:12]}.{ext}"
        if not out_path.is_file():
            out_path.write_bytes(raw_bytes)
        return out_path.resolve()

    if raw_url.startswith("file://"):
        parsed = urlparse(raw_url)
        raw_path = unquote(parsed.path)
        if os.name == "nt" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
            raw_path = raw_path[1:]
        cand = Path(raw_path)
        return cand.resolve() if cand.exists() else cand

    cand = Path(raw_url)
    if not cand.is_absolute() and working_directory:
        rel_cand = (Path(working_directory) / cand).resolve()
        if rel_cand.exists():
            return rel_cand
    return cand.resolve() if cand.exists() else cand


# Story Atom's shared emit mandate: nodes are identified by cid; creative
# fields remain unrestricted and are validated by the owning agent contract.
STORYATOM_EMIT_SCHEMA = {
    "type": "object", "required": ["nodes", "edges"],
    # Agents may publish contract-specific coverage/dangling metadata.
    "additionalProperties": True,
    "properties": {
        "nodes": {"type": "array", "items": {"type": "object", "required": ["cid"],
            "properties": {"cid": {"type": "string"}}, "additionalProperties": True}},
        "edges": {"type": "array", "items": {"type": "object"}},
    },
}


def _emit_schema_for_call(user: str) -> dict[str, Any]:
    """Carry the producer's published namespace into native schema mode.

    Story Atom derives this role anchor from its canonical agent contract.
    Do not rewrite identifiers or supply any authored node content.
    """
    if "**What is yours.** You mint nothing and you have no prefix. You patch" in user:
        return {"type": "object", "required": ["patches"],
            "additionalProperties": True, "properties": {
                "patches": {"type": "array", "items": {"type": "object"}}}}
    schema = copy.deepcopy(STORYATOM_EMIT_SCHEMA)
    # The location contract makes the parent edge load-bearing for every
    # sublocation. Keep the provider from returning a structurally incomplete
    # node that the Story Atom writer must refuse after paid inference. The
    # exact parent cid remains semantic validator work; this boundary enforces
    # the presence and shape of the required edge field.
    if "LOCATION AGENT" in user and "subloc_" in user and "belongs_to" in user:
        node_schema = schema["properties"]["nodes"]["items"]
        node_schema["properties"]["edges"] = {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["to", "type"],
                "properties": {
                    "to": {"type": "string", "pattern": "^loc_"},
                    "type": {"const": "belongs_to"},
                },
                "additionalProperties": True,
            },
        }
        node_schema["allOf"] = [{
            "if": {"properties": {"cid": {"pattern": "^subloc_"}}},
            "then": {"required": ["edges"]},
        }]
    anchor = re.search(r"\*\*What is yours\.\*\* You mint in ([^\n]+?) and nowhere else\.", user)
    if anchor:
        namespaces = re.findall(r"`([a-z][a-z0-9_]*_)`", anchor.group(1))
        if namespaces:
            schema["properties"]["nodes"]["items"]["properties"]["cid"]["pattern"] = (
                "^(?:" + "|".join(re.escape(value) for value in namespaces) + ")"
            )
    return schema


class StoryAtomCLIGateway:
    def __init__(
        self,
        *,
        provider_id: str,
        model_id: str,
        reasoning_effort: str,
        run_id: str,
        config_revision: int = 0,
        selection_source: str = "global_config",
        configured_selection: dict[str, str] | None = None,
        working_directory: str = "",
        call_timeout_seconds: float = 900.0,
    ) -> None:
        self.provider_id = provider_id
        self.model_id = model_id
        self.reasoning_effort = reasoning_effort
        self.run_id = run_id
        self.config_revision = int(config_revision)
        self.selection_source = selection_source
        self.configured_selection = dict(configured_selection or {})
        self.working_directory = working_directory
        self.call_timeout_seconds = call_timeout_seconds
        self.token = secrets.token_urlsafe(32)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("Story Atom CLI gateway has not started")
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def start(self) -> "StoryAtomCLIGateway":
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "MorpheusStoryAtomCLIGateway/1"

            def log_message(self, fmt: str, *args: Any) -> None:
                logger.info("storyatom_cli_gateway " + fmt, *args)

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    self.wfile.write(encoded)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self) -> None:
                if self.path != "/v1/chat/completions":
                    self._send(404, {"error": {"message": "Unknown local CLI route."}})
                    return
                if self.headers.get("Authorization") != f"Bearer {owner.token}":
                    self._send(401, {"error": {"message": "Local CLI gateway token rejected."}})
                    return
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    size = 0
                if size <= 0 or size > MAX_BODY_BYTES:
                    self._send(413, {"error": {"message": "Request body is empty or exceeds the local CLI limit."}})
                    return
                try:
                    request = json.loads(self.rfile.read(size))
                except Exception:
                    self._send(400, {"error": {"message": "Request body is invalid JSON."}})
                    return
                messages = request.get("messages")
                if not isinstance(messages, list):
                    self._send(400, {"error": {"message": "Messages must be an array."}})
                    return
                system = "\n\n".join(
                    str(message.get("content") or "") for message in messages
                    if isinstance(message, dict) and message.get("role") == "system"
                )
                user_parts: list[str] = []
                image_paths: list[Path] = []
                for message in messages:
                    if not isinstance(message, dict) or message.get("role") != "user":
                        continue
                    content = message.get("content") or ""
                    if isinstance(content, list):
                        for part in content:
                            if not isinstance(part, dict):
                                continue
                            part_type = str(part.get("type") or "")
                            if part_type in {"text", "input_text"}:
                                text_val = str(part.get("text") or "")
                                if text_val:
                                    user_parts.append(text_val)
                            elif part_type in {"image_url", "input_image", "image"} or "image_url" in part:
                                img_path = _materialize_image_part(part, owner.working_directory, len(image_paths) + 1)
                                if img_path is not None:
                                    image_paths.append(img_path)
                                    user_parts.append(f"[Reference image {len(image_paths)} path: {img_path.as_posix()}]")
                            elif "text" in part:
                                user_parts.append(str(part.get("text") or ""))
                    else:
                        user_parts.append(str(content))
                call_id = str(uuid.uuid4())
                created = int(time.time())
                joined_user = "\n\n".join(user_parts)
                context_dirs = _storyatom_context_dirs(joined_user)
                # The agent and wave come from the prompt's marker (file delivery) or, for a
                # call sent as the unchanged inline payload, from the engine's call header.
                agent_match = _AGENT_MARKER.search(joined_user) or _AGENT_MARKER.search(
                    "STORYATOM-AGENT: " + str(self.headers.get("X-StoryAtom-Call") or ""))
                call_env = {"STORYATOM_CALL_ID": call_id,
                            "STORYATOM_CALL_AGENT": agent_match.group("agent") if agent_match else ""}
                started_at = time.time()
                telemetry: dict[str, Any] = {
                    "ts": started_at,
                    "run_id": owner.run_id,
                    "call_id": call_id,
                    "provider": owner.provider_id,
                    "model": owner.model_id,
                    "effort": owner.reasoning_effort,
                    "system_chars": len(system),
                    "user_chars": len(joined_user),
                    "images": len(image_paths),
                    "delivery": "files" if context_dirs else "inline",
                    "context_dirs": [p.as_posix() for p in context_dirs],
                    "agent": agent_match.group("agent") if agent_match else None,
                    "wave": agent_match.group("wave") if agent_match else None,
                }
                logger.info(
                    "provider_call_started run_id=%s invocation_id=%s provider_id=%s model_id=%s images=%d stage=story_atom_outline",
                    owner.run_id, call_id, owner.provider_id, owner.model_id, len(image_paths),
                )
                _agy_log_debug("StoryAtomCLIGateway", f"Gateway received chat request (run_id={owner.run_id}, call_id={call_id})", {
                    "provider_id": owner.provider_id,
                    "model_id": owner.model_id,
                    "reasoning_effort": owner.reasoning_effort,
                    "user_parts_count": len(user_parts),
                    "image_paths": [p.as_posix() for p in image_paths],
                    "user_text_len": sum(len(p) for p in user_parts),
                })
                try:
                    if owner.provider_id == "codex":
                        result = run_storyatom_codex(
                            model_id=owner.model_id,
                            reasoning_effort=owner.reasoning_effort,
                            system=system,
                            user="\n\n".join(user_parts),
                            timeout_seconds=owner.call_timeout_seconds,
                            cancelled=threading.Event(),
                            working_directory=Path(owner.working_directory) if owner.working_directory else None,
                            images=image_paths,
                            call_env=call_env,
                        )
                    elif owner.provider_id in ("agy", "antigravity"):
                        result = run_storyatom_agy(
                            model_id=owner.model_id,
                            reasoning_effort=owner.reasoning_effort,
                            system=system,
                            user="\n\n".join(user_parts),
                            timeout_seconds=owner.call_timeout_seconds,
                            cancelled=threading.Event(),
                            working_directory=Path(owner.working_directory) if owner.working_directory else None,
                            response_schema=_emit_schema_for_call("\n\n".join(user_parts)),
                            images=image_paths,
                            call_env=call_env,
                        )
                    else:
                        # Claude Code, Grok or Kimi: whichever model the studio has selected.
                        result = run_storyatom_cli(
                            provider_id=owner.provider_id,
                            model_id=owner.model_id,
                            reasoning_effort=owner.reasoning_effort,
                            system=system,
                            user="\n\n".join(user_parts),
                            timeout_seconds=owner.call_timeout_seconds,
                            cancelled=threading.Event(),
                            working_directory=Path(owner.working_directory) if owner.working_directory else None,
                            images=image_paths,
                            call_env=call_env,
                        )
                    _agy_log_debug("StoryAtomCLIGateway", f"Gateway provider call succeeded (call_id={call_id})", {
                        "elapsed_ms": result.elapsed_ms,
                        "invocation_id": result.invocation_id,
                        "content_length": len(result.content),
                    })
                    try:
                        json.loads(result.content, strict=False)
                    except json.JSONDecodeError as exc:
                        raise StoryAtomCLIError(f"Selected CLI returned invalid JSON: {exc}") from exc
                    telemetry.update({
                        "status": "ok",
                        "elapsed_ms": result.elapsed_ms,
                        "output_chars": len(result.content),
                        "input_tokens": result.input_tokens,
                        "output_tokens": result.output_tokens,
                        "actual_model": result.actual_model_id,
                        "tool_calls": result.tool_calls,
                        "tool_commands": list(result.tool_commands[:12]),
                    })
                    telemetry["pack_queries"], telemetry["read_chars"] = _pack_reads(context_dirs, call_id, started_at)
                    _record_call(owner.working_directory, telemetry)
                    usage = {
                        "prompt_tokens": result.input_tokens,
                        "completion_tokens": result.output_tokens,
                        "total_tokens": (result.input_tokens or 0) + (result.output_tokens or 0),
                        "storyatom_cli": {
                            "run_id": owner.run_id,
                            "config_revision": owner.config_revision,
                            "selection_source": owner.selection_source,
                            "configured_selection": owner.configured_selection,
                            "invocation_id": result.invocation_id,
                            "provider_id": result.provider_id,
                            "requested_model_id": result.requested_model_id,
                            "actual_model_id": result.actual_model_id,
                            "model_identity_source": result.model_identity_source,
                            "selected_reasoning_effort": owner.reasoning_effort,
                            "actual_reasoning_effort": owner.reasoning_effort,
                            "cli_version": result.cli_version,
                            "elapsed_ms": result.elapsed_ms,
                            "completion_status": result.completion_status,
                            "sandbox_policy": result.sandbox_policy,
                            "approval_policy": result.approval_policy,
                            "cost_status": "subscription_quota_cost_not_available_from_cli",
                        },
                    }
                    self._send(200, {
                        "id": f"chatcmpl-{result.invocation_id}",
                        "object": "chat.completion",
                        "created": created,
                        "model": result.actual_model_id,
                        "choices": [{
                            "index": 0,
                            "message": {"role": "assistant", "content": result.content},
                            "finish_reason": "stop",
                        }],
                        "usage": usage,
                    })
                except StoryAtomCLIError as exc:
                    telemetry.update({"status": exc.state or "failed", "error": str(exc)[:500],
                                      "elapsed_ms": round((time.time() - started_at) * 1000)})
                    telemetry["pack_queries"], telemetry["read_chars"] = _pack_reads(context_dirs, call_id, started_at)
                    _record_call(owner.working_directory, telemetry)
                    code = {"auth_required": 401, "unavailable": 503, "cancelled": 499, "timed_out": 504}.get(exc.state, 422)
                    self._send(code, {"error": {"message": str(exc), "state": exc.state, "run_id": owner.run_id, "invocation_id": call_id}})
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    logger.warning("storyatom_cli_gateway client disconnected before response could be sent run_id=%s invocation_id=%s", owner.run_id, call_id)
                except Exception as exc:  # noqa: BLE001 - preserve a typed local failure
                    telemetry.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"[:500],
                                      "elapsed_ms": round((time.time() - started_at) * 1000)})
                    _record_call(owner.working_directory, telemetry)
                    logger.exception("storyatom_cli_gateway_call_failed run_id=%s invocation_id=%s", owner.run_id, call_id)
                    self._send(502, {"error": {"message": f"Selected CLI call failed: {type(exc).__name__}", "run_id": owner.run_id, "invocation_id": call_id}})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="storyatom-cli-gateway", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        server = self._server
        self._server = None
        if server is None:
            return
        server.shutdown()
        server.server_close()
        if self._thread:
            self._thread.join(timeout=3)

    def __enter__(self) -> "StoryAtomCLIGateway":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
