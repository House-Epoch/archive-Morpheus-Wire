"""Fixed textual source grid with line/indent coordinates."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class GridLine:
    line: int
    indent: int
    text: str
    file: str


@dataclass
class AssetRef:
    id: str
    kind: str
    path: str
    mime: str
    note: str = ""
    source_file: str = ""


@dataclass
class SourceGrid:
    lines: list[GridLine] = field(default_factory=list)
    assets: list[AssetRef] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    def add_text(self, filename: str, text: str) -> None:
        if filename not in self.files:
            self.files.append(filename)
        for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            indent = len(raw) - len(raw.lstrip(" "))
            content = raw.lstrip(" ")
            n = len(self.lines) + 1
            self.lines.append(GridLine(line=n, indent=indent, text=content, file=filename))

    def add_asset(self, asset: AssetRef) -> None:
        self.assets.append(asset)
        if asset.source_file and asset.source_file not in self.files:
            self.files.append(asset.source_file)

    def format_for_prompt(self) -> str:
        parts: list[str] = []
        current_file = None
        for gl in self.lines:
            if gl.file != current_file:
                current_file = gl.file
                parts.append(f"# file: {current_file}")
            parts.append(f"L{gl.line}|i{gl.indent}| {gl.text}")
        if self.assets:
            parts.append("# assets")
            for a in self.assets:
                parts.append(f"ASSET {a.id} kind={a.kind} mime={a.mime} path={a.path} note={a.note}")
        return "\n".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "files": list(self.files),
            "lines": [asdict(x) for x in self.lines],
            "assets": [asdict(x) for x in self.assets],
            "line_count": len(self.lines),
            "asset_count": len(self.assets),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SourceGrid":
        g = cls(files=list(data.get("files") or []))
        for row in data.get("lines") or []:
            g.lines.append(
                GridLine(
                    line=int(row["line"]),
                    indent=int(row.get("indent") or 0),
                    text=str(row.get("text") or ""),
                    file=str(row.get("file") or ""),
                )
            )
        for row in data.get("assets") or []:
            g.assets.append(
                AssetRef(
                    id=str(row["id"]),
                    kind=str(row.get("kind") or "image"),
                    path=str(row["path"]),
                    mime=str(row.get("mime") or "application/octet-stream"),
                    note=str(row.get("note") or ""),
                    source_file=str(row.get("source_file") or ""),
                )
            )
        return g

    def resolve_range(self, start_line: int, end_line: int) -> str:
        chunks = [gl.text for gl in self.lines if start_line <= gl.line <= end_line]
        return "\n".join(chunks)

    def format_slice(
        self,
        start_line: int,
        end_line: int,
        *,
        pad: int = 0,
        header: str = "",
    ) -> str:
        """Format a line-range slice of the grid for prompts (not the full manuscript)."""
        if not self.lines:
            return "(empty source grid)"
        lo = max(1, int(start_line) - int(pad))
        hi = min(self.lines[-1].line, int(end_line) + int(pad))
        if hi < lo:
            lo, hi = hi, lo
        parts: list[str] = []
        if header:
            parts.append(header)
        parts.append(f"# grid_slice L{lo}-L{hi} (of {len(self.lines)} lines)")
        current_file = None
        for gl in self.lines:
            if gl.line < lo or gl.line > hi:
                continue
            if gl.file != current_file:
                current_file = gl.file
                parts.append(f"# file: {current_file}")
            parts.append(f"L{gl.line}|i{gl.indent}| {gl.text}")
        if len(parts) <= 2:
            return f"(no lines in range L{lo}-L{hi})"
        return "\n".join(parts)

    def format_for_prompt_capped(self, max_chars: int = 200_000) -> str:
        """Full grid when small; head+tail when huge to avoid silent context bloat."""
        full = self.format_for_prompt()
        if len(full) <= max_chars:
            return full
        head = max_chars * 2 // 3
        tail = max_chars - head - 80
        return (
            full[:head]
            + f"\n\n... [{len(full) - head - tail} chars omitted from mid-grid] ...\n\n"
            + full[-tail:]
        )

    @staticmethod
    def excerpt_line_bounds(excerpt: Any) -> tuple[int, int] | None:
        """Parse excerpt shapes → (start_line, end_line).

        Accepts:
        - {"in":[line,indent],"out":[line,indent]}
        - {"start": line, "end": line}
        - "dg:L12-L14" / "ds:L3" short tokens (coords only; registry ids need ExcerptRegistry)
        """
        if isinstance(excerpt, str):
            s = excerpt.strip()
            # L12-L14 or dg:L12-L14
            m = re.search(r"L(\d+)(?:\s*-\s*L(\d+))?", s, re.IGNORECASE)
            if m:
                a = int(m.group(1))
                b = int(m.group(2) or a)
                return (min(a, b), max(a, b))
            m2 = re.search(r"\[(\d+)\s*,\s*\d+\]\s*-\s*\[(\d+)\s*,\s*\d+\]", s)
            if m2:
                a, b = int(m2.group(1)), int(m2.group(2))
                return (min(a, b), max(a, b))
            return None
        if not isinstance(excerpt, dict):
            return None
        try:
            if excerpt.get("start") is not None and excerpt.get("end") is not None:
                a, b = int(excerpt["start"]), int(excerpt["end"])
                if a <= 0 and b <= 0:
                    return None
                return (min(a, b), max(a, b))
            inn = excerpt.get("in")
            out = excerpt.get("out")
            if isinstance(inn, list) and inn:
                a = int(inn[0])
            elif isinstance(inn, (int, float)):
                a = int(inn)
            else:
                return None
            if isinstance(out, list) and out:
                b = int(out[0])
            elif isinstance(out, (int, float)):
                b = int(out)
            else:
                b = a
            if a <= 0 and b <= 0:
                return None
            return (min(a, b), max(a, b))
        except (TypeError, ValueError, IndexError):
            return None

    def resolve_excerpt(self, excerpt: Any) -> str:
        """Resolve coordinate excerpt object or L-range token to source text."""
        bounds = self.excerpt_line_bounds(excerpt)
        if not bounds:
            if isinstance(excerpt, dict) and excerpt.get("text"):
                return str(excerpt["text"])
            return ""
        return self.resolve_range(bounds[0], bounds[1])
