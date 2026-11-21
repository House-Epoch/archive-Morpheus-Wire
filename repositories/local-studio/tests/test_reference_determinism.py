"""Unit tests for pipeline.media.reference_determinism."""

from __future__ import annotations

import json
from pathlib import Path
import pytest
from PIL import Image

from pipeline.media.reference_determinism import (
    is_reference_satisfied,
    audit_project_references,
    MIN_VALID_IMAGE_BYTES,
)


def test_is_reference_satisfied(tmp_path: Path) -> None:
    # 1. Non-existent file
    assert is_reference_satisfied(tmp_path / "absent.png") is False

    # 2. File too small (<10KB)
    small_file = tmp_path / "tiny.png"
    small_file.write_bytes(b"\x00" * 500)
    assert is_reference_satisfied(small_file) is False

    # 3. File >= 10KB but corrupt/non-image bytes
    corrupt_file = tmp_path / "corrupt.png"
    corrupt_file.write_bytes(b"NON_IMAGE_DATA_PADDING" * 1000)
    assert is_reference_satisfied(corrupt_file) is False

    # 4. Valid image >= 10KB (use random bytes so deflate doesn't compress to <10KB)
    import os
    valid_file = tmp_path / "valid.png"
    noise_data = os.urandom(256 * 256 * 3)
    img = Image.frombytes("RGB", (256, 256), noise_data)
    img.save(valid_file, format="PNG")
    assert valid_file.stat().st_size >= MIN_VALID_IMAGE_BYTES
    assert is_reference_satisfied(valid_file) is True


def test_audit_project_references(tmp_path: Path) -> None:
    import os
    proj_dir = tmp_path / "audit_proj"
    proj_dir.mkdir()
    ref_dir = proj_dir / "references"
    (ref_dir / "cast").mkdir(parents=True)
    (ref_dir / "locations").mkdir(parents=True)
    (ref_dir / "props").mkdir(parents=True)

    story_ctx = {
        "cast": {"cast_alice": {"cid": "cast_alice", "name": "Alice"}},
        "locations": {"loc_city": {"cid": "loc_city", "name": "City"}},
        "props": {"prop_key": {"cid": "prop_key", "name": "Key"}},
    }
    (proj_dir / "story_context.json").write_text(json.dumps(story_ctx), encoding="utf-8")

    # Before generating: all missing
    audit1 = audit_project_references(proj_dir)
    assert audit1["total_entities"] == 3
    assert audit1["satisfied_count"] == 0
    assert audit1["missing_count"] == 3

    # Create Alice plate with noise > 10KB
    alice_img = Image.frombytes("RGB", (256, 256), os.urandom(256 * 256 * 3))
    alice_img.save(ref_dir / "cast" / "cast_alice.png")

    audit2 = audit_project_references(proj_dir)
    assert audit2["satisfied_count"] == 1
    assert "cast_alice" in audit2["satisfied_cids"]
    assert audit2["missing_count"] == 2
