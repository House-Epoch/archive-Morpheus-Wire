"""Tests for the Phase 5 inline per-frame QC + single corrective-edit pass."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from pipeline import frame_qc
from pipeline.frame_qc import (
    FrameQCContext,
    FrameQCVerdict,
    run_frame_qc,
    select_corrective_references,
)


# ── Stubs ────────────────────────────────────────────────────────────────────


class _StubXAI:
    """Minimal XAIClient stand-in for generate_json_with_images."""

    def __init__(self, *, payload=None, raises=None):
        self.model = "grok-test"
        self._payload = payload
        self._raises = raises
        self.calls = 0
        self.last_image_paths: list[str] = []

    async def generate_json_with_images(self, *, image_paths, schema, prompt, system_prompt="", schema_name=""):
        self.calls += 1
        self.last_image_paths = [str(p) for p in image_paths]
        if self._raises is not None:
            raise self._raises
        return dict(self._payload or {})


class _FakeResp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = b"{}"

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)  # type: ignore[arg-type]


class _FakeAsyncClient:
    """Captures edit-image POSTs and simulates the sidecar writing output."""

    posted: list[tuple[str, dict]] = []
    status_code = 200
    write_output = True

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, json=None, headers=None):
        body = dict(json or {})
        _FakeAsyncClient.posted.append((url, body))
        out = body.get("output_path")
        if out and _FakeAsyncClient.write_output:
            Path(out).write_bytes(b"0" * 4000)
        return _FakeResp(_FakeAsyncClient.status_code, {"model": "nano-banana-2"})


@pytest.fixture(autouse=True)
def _reset_fake_client(monkeypatch):
    _FakeAsyncClient.posted = []
    _FakeAsyncClient.status_code = 200
    _FakeAsyncClient.write_output = True
    monkeypatch.setattr(frame_qc.httpx, "AsyncClient", _FakeAsyncClient)
    yield


def _make_frame(tmp_path: Path) -> Path:
    composed = tmp_path / "frames" / "composed" / "f_001_gen.png"
    composed.parent.mkdir(parents=True, exist_ok=True)
    composed.write_bytes(b"0" * 4000)
    return composed


def _refs(tmp_path: Path) -> list[tuple[str, str]]:
    cast = tmp_path / "cast" / "variants" / "cast_nova_base.png"
    loc = tmp_path / "locations" / "primary" / "loc_rooftop.png"
    for p in (cast, loc):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"0" * 2000)
    return [("cast: cast_nova_base", str(cast)), ("location: loc_rooftop", str(loc))]


def _ctx(tmp_path: Path, xai) -> FrameQCContext:
    return FrameQCContext(
        project_dir=tmp_path,
        sidecar_url="http://sidecar.test",
        run_id="run-1",
        phase="5",
        xai_client=xai,
    )


# ── Verdict schema ───────────────────────────────────────────────────────────


def test_verdict_requires_issue_and_prompt_when_edit_needed():
    with pytest.raises(Exception):
        FrameQCVerdict(needs_edit=True)  # no issues / no edit_prompt
    with pytest.raises(Exception):
        FrameQCVerdict(needs_edit=True, issues=[{"kind": "wrong_cast", "description": "x"}])  # no prompt


def test_verdict_rejects_out_of_scope_kind():
    with pytest.raises(Exception):
        FrameQCVerdict(
            needs_edit=True,
            issues=[{"kind": "bad_lighting", "description": "too dark"}],
            edit_prompt="fix it",
        )


def test_verdict_accepts_clean_pass():
    v = FrameQCVerdict(needs_edit=False)
    assert v.needs_edit is False
    assert v.issues == []


# ── select_corrective_references ──────────────────────────────────────────────


def test_select_corrective_references_filters_continuity_frames():
    refs = select_corrective_references([
        "/proj/cast/variants/cast_nova_base.png",
        "/proj/locations/primary/loc_rooftop.png",
        "/proj/props/primary/prop_pager.png",
        "/proj/frames/composed/f_000_gen.png",  # prior frame — excluded
        "",
    ])
    assert any("cast_nova_base" in r for r in refs)
    assert any("loc_rooftop" in r for r in refs)
    assert any("prop_pager" in r for r in refs)
    assert not any("f_000_gen" in r for r in refs)


# ── run_frame_qc ─────────────────────────────────────────────────────────────


def test_pass_when_no_priority0_issue(tmp_path):
    composed = _make_frame(tmp_path)
    xai = _StubXAI(payload={"needs_edit": False, "issues": [], "fix_tasks": [], "edit_prompt": ""})
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="cast: cast_nova; location: loc_rooftop",
            references=_refs(tmp_path),
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "pass"
    assert report.edited is False
    assert xai.calls == 1
    # the composed frame is attached first, then the references
    assert xai.last_image_paths[0] == str(composed)
    assert len(_FakeAsyncClient.posted) == 0  # no edit attempted


def test_single_corrective_edit_on_priority0_issue(tmp_path):
    composed = _make_frame(tmp_path)
    xai = _StubXAI(payload={
        "needs_edit": True,
        "issues": [
            {"kind": "wrong_cast", "description": "face does not match cast_nova"},
            {"kind": "wrong_outfit", "description": "wearing the wrong jacket"},
        ],
        "fix_tasks": ["restore cast_nova's face", "swap to the declared outfit"],
        "edit_prompt": "Correct the character to match cast_nova and the declared outfit.",
    })
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="cast: cast_nova",
            references=_refs(tmp_path),
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "corrected"
    assert report.edited is True
    assert report.edit_model == "nano-banana-2"
    assert {i.kind for i in report.issues} == {"wrong_cast", "wrong_outfit"}
    assert report.fix_tasks  # task list carried through
    # exactly ONE corrective edit pass
    assert len(_FakeAsyncClient.posted) == 1
    url, body = _FakeAsyncClient.posted[0]
    assert url.endswith("/internal/edit-image")
    assert "resolution" not in body  # corrector does not override; edit endpoint stays 1K
    assert body["input_path"] == str(composed)
    assert len(body["reference_images"]) == 2


def test_edit_failure_flags_for_user_without_blocking(tmp_path):
    composed = _make_frame(tmp_path)
    _FakeAsyncClient.status_code = 500  # sidecar edit fails
    xai = _StubXAI(payload={
        "needs_edit": True,
        "issues": [{"kind": "broken_physics", "description": "third arm"}],
        "fix_tasks": ["remove the extra arm"],
        "edit_prompt": "Remove the extra arm.",
    })
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="",
            references=_refs(tmp_path),
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "flagged"
    assert report.edited is False
    assert report.issues[0].kind == "broken_physics"
    assert "edit" in report.detail.lower()


def test_evaluation_error_degrades_to_skipped(tmp_path):
    composed = _make_frame(tmp_path)
    xai = _StubXAI(raises=RuntimeError("vision boom"))
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="",
            references=_refs(tmp_path),
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "skipped"
    assert report.edited is False
    assert "vision boom" in report.detail


def test_out_of_scope_kind_from_model_degrades_to_skipped(tmp_path):
    composed = _make_frame(tmp_path)
    # Model returns a non-priority-0 kind; verdict validation rejects it and
    # QC degrades gracefully instead of crashing the pipeline.
    xai = _StubXAI(payload={
        "needs_edit": True,
        "issues": [{"kind": "bad_composition", "description": "off-center"}],
        "fix_tasks": ["recompose"],
        "edit_prompt": "recompose",
    })
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="",
            references=_refs(tmp_path),
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "skipped"
    assert len(_FakeAsyncClient.posted) == 0


def test_missing_composed_frame_is_skipped(tmp_path):
    xai = _StubXAI(payload={"needs_edit": False})
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=tmp_path / "frames" / "composed" / "missing.png",
            expected_summary="",
            references=[],
            context=_ctx(tmp_path, xai),
        )
    )
    assert report.status == "skipped"
    assert xai.calls == 0


def test_no_vision_client_without_key_is_skipped(tmp_path, monkeypatch):
    composed = _make_frame(tmp_path)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    ctx = FrameQCContext(project_dir=tmp_path, sidecar_url="http://sidecar.test")  # xai_client=None
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_001",
            composed_path=composed,
            expected_summary="",
            references=[],
            context=ctx,
        )
    )
    assert report.status == "skipped"
    assert "client unavailable" in report.detail.lower()


def test_select_corrective_references_includes_packed_pack_files():
    # Since the reference-pack change, generation-time refs live under
    # frames/ref_packs/<frame_id>/ — these are the ground truth the corrective
    # edit needs. Only prior-frame and prompt-sheet pack files are excluded.
    refs = select_corrective_references([
        "/proj/frames/ref_packs/f_008/cast_01.jpg",
        "/proj/frames/ref_packs/f_008/cast_02.jpg",
        "/proj/frames/ref_packs/f_008/location.jpg",
        "/proj/frames/ref_packs/f_008/prop_sheet.jpg",
        "/proj/frames/ref_packs/f_008/directional.jpg",   # not identity truth
        "/proj/frames/ref_packs/f_008/previous_1.jpg",     # prior frame
        "/proj/frames/ref_packs/f_008/prompt_sheet_nodes.png",
        "/proj/frames/composed/f_007_gen.png",
    ])
    assert any("cast_01" in r for r in refs)
    assert any("cast_02" in r for r in refs)
    assert any("location.jpg" in r for r in refs)
    assert any("prop_sheet" in r for r in refs)
    assert not any("previous_1" in r for r in refs)
    assert not any("prompt_sheet" in r for r in refs)
    assert not any("f_007_gen" in r for r in refs)
    assert not any("directional" in r for r in refs)


def test_corrective_edit_skipped_when_no_references_exist(tmp_path):
    composed = _make_frame(tmp_path)
    xai = _StubXAI(payload={
        "needs_edit": True,
        "issues": [{"kind": "wrong_cast", "description": "face does not match Image 2"}],
        "fix_tasks": ["replace face"],
        "edit_prompt": "Replace the face with the identity from cast reference Image 2.",
    })
    report = asyncio.run(
        run_frame_qc(
            frame_id="f_008",
            composed_path=composed,
            expected_summary="cast: cast_mei",
            references=[("cast: cast_mei", str(tmp_path / "missing_cast.jpg"))],
            context=_ctx(tmp_path, xai),
        )
    )
    # The edit prompt cites images — with none attached the edit must not run.
    assert report.status == "flagged"
    assert report.edited is False
    assert "no reference images resolved" in report.detail
    assert len(_FakeAsyncClient.posted) == 0
