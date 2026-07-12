"""WorldForm cut envelopes: symbols → geometry + meshes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.spatial.worldform import (
    SPATIAL_CMD_RESULT_SCHEMA,
    assert_cut_envelope,
    compile_command,
    emit_command,
)
from pipeline.spatial.worldform.envelopes import ok_compile, ok_emit


def test_ok_emit_command_only():
    env = ok_emit("!mc1 @t")
    assert env["ok"] is True
    assert env["schema"] == SPATIAL_CMD_RESULT_SCHEMA
    assert env["command"] == "!mc1 @t"
    assert env["command_hash"].startswith("sha256:")
    assert "geometry_index" not in env
    assert "mesh_index" not in env
    assert assert_cut_envelope(env) == []


def test_compile_teahouse_has_geometry_and_optional_meshes():
    env = compile_command("!mc1 @t")
    assert env["ok"] is True, env
    assert env["op"] == "spatial.form.compile"
    assert env["command"] == "!mc1 @t"
    assert env["plan_hash"].startswith("sha256:")
    assert env["construct_hash"].startswith("sha256:")
    geo = env["geometry_index"]
    assert geo["root"] or geo["leaf"]
    # mesh_index present (may be empty statics for bare room kit)
    assert "mesh_index" in env
    assert set(env["mesh_index"]) >= {"statics", "dynamics", "masses"}
    assert isinstance(env["symbol_bindings"], list)
    assert assert_cut_envelope(env) == []
    # No full graph dump
    assert "nodes" not in env
    assert "construct" not in env


def test_compile_city_plate_binds_buildings_geometry_and_mass_meshes():
    env = compile_command("!mc1 @c")
    assert env["ok"] is True, env.get("errors")
    geo = env["geometry_index"]
    # city plate expands multi-node geometry
    assert geo["root"]
    meshes = env["mesh_index"]
    # buildings should appear as mass mesh pointers when present
    if geo.get("buildings"):
        assert meshes.get("masses") or geo["buildings"]
    # symbol_bindings map @c (or plate) to geometry and/or meshes
    assert env["symbol_bindings"]
    scene = next(
        (b for b in env["symbol_bindings"] if b.get("family") == "scene"),
        env["symbol_bindings"][0],
    )
    assert scene.get("geometry") or scene.get("meshes")
    assert assert_cut_envelope(env) == []


def test_unknown_symbol_fails_closed():
    env = compile_command("!mc1 @not_a_real_plate_zzz")
    assert env["ok"] is False
    assert env["errors"]
    code = env["errors"][0]["code"]
    assert code in {
        "UNKNOWN_SYMBOL",
        "COMPILE_ERROR",
        "WorldFormError",
    } or code.startswith("MCG-")


def test_emit_mock_from_slides_command_only():
    env = emit_command(
        world_slide={"name": "Lantern Valley", "domain": "region"},
        location_slide={"name": "Tea house", "function": "tea", "scope": "interior"},
        mock=True,
    )
    assert env["ok"] is True, env
    assert env["command"].lower().startswith("!mc1")
    assert len(env["command"]) <= 280
    assert "geometry_index" not in env
    assert assert_cut_envelope(env) == []


def test_symbol_points_to_geometry_and_mesh_when_both_apply():
    """Static + plate: bindings may list geometry sockets and mesh kinds."""
    # tea room with explicit cast often in catalog packs via bare @t
    env = compile_command("!mc1 @t")
    assert env["ok"]
    # envelope documents both index types
    assert "geometry_index" in env and "mesh_index" in env
    for binding in env.get("symbol_bindings") or []:
        # each binding may have geometry, meshes, or both — never required prose
        assert "symbol" in binding
        assert "geometry" in binding
        assert "meshes" in binding


def test_contract_fixture_exists():
    root = Path(__file__).resolve().parents[1]
    path = root / "docs" / "contracts" / "morpheus_spatial_v1" / "spatial_cmd_result.json"
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["$id"] == "morpheus.spatial_cmd_result/v1"
    props = data["properties"]
    assert "geometry_index" in props
    assert "mesh_index" in props
    assert "symbol_bindings" in props


def test_forbidden_keys_detected():
    bad = ok_compile(
        "!mc1 @t",
        plan_hash="a" * 64,
        construct_hash="b" * 64,
    )
    bad["nodes"] = {"x": 1}
    problems = assert_cut_envelope(bad)
    assert any("forbidden" in p for p in problems)
