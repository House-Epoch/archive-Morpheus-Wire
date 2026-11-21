"""Project-local equivalent of package/revision/spend durable state."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from core.file_lock import advisory_path_lock


class LocalMediaStateError(RuntimeError):
    pass


def style_brief_handoff(project_root: Path) -> str:
    """Identity for a style moodboard made before any chronology exists.

    Story plates, boards and clips stay bound to the CHR handoff. A moodboard
    only borrows the agreed look, so it can be reserved against this digest.
    """
    try:
        manifest = json.loads((project_root / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LocalMediaStateError("Project manifest is unreadable before a style moodboard.") from exc
    context = (manifest.get("meta") or {}).get("conversation_context") if isinstance(manifest.get("meta"), dict) else {}
    if not isinstance(context, dict):
        context = {}
    brief = {
        "kind": "style_brief",
        "style": manifest.get("media_style") or "",
        "look": str(context.get("look") or "").strip(),
        "premise": str(context.get("synopsis") or context.get("premise") or "").strip(),
        "duration": context.get("agreed_duration_seconds"),
    }
    if not brief["look"] or not brief["premise"]:
        raise LocalMediaStateError("Record the look and synopsis before rendering a style moodboard or cover art.")
    return hashlib.sha256(json.dumps(brief, sort_keys=True).encode("utf-8")).hexdigest()


def agreed_video_duration_seconds(project_root: Path) -> float:
    """Return the persisted project duration agreement, never a credit cap."""
    try:
        context = json.loads((project_root / "project.json").read_text(encoding="utf-8")).get("meta", {}).get("conversation_context", {})
    except (OSError, ValueError, AttributeError):
        context = {}
    raw = context.get("agreed_duration_seconds") if isinstance(context, dict) else None
    try:
        value = float(raw)
    except ValueError as exc:
        raise LocalMediaStateError(
            "A persisted project video-duration agreement is required before media submission."
        ) from exc
    hard_ceiling = str(os.getenv("MORPHEUSWIRE_LOCAL_MEDIA_DURATION_LIMIT_SECONDS") or "").strip()
    if hard_ceiling:
        try:
            value = min(value, float(hard_ceiling))
        except ValueError as exc:
            raise LocalMediaStateError("The optional local media duration ceiling is invalid.") from exc
    if value <= 0:
        raise LocalMediaStateError("The project video-duration agreement must be positive.")
    return value


def _process_alive(pid: Any) -> bool:
    """Whether the process that reserved a render is still running."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _in_flight(item: dict[str, Any]) -> bool:
    """A reservation counts only while the process that made it is alive."""
    return item.get("status") == "reserved" and _process_alive(item.get("pid"))


class LocalMediaLedger:
    def __init__(self, project_dir: Path | str):
        self.root = Path(project_dir).resolve()
        self.path = self.root / "morpheus_media_ledger.json"
        self.lock = self.root / "morpheus_media_ledger.lock"

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"format": "morpheus.local_media_ledger/v1", "revision": 0, "handoff_sha256": "", "items": {}, "reservations": {}}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LocalMediaStateError("Local media ledger is unreadable; refusing media work.") from exc
        if not isinstance(value, dict) or value.get("format") != "morpheus.local_media_ledger/v1":
            raise LocalMediaStateError("Local media ledger has an invalid contract.")
        return value

    def _save(self, value: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def bind_handoff(self, handoff_sha256: str, *, kind: str = "chr") -> dict[str, Any]:
        if kind not in {"chr", "style_brief"}:
            raise LocalMediaStateError(f"Unknown media handoff kind: {kind}")
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            previous = state.get("handoff_sha256")
            if previous and previous != handoff_sha256:
                # The story moved on. Finished media stays on record under the
                # revision it was made for; a render still in flight blocks the move.
                if any(_in_flight(item) for item in state["items"].values()):
                    raise LocalMediaStateError("A render is still in progress for the previous story; wait for it to finish.")
                state.setdefault("previous_handoffs", []).append(previous)
            state["handoff_sha256"] = handoff_sha256
            state["handoff_kind"] = kind
            state["revision"] = int(state.get("revision", 0)) + 1
            self._save(state)
            return state

    def reserve(self, item_id: str, *, handoff_sha256: str, quote: float, cap: float | None = None,
                metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            if state.get("handoff_sha256") != handoff_sha256:
                raise LocalMediaStateError("Media reservation rejected for stale CHR handoff.")
            item = state["items"].get(item_id)
            if item and _in_flight(item):
                raise LocalMediaStateError(f"Media item already reserved: {item_id}")
            # Rendering something again is a new spend; earlier results stay on record.
            history = [*(item.get("history") or []), {k: v for k, v in item.items() if k != "history"}] if item else []
            item = {"item_id": item_id, "quote": float(quote), "status": "reserved", "handoff_sha256": handoff_sha256, "pid": os.getpid(),
                    **({"metadata": metadata} if metadata is not None else {}),
                    **({"history": history} if history else {})}
            state["items"][item_id] = item
            self._save(state)
            return item

    def current_handoff(self) -> str:
        with advisory_path_lock(self.lock, timeout_seconds=0):
            return str(self._load().get("handoff_sha256") or "")

    def get(self, item_id: str) -> dict[str, Any] | None:
        """Return a snapshot of one ledger item for safe resume decisions."""
        with advisory_path_lock(self.lock, timeout_seconds=0):
            item = self._load().get("items", {}).get(item_id)
            return json.loads(json.dumps(item)) if isinstance(item, dict) else None

    def items_snapshot(self) -> dict[str, dict[str, Any]]:
        """Return a detached snapshot of the ledger items for reconciliation decisions."""
        with advisory_path_lock(self.lock, timeout_seconds=0):
            items = self._load().get("items", {})
            return json.loads(json.dumps(items)) if isinstance(items, dict) else {}

    def handoff_kind(self) -> str:
        """``chr`` once the chronology is bound. Older ledgers with only a hash are chronology bindings."""
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            if not state.get("handoff_sha256"):
                return ""
            return str(state.get("handoff_kind") or "chr")

    def checkpoint(self, item_id: str, *, artifact: Path, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            item = state["items"].get(item_id)
            if not item or item.get("status") not in {"reserved", "completed"}:
                raise LocalMediaStateError(f"Artifact checkpoint has no reservation: {item_id}")
        if not artifact.is_file() or artifact.stat().st_size <= 0:
            raise LocalMediaStateError(f"Cannot checkpoint missing or empty artifact: {item_id}")
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            item = state["items"].get(item_id)
            item.update({"status": "completed", "artifact": str(artifact.relative_to(self.root).as_posix()), "artifact_sha256": digest, "metadata": metadata or {}})
            self._save(state)
            return item

    def fail(self, *, job_key: str, error: str, metadata: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Record that a reserved render did not produce its artifact."""
        with advisory_path_lock(self.lock, timeout_seconds=0):
            state = self._load()
            item = state["items"].get(job_key)
            if not item:
                return None
            item.update({"status": "failed", "error": str(error)[:1000]})
            if metadata is not None:
                item["metadata"] = metadata
            self._save(state)
            return item
