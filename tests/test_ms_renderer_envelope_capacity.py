"""Captured paid look values, real SDK and compiler; no provider or cloud writes."""
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import video_compile
from pipeline.directing import visual_preparation as visuals
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_routes import video_payload_input
from pipeline.directing.visual_capacity import (
    renderer_constraints,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.runs import ProductionRunError
from tests.test_ms_director_media import fixture
from tests.test_ms_director_runtime import setup_runtime
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_video_media import compiler_input
from tests.test_ms_visual_preparation import setup


def captured_bible(bible=None):
    result = deepcopy(bible or fixture('visual-bible'))
    result.update(approval='draft', unresolved_decisions=[], overrides=[], locks=[])
    result['values'] = json.loads((Path(__file__).parent / 'fixtures/ms_renderer/captured_compact_look_values.json').read_text(encoding='utf-8-sig'))
    return result


def constraints(version='v2'):
    return renderer_constraints(config_fixture(), {'artifact_id': 'executor', 'sha256': 'a'*64},
        fixture('budget'), evidence_format='ms.visual_renderer_constraints/' + version)


@pytest.mark.asyncio
async def test_sdk_valid_captured_4094_look_exceeds_total_before_any_clip_content():
    bible = captured_bible()
    before = deepcopy(bible)
    assert (await preflight_visual_bible(bible))['valid']
    historical = visual_renderer_capacity(bible, constraints('v1'))
    current = visual_renderer_capacity(bible, constraints())
    assert not historical['blocked'] and historical['format'] == 'ms.visual_renderer_capacity/v1'
    assert current['blocked'] and current['format'] == 'ms.visual_renderer_capacity/v2'
    row = current['scenes'][0]
    assert row['look_floor_characters'] == 4094
    assert row['compiler_envelope_overhead_characters'] == 416
    assert row['compiler_envelope_floor_characters'] == 4510
    assert row['profiles_fitting_look_floor'] and not row['profiles_fitting_compiler_envelope_floor']
    assert all('4510' in item['message'] and '4096' in item['message'] for item in current['issues'])
    assert bible == before


@pytest.mark.asyncio
async def test_empty_envelope_has_every_unconditional_field_of_actual_compiler(monkeypatch):
    prepared, decision = await compiler_input(monkeypatch)
    compiled = await video_compile.compile_video_direction(prepared, decision)
    body = json.loads(video_payload_input(compiled)['prompt'])
    floor = video_compile.renderer_envelope_floor(body['approved_look'])
    assert set(floor) == set(body)
    for key in ('creative_direction', 'authored_intent'):
        assert set(floor[key]) == set(body[key])
        for field, empty in floor[key].items():
            assert type(empty) is type(body[key][field])
            assert len(video_compile._json(empty)) <= len(video_compile._json(body[key][field]))
    assert floor['approved_look'] == body['approved_look']
    assert len(video_compile._json(floor)) < len(video_compile._json(body))
    assert body['visual_guidance'] == decision['selection']['visual_guidance']
