"""Read-only Store-shaped view of Story Atom's durable graph projection.

The projection already contains the exact node rows written by agents.  This
adapter exposes only the two read methods used by package compilation; it does
not validate, normalize, repair, or write graph truth.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storyatom.store.db import ANY_SCOPE, AmbiguousScopeError, Node, Scope
from storyatom.contracts.graph_authority import RETIRED_AGENTS, is_legacy_record, FORMAT, LEGACY_FORMAT


class ProjectedStore:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.graph_contract = payload.get('graph_contract', LEGACY_FORMAT)
        if self.graph_contract not in (LEGACY_FORMAT, FORMAT):
            raise ValueError('Unsupported Story Atom graph contract')
        self._nodes = [self._node(row) for row in payload.get("nodes", [])]
        self._unfinished = payload.get('unfinished_authoring_calls', [])
        if isinstance(self._unfinished, list):
            self._unfinished = [call for call in self._unfinished
                if not (isinstance(call, dict) and call.get('agent') in RETIRED_AGENTS)]
        if not isinstance(self._unfinished, list) or any(
            not isinstance(call, dict)
            or any(not isinstance(call.get(key), str) for key in ('agent', 'wave', 'scope', 'target', 'status'))
            or call['status'] not in ('started', 'incomplete', 'unparsed')
            or not isinstance(call.get('blocking_problems', []), list)
            or any(not isinstance(problem, str) for problem in call.get('blocking_problems', []))
            for call in self._unfinished
        ):
            raise ValueError('Malformed unfinished authoring call projection')

    def unfinished_authoring_calls(self, *, scope: str | None = None) -> list[dict]:
        return [dict(call) for call in self._unfinished
                if call['agent'] not in RETIRED_AGENTS
                if scope is None or call['scope'] in ('', scope)]

    @staticmethod
    def _node(row: dict[str, Any]) -> Node:
        return Node(
            guid=str(row.get("guid") or ""),
            cid=str(row.get("cid") or ""),
            type=str(row.get("type") or ""),
            wave=str(row.get("wave") or ""),
            scope=row.get("scope"),
            authored_by=str(row.get("authored_by") or ""),
            run=str(row.get("run") or ""),
            version=int(row.get("version") or 0),
            fields=dict(row.get("fields") or {}),
            body=str(row.get("body") or ""),
            locked=list(row.get("locked") or []),
            stale=bool(row.get("stale")),
            stale_reason=str(row.get("stale_reason") or ""),
            cid_history=list(row.get("cid_history") or []),
        )

    @classmethod
    def read(cls, path: Path | str) -> "ProjectedStore":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def nodes(
        self, *, type: str | None = None, wave: str | None = None,
        scope: str | None = None, prefix: str | None = None,
    ) -> list[Node]:
        # Canonical routing excludes retired records. Explicit node(cid) reads
        # below still make historical evidence accessible without rewriting it.
        rows = [node for node in self._nodes if not is_legacy_record(node.cid)]
        if type is not None:
            rows = [node for node in rows if node.type == type]
        if wave is not None:
            rows = [node for node in rows if node.wave == wave]
        if scope is not None:
            rows = [node for node in rows if node.scope == scope]
        if prefix is not None:
            rows = [node for node in rows if node.cid.startswith(prefix)]
        return sorted(rows, key=lambda node: node.cid)

    def node(self, cid: str, *, scope: Scope = ANY_SCOPE) -> Node | None:
        rows = [node for node in self._nodes if cid in node.handles]
        if scope is ANY_SCOPE:
            if len(rows) > 1:
                raise AmbiguousScopeError(f"more than one projected node answers to {cid}")
            return rows[0] if rows else None
        exact = next((node for node in rows if node.scope == scope), None)
        if exact is not None or scope is None:
            return exact
        return next((node for node in rows if node.scope is None), None)

