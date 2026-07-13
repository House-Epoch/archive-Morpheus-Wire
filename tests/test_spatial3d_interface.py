"""Spatial3D native MapCog v2 interface — geometry-first."""

from __future__ import annotations

import os


def test_spatial3d_health_ok():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import health

    h = health()
    assert h["ok"] is True
    assert h["mapcog_v2"] is True
    assert h["geometry_first"] is True
    assert h["components"]["struct_shapes"] >= 36
    assert h["components"]["compile_geometry"] is True
    assert h["components"]["scene_presets_blocked"] is True


def test_compile_geometry_room_with_meshes():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import compile_form

    r = compile_form("!mc1 @r:room(8,6,3) +table@0,0 +chair@-1.5,0 +lamp@2,-2")
    assert r.ok is True, r.errors
    assert r.geometry_index
    statics = r.mesh_index.get("statics") or []
    assert len(statics) >= 3


def test_scene_preset_teahouse_rejected():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import compile_form

    r = compile_form("!mc1 @t")
    assert r.ok is False
    codes = [e.get("code") for e in r.errors if isinstance(e, dict)]
    assert "SCENE_PRESET_DISABLED" in codes


def test_scene_preset_city_rejected():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import compile_form

    r = compile_form("!mc1 @c")
    assert r.ok is False
    assert any(
        isinstance(e, dict) and e.get("code") == "SCENE_PRESET_DISABLED" for e in r.errors
    )


def test_legacy_presets_allowed_when_env_set(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", "1")
    # re-import policy path is env-read at call time
    from pipeline.spatial.spatial3d import compile_form

    r = compile_form("!mc1 @t")
    assert r.ok is True, r.errors


def test_build_from_command_geometry_includes_env():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import build_from_command

    r = build_from_command(
        "!mc1 @r:room(8,6,3) +table@0,0 +chair@1,0",
        include_env=True,
    )
    assert r.ok is True, r.errors
    assert isinstance(r.env, dict)
    assert "grid" in r.env
    assert "walls" in r.env


def test_emit_geometry_first_not_plate_shorthand():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import emit_form

    for brief in (
        "Japanese teahouse with table and chairs",
        "industrial warehouse with steel racks and crates",
        "office with desks and lamps",
        "bedroom with bed and nightstand",
    ):
        em = emit_form(brief=brief, mock=True)
        assert em.ok is True, (brief, em.errors)
        cmd = em.command
        assert cmd.startswith("!mc1 @r:"), cmd
        # must not be bare scene kits
        assert not any(
            tok in cmd.split()
            for tok in ("@t", "@c", "@k", "@o", "@f", "@v", "@a", "@q", "@b", "@m")
        ), cmd
        assert "+" in cmd, cmd  # at least one mesh


def test_emit_sensitive_to_furniture_nouns():
    os.environ.pop("MORPHEUSWIRE_SPATIAL3D_ALLOW_SCENE_PRESETS", None)
    from pipeline.spatial.spatial3d import emit_form

    tea = emit_form(brief="room with table chairs and a lamp", mock=True).command
    bed = emit_form(brief="bedroom with bed wardrobe and lamp", mock=True).command
    assert "table" in tea or "+table" in tea
    assert "bed" in bed or "+bed" in bed
    assert tea != bed


def test_unicode_sigils_normalize_in_compile():
    from pipeline.spatial.worldform.form.unicode_sigils import normalize_unicode_sigils

    raw = "!\u006d\u0063\u0031 \uff20\u0072"  # !mc1 ＠r
    norm = normalize_unicode_sigils(raw)
    assert "@" in norm


def test_catalog_snapshot():
    from pipeline.spatial.spatial3d.catalog import catalog_snapshot

    snap = catalog_snapshot()
    assert snap["struct_shape_count"] >= 36
    assert "door" in snap["struct_shapes"] or "box" in snap["struct_shapes"]


def test_building_pcg_module_importable():
    from pipeline.spatial.worldform.form import building_pcg

    assert callable(building_pcg.apply_building_pcg)


def test_geometry_emit_unit():
    from pipeline.spatial.spatial3d.geometry_emit import mock_emit_geometry

    cmd = mock_emit_geometry("warehouse shelves crates and lamps")
    assert "@r:room" in cmd
    assert "+shelf" in cmd or "+crate" in cmd
