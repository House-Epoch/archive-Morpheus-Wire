"""Fixed textual source grid with line/indent coordinates."""

from __future__ import annotations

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
