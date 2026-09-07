import json
from copy import deepcopy
import pytest
from pipeline.directing import video_compile
from pipeline.directing.director_renderer_prompt import POLICY, INSTRUCTION
from pipeline.directing.prompts import assemble, DirectorInputError
from pipeline.directing.video_routes import validate_compiled_video_request, video_payload_input, VideoProfileError
from pipeline.production.board import canonical
from tests.test_ms_named_renderer_projection import named_input
from tests.test_ms_video_projection import replace_task


@pytest.mark.asyncio
async def test_complete_director_prompt_is_submitted_exactly_and_survives_cold_restore(monkeypatch):
    prepared, decision, task = await named_input(monkeypatch)
    historical_instruction = assemble('video_director', task).instruction
    task['EXECUTION']['director_renderer_prompt'] = deepcopy(POLICY)
    task['EXECUTION']['renderer_capacity'] = video_compile.video_renderer_capacity(task)
    new_instruction = assemble('video_director', task).instruction
    assert new_instruction == historical_instruction + INSTRUCTION
    assert 'COMPLETE final provider prompt' in new_instruction
    assert task['EXECUTION']['renderer_capacity']['profiles'][0]['maximum_characters'] == 4096
    exact = 'Use the opening image. Ivo holds the brass key; Mara watches. Locked camera. No new people. Quiet harbor light.'
    decision['selection']['visual_guidance'] = exact
    compiled = await video_compile.compile_video_direction(replace_task(prepared, task), decision)
    assert compiled['format'] == 'ms.compiled-video/4.0.0'
    assert video_payload_input(compiled)['prompt'] == exact
    audit = compiled['renderer_projection']
    assert audit['semantic_body']['approved_look'] == task['LOOK']['snapshot']['values']
    assert audit['semantic_body']['authored_intent']['constraints'] == task['TARGET_CLIP']['intent']['constraints']
    assert audit['director_decision'] == decision
    restored = json.loads(canonical(compiled))
    assert validate_compiled_video_request(restored) == restored
    modified = deepcopy(restored)
    modified['renderer_projection']['director_decision']['selection']['visual_guidance'] = 'Changed.'
    with pytest.raises(DirectorInputError, match='paid direction'):
        validate_compiled_video_request(modified)
    modified = deepcopy(restored)
    modified['payload']['prompt'] += ' Hidden compiler suffix.'
    with pytest.raises(VideoProfileError, match='exact canonical projection'):
        validate_compiled_video_request(modified)


@pytest.mark.asyncio
async def test_complete_prompt_limit_counts_unicode_and_never_truncates(monkeypatch):
    prepared, decision, task = await named_input(monkeypatch)
    task['EXECUTION']['director_renderer_prompt'] = deepcopy(POLICY)
    decision['selection']['visual_guidance'] = '水' * 4096
    compiled = await video_compile.compile_video_direction(replace_task(prepared, task), decision)
    assert video_payload_input(compiled)['prompt'] == '水' * 4096
    decision['selection']['visual_guidance'] += '水'
    with pytest.raises(VideoProfileError, match='4097 Unicode'):
        await video_compile.compile_video_direction(replace_task(prepared, task), decision)


@pytest.mark.asyncio
async def test_complete_prompt_requires_exact_authored_speech(monkeypatch):
    prepared, decision, task = await named_input(monkeypatch)
    task['EXECUTION']['director_renderer_prompt'] = deepcopy(POLICY)
    timing = [{'utterance_id': 'dlg_2', 'start_ms': 500, 'end_ms': 1500, 'delivery': 'spoken'}]
    task['STORY_SLICE']['utterances'] = [{'utterance_id': 'dlg_2', 'text': 'I will be here.', 'speaker_id': 'cast_ivo'}]
    decision['envelope']['result']['dialogue_timing'] = timing
    decision['selection']['visual_guidance'] = 'Ivo says something.'
    with pytest.raises(DirectorInputError, match='exact required dialogue'):
        await video_compile.compile_video_direction(replace_task(prepared, task), decision)
    decision['selection']['visual_guidance'] = 'Ivo says: I will be here.'
    await video_compile.compile_video_direction(replace_task(prepared, task), decision)
