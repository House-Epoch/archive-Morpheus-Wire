from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_state import load_json


def _build_chat_history(project_dir: Path) -> list[dict[str, Any]]:
    history = load_json(project_dir / "logs" / "ui_chat_history.json", [])
    return history if isinstance(history, list) else []
