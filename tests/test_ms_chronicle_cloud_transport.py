"""Chronicle-represented attachments must not diverge cloud URL transport from prompt images."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from pipeline.directing.cloud_images import issue_cloud_images
from pipeline.directing.director_cache import image_parts
from pipeline.directing.media import AttachedImage, PreparedImageDirector
from pipeline.directing.paid import request_for
from pipeline.directing.prompts import AssembledDirector
from tests.test_ms_reasoning_cloud_images import setup


@pytest.mark.asyncio
async def test_cloud_transport_matches_chronicle_skipped_prompt_images():
    """After accepted panels, messages() omits represented originals; URLs must match.

    Live orchid failure: request_for raised
    "Every full image must reach the provider in the original order" once the
    rolling chronicle represented prior panels while issue_cloud_images still
    signed every prepared.attachments entry.
    """
    db, cloud, _raw, prepared, reference, model_route = await setup()
    assert prepared.attachments, 'fixture must supply at least one attachment'
    board = prepared.attachments[0]
    # Second identity sharing the same bytes/object: chronicle-represented prior panel.
    prior_artifact = replace(board.artifact, artifact_id='artifact-represented-prior-panel')
    # Ensure cloud.describe accepts the synthetic id by aliasing describe if needed.
    prior = AttachedImage(
        prior_artifact,
        board.source_ids,
        board.allowed_reference_roles,
        board.width,
        board.height,
        board.content,
    )

    task = json.loads(prepared.assembled.task_json)
    task.setdefault('BOARDS', {})['rolling_scene'] = {
        'format': 'ms.visual_chronicle/v1',
        'panel_order': ['frame_prior'],
        'direct_image_artifact_ids': [board.artifact.artifact_id],
        'accepted_panels': [{
            'frame_id': 'frame_prior',
            'status': 'accepted',
            'source_artifact_id': prior.artifact.artifact_id,
        }],
    }
    assembled = AssembledDirector(
        prompt_release=prepared.assembled.prompt_release,
        instruction=prepared.assembled.instruction,
        task_json=json.dumps(task, sort_keys=True),
        instruction_sha256=prepared.assembled.instruction_sha256,
        task_sha256=prepared.assembled.task_sha256,
    )
    mixed = PreparedImageDirector(
        assembled,
        (prior, board, *prepared.attachments[1:]),
        prepared.input_digest,
        prepared.required_visual_artifact_ids,
    )

    transport = mixed.transport_attachments()
    assert prior.artifact.artifact_id not in {i.artifact.artifact_id for i in transport}
    assert board.artifact.artifact_id in {i.artifact.artifact_id for i in transport}
    assert len(image_parts(mixed.messages()[1]['content'])) == len(transport)
    assert len(transport) < len(mixed.attachments)

    # issue_cloud_images describes each transport attachment; register prior in cloud index
    # by putting bytes under the synthetic id when describe would otherwise fail.
    original_describe = cloud.describe

    async def describe(**kwargs):
        if kwargs.get('artifact_id') == prior.artifact.artifact_id:
            return prior.artifact
        return await original_describe(**kwargs)

    cloud.describe = describe

    urls = await issue_cloud_images(
        cloud=cloud, prepared=mixed, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    assert len(urls['images']) == len(transport)
    request = request_for(mixed, reference, model_route, image_transport=urls)
    sent = [p for p in request.payload['input'][1]['content'] if p['type'] == 'input_image']
    assert len(sent) == len(urls['images'])
