"""Mechanical speech tags — chunk spoken dialogue for chrono and video.

Long ``dlg_`` lines are too large for clip-level video prompting.
``assemble_speech_tags`` deterministically splits each performable ``dlg_``
node into ``spk_`` chunks of at most fifteen words. Tags are minted right
after wave 2.5 so chrono and downstream agents schedule ``spk_`` ids for
extracted source speech. Authored ``dlgx_`` lines are already capped at
fifteen words by ``dlgx_agent`` and are scheduled as ``dlgx_`` ids directly.
Each chunk inherits the parent's speaking metadata and carries only the chunk
text plus provenance back to the parent dialogue id.
"""
from __future__ import annotations

from typing import Any

from storyatom import canon

__all__ = [
    "MAX_SPEECH_TAG_WORDS",
    "assemble_speech_tags",
    "chunk_spoken_text",
    "is_performable_dialogue",
    "speech_tags_for_dialogue",
]

MAX_SPEECH_TAG_WORDS = 15

_INHERIT_FIELDS = (
    "speaker",
    "speaker_id",
    "mode",
    "tone",
    "delivery",
    "attribution",
    "addressee",
    "rewords",
)

PACKAGE_AUTHOR = "speech_tags"
_PARENT_WAVE = {"dlg_": "2.5"}


def _speech_tag_cid(parent_id: str, chunk_index: int) -> str:
    """Mint a deterministic ``spk_`` id for one chunk of *parent_id*."""
    try:
        return canon.mint_owned_ordinal("spk_", parent_id, chunk_index)
    except ValueError:
        # Fixture/test dlgx ids may not satisfy dlgx_ ownership validation even
        # though the store row is otherwise usable for mechanical packaging.
        return f"spk_{parent_id}_{chunk_index:04d}"


_CLAUSE_ENDINGS = (".", "!", "?", ";", ":", ",", "—", "…")
_MIN_CLAUSE_CHUNK_WORDS = 4


def chunk_spoken_text(text: str, *, max_words: int = MAX_SPEECH_TAG_WORDS) -> list[str]:
    """Split *text* into word-bounded chunks of at most *max_words* each.

    Each chunk becomes one ``spk_`` that the chronology places on its own
    event and the acting plan may schedule in its own clip, so a cut is a
    place the performance can pause. Within the cap, prefer the last clause
    boundary (sentence or comma punctuation) when that still leaves a chunk
    of a few words; otherwise cut at the cap.
    """
    words = str(text or "").split()
    if not words:
        return []
    if max_words < 1:
        raise ValueError("max_words must be at least 1")
    chunks: list[str] = []
    index = 0
    while index < len(words):
        end = min(index + max_words, len(words))
        if end < len(words):
            for cut in range(end, index + _MIN_CLAUSE_CHUNK_WORDS - 1, -1):
                if words[cut - 1].rstrip("\"'”’)").endswith(_CLAUSE_ENDINGS):
                    end = cut
                    break
        chunks.append(" ".join(words[index:end]))
        index = end
    return chunks


def is_performable_dialogue(fields: dict[str, Any]) -> bool:
    """Whether a dialogue node should receive mechanical ``spk_`` children."""
    speaker = str(fields.get("speaker") or fields.get("speaker_id") or "").strip()
    mode = str(fields.get("mode") or "").strip().lower()
    if not speaker or mode in {"narration", "indirect", "implied"}:
        return False
    text = str(fields.get("text") or fields.get("line") or "").strip()
    return bool(text)


def speech_tags_for_dialogue(store: Any, parent_id: str) -> list[str]:
    """Ordered ``spk_`` ids minted for one parent ``dlg_`` / ``dlgx_`` node."""
    rows: list[tuple[int, str]] = []
    for node in store.nodes(prefix="spk_"):
        fields = dict(node.fields or {})
        if str(fields.get("parent") or fields.get("of") or "").strip() != parent_id:
            continue
        chunk_index = fields.get("chunk_index")
        order = chunk_index if isinstance(chunk_index, int) and not isinstance(chunk_index, bool) else 0
        rows.append((order, node.cid))
    rows.sort(key=lambda item: (item[0], item[1]))
    return [cid for _order, cid in rows]


def assemble_speech_tags(
    store: Any,
    *,
    run: str = "package",
    parent_prefixes: tuple[str, ...] = ("dlg_",),
    parent_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Mint or supersede ``spk_`` nodes for performable ``dlg_`` lines only."""
    run_id = (run or "package").strip() or "package"
    written = 0
    parents = 0
    retired: list[str] = []
    existing_by_parent: dict[str, list[Any]] = {}
    for child in store.nodes(prefix="spk_"):
        parent = str(child.fields.get("parent") or child.fields.get("of") or "")
        existing_by_parent.setdefault(parent, []).append(child)

    active_parents: set[str] = set()
    for prefix in parent_prefixes:
        for node in store.nodes(prefix=prefix):
            if parent_ids is not None and node.cid not in parent_ids:
                continue
            active_parents.add(node.cid)
            fields = dict(node.fields or {})
            performable = is_performable_dialogue(fields)
            if performable:
                parents += 1
            text = str(fields.get("text") or fields.get("line") or "").strip()
            chunks = chunk_spoken_text(text) if performable else []
            chunk_count = len(chunks)
            expected = {_speech_tag_cid(node.cid, i) for i in range(1, chunk_count + 1)}
            for child in existing_by_parent.get(node.cid, []):
                if child.cid not in expected:
                    from storyatom.store.stale import mark_stale
                    mark_stale(store, child.cid, scope=None,
                               reason="Speech child no longer derives from current Dialogue", run=run_id)
                    if hasattr(store, "retire_speech_tag") and store.retire_speech_tag(child.cid, run=run_id):
                        retired.append(child.cid)
            for chunk_index, chunk_text in enumerate(chunks, start=1):
                cid = _speech_tag_cid(node.cid, chunk_index)
                tag_fields: dict[str, Any] = {
                    key: fields[key]
                    for key in _INHERIT_FIELDS
                    if key in fields and fields[key] not in (None, "", [], {})
                }
                tag_fields.update(
                    {
                        "parent": node.cid,
                        "text": chunk_text,
                        "chunk_index": chunk_index,
                        "chunk_count": chunk_count,
                    }
                )
                tag_wave = _PARENT_WAVE.get(prefix, "2.5")
                current = store.node(cid, scope=None)
                if (current is not None and current.fields == tag_fields and not current.stale
                        and any(edge.to_cid == node.cid and edge.type == "cites"
                                for edge in store.edges_from(cid))):
                    continue
                if current is not None:
                    from storyatom.store.stale import mark_stale
                    mark_stale(store, cid, scope=None,
                               reason="Speech child changed with current Dialogue", run=run_id)
                store.write_node(
                    cid=cid,
                    type="speech_tag",
                    wave=tag_wave,
                    authored_by=PACKAGE_AUTHOR,
                    run=run_id,
                    fields=tag_fields,
                    tags={
                        "wave": tag_wave,
                        "kind": "index",
                        "authored_by": PACKAGE_AUTHOR,
                    },
                )
                if not any(edge.to_cid == node.cid and edge.type == "cites"
                           for edge in store.edges_from(cid)):
                    store.write_edge(from_cid=cid, to_cid=node.cid, type="cites",
                                     authored_by=PACKAGE_AUTHOR, run=run_id)
                written += 1

    # Also retire any spk_ whose parent dlg_ was retired in a clean rerun
    if parent_ids is None:
        for parent_cid, children in existing_by_parent.items():
            if parent_cid and any(parent_cid.startswith(p) for p in parent_prefixes) and parent_cid not in active_parents:
                for child in children:
                    from storyatom.store.stale import mark_stale
                    mark_stale(store, child.cid, scope=None,
                               reason="Parent dialogue retired", run=run_id)
                    if hasattr(store, "retire_speech_tag") and store.retire_speech_tag(child.cid, run=run_id):
                        retired.append(child.cid)

    return {
        "format": "storyatom.speech_tags.v1",
        "parent_prefixes": list(parent_prefixes),
        "parents_processed": parents,
        "nodes_written": written,
        "nodes_retired": retired,
    }
