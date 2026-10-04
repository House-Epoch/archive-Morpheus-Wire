"""Sign exactly the selected original renderer inputs before compilation."""
from dataclasses import dataclass
import hashlib

from pipeline.directing.cloud_images import CloudImageURLPolicy, issue_cloud_images, require_image_url_lifetime
from pipeline.directing.cloud_images import _token
from pipeline.directing.decision import validate_video_direction
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_compile import compile_video_direction
from pipeline.directing.paid import PaidDirectorError
from pipeline.directing.higgsfield_video_download import _public_addresses, _resolve_public
from urllib.parse import urlsplit
import time


@dataclass(frozen=True)
class _SelectedOriginals:
    attachments: tuple

    def transport_attachments(self):
        # Renderer selections must never use the reasoning-message omission rule.
        return self.attachments

    def transport_documents(self):
        return ()


async def compile_signed_higgsfield_video(*, cloud, prepared, decision, project_id, user_id):
    decision = await validate_video_direction(prepared, decision)
    bindings = decision.get('envelope', decision)['result']['references']
    attached = {image.artifact.artifact_id: image for image in prepared.attachments}
    images = []
    for binding in bindings:
        image = attached.get(binding['artifact_id'])
        if (image is None or image.artifact.project_id != project_id
                or binding['role'] not in image.allowed_reference_roles
                or image.artifact.sha256 != hashlib.sha256(image.content).hexdigest()):
            raise DirectorInputError('Higgsfield signing requires each exact owned selected original and role')
        images.append(image)
    if len({image.artifact.artifact_id for image in images}) != len(images):
        raise DirectorInputError('Higgsfield selected original identities must be unique')
    await verify_higgsfield_source_origin(cloud.client.settings.url)
    record = await issue_cloud_images(cloud=cloud, prepared=_SelectedOriginals(tuple(images)),
        project_id=project_id, user_id=user_id, policy=CloudImageURLPolicy())
    require_image_url_lifetime(record, timeout_seconds=3600)
    urls = {item['attachment']['artifact_id']: item['url'] for item in record['images']}
    return await compile_video_direction(prepared, decision, reference_urls=urls)


async def verify_higgsfield_source_origin(origin, *, _resolver=None):
    """Check the configured authenticated Storage origin, without changing it."""
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in {None, 443} or parsed.path not in {'', '/'}
            or parsed.query or parsed.fragment):
        raise DirectorInputError('Higgsfield source requires the canonical HTTPS Storage origin')
    try:
        await _public_addresses(parsed.hostname, _resolver or _resolve_public)
    except PaidDirectorError:
        raise DirectorInputError('Higgsfield Storage origin must resolve exclusively to public addresses') from None


def require_higgsfield_input_lifetime(request, *, origin, now=None):
    """Read original signed URL claims without renewing an immutable request."""
    current = int(time.time()) if now is None else now
    policy = CloudImageURLPolicy()
    for ref in request['references']:
        durable = urlsplit(ref.get('durable_uri', ''))
        if durable.scheme != 'supabase' or not durable.netloc or not durable.path:
            raise DirectorInputError('Higgsfield input requires its exact durable original object')
        claims = _token(ref['uri'], origin=origin, bucket=durable.netloc,
            object_key=durable.path.lstrip('/'))
        if (claims['exp'] - claims['iat'] != policy.expires_in_seconds
                or claims['iat'] > current + 60
                or claims['exp'] - current < policy.minimum_remaining_seconds):
            raise DirectorInputError('Original Higgsfield image URLs lack submission lifetime; retain this attempt without renewal')
