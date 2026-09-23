"""Generated-media continuity stays aligned across durable URL and image transport."""
from __future__ import annotations

from pipeline.directing.cloud_images import issue_cloud_images
from pipeline.directing.director_cache import image_parts
from pipeline.directing.paid import request_for
from tests.test_ms_reasoning_cloud_images import setup


async def test_generated_media_transport_matches_exact_prepared_images():
    db, cloud, _raw, prepared, reference, model_route = await setup()
    attachments = prepared.transport_attachments()
    assert attachments, 'fixture must provide current selected visual inputs'

    message_images = image_parts(prepared.messages()[1]['content'])
    assert len(message_images) == len(attachments)
    assert len({row.artifact.artifact_id for row in attachments}) == len(attachments)

    urls = await issue_cloud_images(
        cloud=cloud, prepared=prepared, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    request = request_for(prepared, reference, model_route, image_transport=urls)
    sent = [part for part in request.payload['input'][1]['content'] if part['type'] == 'input_image']

    assert len(urls['images']) == len(attachments)
    assert len(sent) == len(urls['images'])
    assert [part['image_url'] for part in sent] == [row['url'] for row in urls['images']]
    assert all(row['attachment'] == attachment.manifest()
        for row, attachment in zip(urls['images'], attachments, strict=True))
