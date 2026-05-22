"""Stable reference IDs, JSONL ledger, idempotency — Plan §B.2 / §3.9.3 / §3.9.5.

The store gives every reference image a deterministic ID computed from the
entity tag plus a variant descriptor, persists a JSONL ledger of every
generated reference, and enforces idempotency: re-running phase 4 against an
unchanged outline produces zero new images.

Invalidation triggers (§3.9.5):
    * The entity record's fields change (cast hair color, prop description, ...)
    * The WORLD context shifts (era / advancement / capabilities / principles)
    * The media_style label changes

We compute a SHA-256 digest over the variant's fully-resolved record plus the
WORLD slice plus the media_style at request emission time. The ledger records
``{id, digest, image_path, image_url, created_at, status}``. On re-run, the
store hits cache when ``(id, digest)`` match an existing entry.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from pipeline.morpheus_pipeline.reference_targets import (
    CastVariantTarget,
    LocationTarget,
    PropBaseTarget,
    PropStateTarget,
    ReferenceTarget,
    SubLocationTarget,
    _physics_principles,
)

logger = logging.getLogger(__name__)

LEDGER_FILENAME = "index.jsonl"
MANIFEST_FILENAME = "manifest.json"

# ─── Stable IDs (§3.9.3) ─────────────────────────────────────────────────────


def stable_id(target: ReferenceTarget) -> str:
    """Deterministic ``ref:{entity_type}:{entity_tag}:{variant_descriptor}``.

    Examples:
        ref:cast:MEI:default_age:STATE_BRIDAL_RED
        ref:cast:BRUCE_WAYNE:AGE_12:STATE_OPERA_NIGHT
        ref:location:LU_XIAN_PAVILION
        ref:sublocation:PAVILION_MAIN_HALL
        ref:prop:LETTER:base
        ref:prop:LETTER:STATE_TORN
    """
    if isinstance(target, CastVariantTarget):
        return f"ref:cast:{target.entity_tag}:{target.active_age}:{target.state.tag}"
    if isinstance(target, LocationTarget):
        return f"ref:location:{target.entity_tag}"
    if isinstance(target, SubLocationTarget):
        return f"ref:sublocation:{target.entity_tag}"
    if isinstance(target, PropBaseTarget):
        return f"ref:prop:{target.entity_tag}:base"
    if isinstance(target, PropStateTarget):
        return f"ref:prop:{target.entity_tag}:{target.state.tag}"
    raise TypeError(f"Unsupported target type for stable_id: {type(target).__name__}")


# ─── Digest (§3.9.5) ─────────────────────────────────────────────────────────


def _serialize_target_for_digest(target: ReferenceTarget) -> dict[str, Any]:
    """Reduce a target to its appearance-bearing fields. The digest is taken
    over this projection so cosmetic changes to unrelated fields (a story-side
    field that doesn't shape the image) do not invalidate the cache."""
    if isinstance(target, CastVariantTarget):
        return {
            "kind": "cast",
            "tag": target.entity_tag,
            "species": target.species.tag if target.species else "HUMAN",
            "species_anatomy": target.species.anatomy if target.species else "baseline_human",
            "gender": target.cast.gender,
            "eye_color": target.cast.eye_color,
            "hair_color": target.resolved_hair_color,
            "hair_length": target.resolved_hair_length,
            "age": target.resolved_age,
            "summary": target.resolved_summary,
            "height": target.resolved_height,
            "build": target.resolved_build,
            "state": {
                "tag": target.state.tag,
                "when": target.state.when,
                "head": target.state.head,
                "top": target.state.top,
                "bottom": target.state.bottom,
                "footware": target.state.footware,
                "condition": target.state.condition,
            },
        }
    if isinstance(target, LocationTarget):
        return {
            "kind": "location",
            "tag": target.entity_tag,
            "visual_description": target.location.visual_description,
        }
    if isinstance(target, SubLocationTarget):
        return {
            "kind": "sublocation",
            "tag": target.entity_tag,
            "parent_location": target.parent_location.tag,
            "parent_visual_description": target.parent_location.visual_description,
            "description": target.sub.description,
            "north_view": target.sub.north_view,
            "east_view": target.sub.east_view,
            "south_view": target.sub.south_view,
            "west_view": target.sub.west_view,
            "landmarks": [
                {
                    "tag": lm.tag,
                    "visual_description": lm.visual_description,
                    "wall_or_floor": lm.wall_or_floor,
                    "fixed_or_movable": lm.fixed_or_movable,
                }
                for lm in target.sub.landmarks
            ],
        }
    if isinstance(target, PropBaseTarget):
        return {
            "kind": "prop_base",
            "tag": target.entity_tag,
            "visual_description": target.prop.visual_description,
        }
    if isinstance(target, PropStateTarget):
        return {
            "kind": "prop_state",
            "tag": target.entity_tag,
            "base_visual_description": target.prop.visual_description,
            "state": {
                "tag": target.state.tag,
                "when": target.state.when,
                "visual_description": target.state.visual_description,
            },
        }
    raise TypeError(f"Unsupported target type for digest: {type(target).__name__}")


def _world_slice_for_target(target: ReferenceTarget, world: Any) -> dict[str, Any]:
    """Match the principle-relevance filter the request builder applies.

    Cast: all principles. Location / sub-location / prop: physics-affecting only.
    """
    if isinstance(target, CastVariantTarget):
        principles = [(p.tag, p.description) for p in world.principles]
    else:
        principles = [(p.tag, p.description) for p in _physics_principles(world)]
    return {
        "era": world.era,
        "advancement": world.advancement,
        "capabilities": world.capabilities,
        "principles": principles,
    }


def record_digest(target: ReferenceTarget, world: Any, media_style: str) -> str:
    """SHA-256 over (target projection + relevant WORLD slice + media_style)."""
    payload = {
        "target": _serialize_target_for_digest(target),
        "world": _world_slice_for_target(target, world),
        "media_style": media_style,
    }
    blob = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


# ─── Ledger model ────────────────────────────────────────────────────────────


@dataclass
class ReferenceLedgerEntry:
    id: str = ""
    digest: str = ""
    kind: str = ""
    entity_tag: str = ""
    variant_descriptor: str = ""
    image_path: str = ""
    image_url: str = ""
    created_at: str = ""
    status: str = ""  # ok | failed | pending | stale | service_unavailable
    error: str = ""
    request_dsl_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "digest": self.digest,
            "kind": self.kind,
            "entity_tag": self.entity_tag,
            "variant_descriptor": self.variant_descriptor,
            "image_path": self.image_path,
            "image_url": self.image_url,
            "created_at": self.created_at,
            "status": self.status,
            "error": self.error,
            "request_dsl_path": self.request_dsl_path,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ReferenceLedgerEntry":
        return cls(
            id=str(payload.get("id") or ""),
            digest=str(payload.get("digest") or ""),
            kind=str(payload.get("kind") or ""),
            entity_tag=str(payload.get("entity_tag") or ""),
            variant_descriptor=str(payload.get("variant_descriptor") or ""),
            image_path=str(payload.get("image_path") or ""),
            image_url=str(payload.get("image_url") or ""),
            created_at=str(payload.get("created_at") or ""),
            status=str(payload.get("status") or ""),
            error=str(payload.get("error") or ""),
            request_dsl_path=str(payload.get("request_dsl_path") or ""),
        )


@dataclass
class ReferenceStore:
    """JSONL-backed ledger at ``morpheus/references/index.jsonl``.

    Concurrency: the store is single-process. We take a process-local lock on
    the append path; cross-process write races are out of scope (Morpheus is
    one orchestrator per job).
    """

    root: Path
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _by_id: dict[str, ReferenceLedgerEntry] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._load()

    @property
    def ledger_path(self) -> Path:
        return self.root / LEDGER_FILENAME

    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST_FILENAME

    def _load(self) -> None:
        path = self.ledger_path
        if not path.exists():
            return
        try:
            with path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    entry = ReferenceLedgerEntry.from_dict(json.loads(line))
                    if entry.id:
                        # Last write wins — newer entries supersede older
                        # versions of the same ID (e.g. after a stale digest
                        # triggered regeneration).
                        self._by_id[entry.id] = entry
        except Exception:
            logger.warning("reference_store_load_failed path=%s", path, exc_info=True)

    def lookup(self, id_: str) -> Optional[ReferenceLedgerEntry]:
        return self._by_id.get(id_)

    def is_fresh(self, id_: str, digest: str) -> bool:
        """True iff a prior entry with this ID exists AND its digest matches AND
        the prior image is still on disk. Stale → regenerate."""
        entry = self._by_id.get(id_)
        if entry is None or entry.digest != digest or entry.status != "ok":
            return False
        if not entry.image_path:
            return False
        path = Path(entry.image_path)
        if not path.is_absolute():
            path = self.root / path
        return path.exists()

    def mark_stale(self, id_: str, reason: str) -> None:
        entry = self._by_id.get(id_)
        if entry is None:
            return
        entry.status = "stale"
        entry.error = reason
        self._append(entry)

    def upsert(self, entry: ReferenceLedgerEntry) -> None:
        if not entry.created_at:
            entry.created_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._by_id[entry.id] = entry
            self._append(entry)

    def _append(self, entry: ReferenceLedgerEntry) -> None:
        line = json.dumps(entry.to_dict(), default=str, ensure_ascii=False)
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def all_entries(self) -> Iterator[ReferenceLedgerEntry]:
        return iter(self._by_id.values())

    def write_manifest(self) -> Path:
        """Aggregate the current ledger state into ``manifest.json`` — the file
        downstream phases consume to resolve stable IDs to image paths."""
        manifest = {
            "schema_version": "morpheus_reference_manifest/v2",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "references": {
                entry.id: {
                    "kind": entry.kind,
                    "entity_tag": entry.entity_tag,
                    "variant_descriptor": entry.variant_descriptor,
                    "digest": entry.digest,
                    "image_path": entry.image_path,
                    "image_url": entry.image_url,
                    "status": entry.status,
                }
                for entry in self._by_id.values()
            },
        }
        path = self.manifest_path
        path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def status_summary(self) -> dict[str, int]:
        counts: dict[str, int] = {"ok": 0, "failed": 0, "stale": 0, "pending": 0, "service_unavailable": 0}
        for entry in self._by_id.values():
            counts[entry.status] = counts.get(entry.status, 0) + 1
        counts["total"] = len(self._by_id)
        return counts


def variant_descriptor(target: ReferenceTarget) -> str:
    """The piece after the entity_tag in the stable ID, useful for manifest
    rendering and for naming on-disk artifacts."""
    if isinstance(target, CastVariantTarget):
        return f"{target.active_age}:{target.state.tag}"
    if isinstance(target, (LocationTarget,)):
        return "base"
    if isinstance(target, SubLocationTarget):
        return "base"
    if isinstance(target, PropBaseTarget):
        return "base"
    if isinstance(target, PropStateTarget):
        return target.state.tag
    return "base"


__all__ = [
    "LEDGER_FILENAME",
    "MANIFEST_FILENAME",
    "ReferenceLedgerEntry",
    "ReferenceStore",
    "record_digest",
    "stable_id",
    "variant_descriptor",
]
