from __future__ import annotations

from pathlib import Path

from build_architecture_reports import (
    MANUAL_SECTION_BEGIN_MARKER,
    MANUAL_SECTION_END_MARKER,
    DependencyEdge,
    analyze_python_dependencies,
    archive_existing_outputs,
    build_reports,
    collect_repo_files,
    extract_manual_section,
    render_repo_snapshot_index,
    render_repo_snapshot_parts,
)


def _write(path: Path, text: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")


def test_collect_repo_files_excludes_docs_architecture_output_and_git(tmp_path: Path) -> None:
    _write(tmp_path / ".git" / "config", "ignored")
    _write(tmp_path / ".codex-runtime" / "log.txt", "ignored")
    _write(tmp_path / ".env", "SECRET=value")
    _write(tmp_path / ".env.local", "OTHER_SECRET=value")
    _write(tmp_path / ".playwright-cli" / "console-2026.log", "runtime artifact")
    _write(tmp_path / "dist" / "bundle.js", "ignored")
    _write(tmp_path / "docs" / "guide.md", "ignored")
    _write(tmp_path / "docs" / "Architecture" / "0_archived" / "stamp" / "old.md", "ignored")
    _write(tmp_path / "docs" / "Architecture" / "10_repo_snapshot.md", "generated")
    _write(tmp_path / "video" / "clips" / "f_001.mp4", b"clip")
    _write(tmp_path / "logs" / "runtime.log", "ignored")
    _write(tmp_path / "projects" / "demo.txt", "ignored")
    _write(tmp_path / "tests" / "projects" / "fixture.txt", "ignored")
    _write(tmp_path / "src" / "module.py", "print('ok')\n")

    files = collect_repo_files(tmp_path, output_dir=tmp_path / "docs" / "Architecture")

    assert [entry.relative_path for entry in files] == ["src/module.py"]


def test_render_repo_snapshot_includes_text_and_binary_sections(tmp_path: Path) -> None:
    text_path = tmp_path / "notes.md"
    binary_path = tmp_path / "clip.mp4"
    env_path = tmp_path / ".env"
    _write(text_path, "# Note\nbody\n")
    _write(binary_path, b"\x00\x01\x02")
    _write(env_path, "REPLICATE_API_TOKEN=r8_secretvalue123456\nXAI_API_KEY=xai-supersecret987654321\n")

    files = collect_repo_files(tmp_path, output_dir=tmp_path / "docs" / "Architecture")
    parts = render_repo_snapshot_parts(tmp_path, files, max_part_bytes=1024)
    content = "".join(part.content for part in parts)

    assert "## `.env`" not in content
    assert "REPLICATE_API_TOKEN" not in content
    assert "XAI_API_KEY" not in content
    assert "r8_secretvalue123456" not in content
    assert "xai-supersecret987654321" not in content
    assert "## `notes.md`" in content
    assert "```md" in content
    assert "# Note" in content
    assert "## `clip.mp4`" in content
    assert "- Type: binary" in content
    assert "- SHA256:" in content


def test_render_repo_snapshot_splits_into_multiple_parts(tmp_path: Path) -> None:
    _write(tmp_path / "huge.txt", "abcde\n" * 200)

    files = collect_repo_files(tmp_path, output_dir=tmp_path / "docs" / "Architecture")
    parts = render_repo_snapshot_parts(tmp_path, files, max_part_bytes=700)

    assert len(parts) >= 2
    assert parts[0].file_name == "10_repo_snapshot_part_001.md"
    assert parts[1].file_name == "10_repo_snapshot_part_002.md"
    for part in parts:
        assert len(part.content.encode("utf-8")) <= 700


def test_render_repo_snapshot_index_lists_all_parts(tmp_path: Path) -> None:
    _write(tmp_path / "a.txt", "hello\n")
    files = collect_repo_files(tmp_path, output_dir=tmp_path / "docs" / "Architecture")
    parts = render_repo_snapshot_parts(tmp_path, files, max_part_bytes=1024)

    index_doc = render_repo_snapshot_index(
        tmp_path,
        files,
        parts,
        max_part_bytes=1024,
    )

    assert "# Repo Snapshot Index" in index_doc
    assert "10_repo_snapshot_part_001.md" in index_doc
    assert "Snapshot part count" in index_doc


def test_analyze_python_dependencies_resolves_internal_and_external_imports(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "__init__.py", "")
    _write(
        tmp_path / "pkg" / "a.py",
        "import os\nimport httpx\nfrom . import b\nfrom pkg import c\n",
    )
    _write(tmp_path / "pkg" / "b.py", "from pkg import c\n")
    _write(tmp_path / "pkg" / "c.py", "value = 1\n")

    analysis = analyze_python_dependencies(tmp_path, output_dir=tmp_path / "docs" / "Architecture")

    assert DependencyEdge("pkg.a", "pkg.b") in analysis.internal_edges
    assert DependencyEdge("pkg.a", "pkg.c") in analysis.internal_edges
    assert DependencyEdge("pkg.b", "pkg.c") in analysis.internal_edges
    assert analysis.stdlib_imports["os"] == 1
    assert analysis.external_imports["httpx"] == 1


def test_archive_existing_outputs_rotates_prior_generated_files(tmp_path: Path) -> None:
    output_dir = tmp_path / "docs" / "Architecture"
    archive_dir = output_dir / "0_archived"
    _write(output_dir / "00_architecture_summary.md", "old summary")
    _write(output_dir / "20_python_dependency_report.md", "old report")
    _write(output_dir / "README.md", "keep me")
    _write(output_dir / "run_architecture_reports.sh", "#!/usr/bin/env bash\n")
    _write(output_dir / "nested" / "notes.md", "leave me")
    _write(output_dir / "notes.md", "leave me")

    archived = archive_existing_outputs(output_dir, archive_dir)

    archived_rel = sorted(path.relative_to(archive_dir).as_posix() for path in archived)
    assert len(archived_rel) == 2
    stamp_dirs = {rel.split("/", 1)[0] for rel in archived_rel}
    assert len(stamp_dirs) == 1
    stamp_dir = next(iter(stamp_dirs))
    assert (archive_dir / stamp_dir / "00_architecture_summary.md").exists()
    assert (archive_dir / stamp_dir / "20_python_dependency_report.md").exists()
    assert not (output_dir / "00_architecture_summary.md").exists()
    assert not (output_dir / "20_python_dependency_report.md").exists()
    assert (output_dir / "README.md").exists()
    assert (output_dir / "run_architecture_reports.sh").exists()
    assert (output_dir / "notes.md").exists()
    assert (output_dir / "nested" / "notes.md").exists()


def test_build_reports_writes_stable_architectural_report_entrypoint(tmp_path: Path) -> None:
    _write(tmp_path / "AGENT_READ_HERE_FIRST" / "README.md", "read me first\n")
    _write(tmp_path / "src" / "module.py", "value = 1\n")

    result = build_reports(
        tmp_path,
        tmp_path / "docs" / "Architecture",
        tmp_path / "docs" / "Architecture" / "0_archived",
        snapshot_max_bytes=1024,
    )

    compat_report = tmp_path / "docs" / "Architectural_Report.md"
    assert compat_report.exists()
    content = compat_report.read_text(encoding="utf-8")
    assert "# Architectural Report" in content
    assert "AGENT_READ_HERE_FIRST" in content
    assert "10_repo_snapshot_part_001.md" in content
    assert "Re-run the architecture report script after major code changes" in content
    assert result["compat_report_path"] == compat_report


def test_extract_manual_section_returns_none_when_file_or_markers_missing(tmp_path: Path) -> None:
    missing = tmp_path / "absent.md"
    assert extract_manual_section(missing) is None

    no_markers = tmp_path / "no_markers.md"
    _write(no_markers, "# Architecture Summary\n\nno manual block here\n")
    assert extract_manual_section(no_markers) is None

    only_begin = tmp_path / "only_begin.md"
    _write(only_begin, f"# Architecture Summary\n\n{MANUAL_SECTION_BEGIN_MARKER}\nbody\n")
    assert extract_manual_section(only_begin) is None


def test_extract_manual_section_roundtrips_marker_block(tmp_path: Path) -> None:
    summary = tmp_path / "00_architecture_summary.md"
    manual_body = (
        f"{MANUAL_SECTION_BEGIN_MARKER}\n"
        "## Unified Operational Architecture\n\n"
        "Critical framing that should survive regeneration.\n"
        f"{MANUAL_SECTION_END_MARKER}"
    )
    _write(summary, f"# Architecture Summary\n\n{manual_body}\n\n## Auto-Generated Repo Inventory\n")

    assert extract_manual_section(summary) == manual_body


def test_build_reports_preserves_manual_section_across_regeneration(tmp_path: Path) -> None:
    _write(tmp_path / "AGENT_READ_HERE_FIRST" / "README.md", "read me first\n")
    _write(tmp_path / "src" / "module.py", "value = 1\n")
    output_dir = tmp_path / "docs" / "Architecture"
    archive_dir = output_dir / "0_archived"
    manual_body = (
        f"{MANUAL_SECTION_BEGIN_MARKER}\n"
        "## Preserved Framing\n\n"
        "This paragraph must survive regeneration.\n"
        f"{MANUAL_SECTION_END_MARKER}"
    )
    _write(
        output_dir / "00_architecture_summary.md",
        f"# Architecture Summary\n\n{manual_body}\n\n## Stale Auto Content\n",
    )

    build_reports(tmp_path, output_dir, archive_dir, snapshot_max_bytes=1024)

    regenerated = (output_dir / "00_architecture_summary.md").read_text(encoding="utf-8")
    assert MANUAL_SECTION_BEGIN_MARKER in regenerated
    assert MANUAL_SECTION_END_MARKER in regenerated
    assert "Preserved Framing" in regenerated
    assert "This paragraph must survive regeneration." in regenerated
    assert "## Auto-Generated Repo Inventory" in regenerated
    assert "## Stale Auto Content" not in regenerated


def test_build_reports_omits_manual_section_when_summary_absent(tmp_path: Path) -> None:
    _write(tmp_path / "AGENT_READ_HERE_FIRST" / "README.md", "read me first\n")
    _write(tmp_path / "src" / "module.py", "value = 1\n")
    output_dir = tmp_path / "docs" / "Architecture"
    archive_dir = output_dir / "0_archived"

    build_reports(tmp_path, output_dir, archive_dir, snapshot_max_bytes=1024)

    regenerated = (output_dir / "00_architecture_summary.md").read_text(encoding="utf-8")
    assert MANUAL_SECTION_BEGIN_MARKER not in regenerated
    assert "## Auto-Generated Repo Inventory" not in regenerated
