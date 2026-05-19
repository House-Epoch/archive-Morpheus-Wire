from __future__ import annotations

import json
from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_sources as workspace_sources


def test_build_source_documents_prefers_declared_user_uploads(tmp_path: Path) -> None:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"sourceFiles": ["pitch.md", "notes.md"]}),
        encoding="utf-8",
    )
    (source_dir / "pitch.md").write_text("Pitch text", encoding="utf-8")
    (source_dir / "notes.md").write_text("Story notes", encoding="utf-8")
    (source_dir / "context_review.md").write_text("system", encoding="utf-8")
    (source_dir / "image.png").write_bytes(b"not text")

    documents = workspace_sources._build_source_documents(tmp_path)

    assert documents == [
        {
            "name": "notes.md",
            "path": "source_files/notes.md",
            "size": len("Story notes"),
            "text": "Story notes",
            "truncated": False,
        },
    ]


def test_read_source_document_text_replaces_invalid_utf8(tmp_path: Path) -> None:
    source = tmp_path / "source_files" / "notes.txt"
    source.parent.mkdir()
    source.write_bytes(b"ok\xfftext")

    assert workspace_sources._read_source_document_text(source) == "ok\ufffdtext"


def test_workspace_api_reexports_workspace_source_helpers() -> None:
    assert workspace_api._build_source_documents is workspace_sources._build_source_documents
    assert workspace_api._read_source_document_text is workspace_sources._read_source_document_text
