from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, TypeVar

from pydantic import BaseModel

from .models import WaveName

T = TypeVar("T", bound=BaseModel)


class SwarmWorkspace:
    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir)
        self.root = self.project_dir / "graph" / "swarm"
        self.compatibility_dir = self.root / "compatibility"
        self.partitions_dir = self.root / "partitions"
        self.source_context_dir = self.root / "source_context"
        self.slices_dir = self.root / "graph_slices"
        self.governor_dir = self.root / "governor"
        self.waves_dir = self.root / "waves"

    def ensure_dirs(self) -> None:
        for path in [
            self.root,
            self.compatibility_dir,
            self.partitions_dir,
            self.source_context_dir,
            self.slices_dir,
            self.governor_dir,
            self.waves_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)
        for wave in WaveName:
            for subdir in ["assignments", "candidate_ops", "findings", "decisions", "logs"]:
                (self.waves_dir / wave.value / subdir).mkdir(parents=True, exist_ok=True)

    def wave_dir(self, wave: WaveName, kind: str) -> Path:
        return self.waves_dir / wave.value / kind

    def write_json(self, path: Path, payload: dict | BaseModel) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = payload.model_dump() if isinstance(payload, BaseModel) else payload
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def write_jsonl(self, path: Path, items: Iterable[dict | BaseModel]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for item in items:
            data = item.model_dump() if isinstance(item, BaseModel) else item
            lines.append(json.dumps(data, ensure_ascii=False))
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return path

    def read_json(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    def read_jsonl_models(self, path: Path, model_cls: type[T]) -> list[T]:
        if not path.exists():
            return []
        items: list[T] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            items.append(model_cls.model_validate_json(line))
        return items

    def list_json_files(self, path: Path) -> list[Path]:
        if not path.exists():
            return []
        return sorted(p for p in path.iterdir() if p.is_file() and p.suffix == ".json")

    def list_jsonl_files(self, path: Path) -> list[Path]:
        if not path.exists():
            return []
        return sorted(p for p in path.iterdir() if p.is_file() and p.suffix == ".jsonl")
