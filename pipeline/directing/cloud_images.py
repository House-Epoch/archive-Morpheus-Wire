"""Exact original-image URL transport; signed credentials stay in private evidence.

URLs are minted for a new request only. Restoration validates their recorded
identity without renewing them; only a first POST requires remaining lifetime.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict, dataclass
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

from pipeline.directing.prompts import DirectorInputError

FORMAT = 'morpheus.reasoning_cloud_images/v1'
# Exact full14-image stored-response and cold replay proof. This release default
# changes new request transport only; every historical record stays authoritative.
DEFAULT_MODEL = 'grok-4.6'
# New director calls use grok-4.7 on the same proved xAI responses image-URL
# transport. Historical records keep the policy stored with the request.
URL_TRANSPORT_MODELS = frozenset({DEFAULT_MODEL, 'grok-4.7'})
DEFAULT_PROOF_SHA256 = '439bb6626f197fd3eccb39398d28fd76cdf87998ba2ccf6a0822655867039739'


@dataclass(frozen=True)
class CloudImageURLPolicy:
    mode: str = FORMAT
    expires_in_seconds: int = 86400
    minimum_remaining_seconds: int = 3900

    def validate(self) -> None:
        if (self.mode != FORMAT or type(self.expires_in_seconds) is not int
                or type(self.minimum_remaining_seconds) is not int
                or not 600 <= self.minimum_remaining_seconds < self.expires_in_seconds <= 86400):
            raise DirectorInputError('Explicit bounded cloud-image URL validity is required')

    def record(self) -> dict:
        self.validate()
        return asdict(self)


def verified_new_request_policy(model: str) -> CloudImageURLPolicy | None:
    """The provider/model actually proved with full original images and store=True."""
    return CloudImageURLPolicy() if model in URL_TRANSPORT_MODELS else None


def _token(url: str, *, origin: str, bucket: str, object_key: str) -> dict:
    """Validate the signed original-object path and its server-issued lifetime.

    JWT claims are read for expiry/binding, not treated as independently
    signature-verified. The URL originates from the authenticated Storage API;
    the exact private evidence, owned object hash and origin are rechecked.
    """
    try:
        parsed, expected = urlsplit(url), urlsplit(origin)
        query = parse_qs(parsed.query, strict_parsing=True)
        if (parsed.scheme != 'https' or parsed.netloc != expected.netloc or expected.scheme != 'https'
                or parsed.username or parsed.password or parsed.fragment
                or unquote(parsed.path) != '/storage/v1/object/sign/'+bucket+'/'+object_key
                or set(query) != {'token'} or len(query['token']) != 1):
            raise ValueError
        parts = query['token'][0].split('.')
        if len(parts) != 3 or not all(parts):
            raise ValueError
        claims = json.loads(base64.urlsafe_b64decode(parts[1]+'='*((-len(parts[1])) % 4)))
        if (claims.get('url') != bucket+'/'+object_key or type(claims.get('iat')) is not int
                or type(claims.get('exp')) is not int or not claims['iat'] < claims['exp']):
            raise ValueError
        return claims
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise DirectorInputError('Cloud image URL does not bind the original object and explicit expiry') from exc


def validate_cloud_images(prepared, record: dict, policy: CloudImageURLPolicy, *,
                          project_id: str | None = None, user_id: str | None = None,
                          origin: str | None = None) -> None:
    policy.validate()
    expected_keys = {'format', 'policy', 'project_id', 'owner_user_id', 'origin', 'images'}
    documents = tuple(getattr(prepared, 'transport_documents', lambda: ())())
    if documents:
        expected_keys.add('documents')
    if (set(record) != expected_keys
            or record['format'] != FORMAT or record['policy'] != policy.record()
            or project_id is not None and record['project_id'] != project_id
            or user_id is not None and record['owner_user_id'] != user_id
            or origin is not None and record['origin'] != origin.rstrip('/')):
        raise DirectorInputError('Cloud image transport differs from the owned request policy')
    try:
        UUID(record['owner_user_id'])
    except (TypeError, ValueError, AttributeError) as exc:
        raise DirectorInputError('Cloud image transport requires an exact owner') from exc
    transport = prepared.transport_attachments()
    if not isinstance(record['images'], list) or len(record['images']) != len(transport):
        raise DirectorInputError('Cloud transport must include every image in exact order')
    for image, item in zip(transport, record['images'], strict=True):
        if (set(item) != {'attachment', 'url', 'issued_at', 'expires_at'}
                or image.artifact.project_id != record['project_id']
                or item['attachment'] != image.manifest()):
            raise DirectorInputError('Cloud image transport changed an image or its complete provenance')
        claims = _token(item['url'], origin=record['origin'], bucket=image.artifact.bucket,
            object_key=image.artifact.object_key)
        if (item['issued_at'] != claims['iat'] or item['expires_at'] != claims['exp']
                or claims['exp']-claims['iat'] != policy.expires_in_seconds):
            raise DirectorInputError('Cloud image URL lifetime differs from its immutable policy')
    if not isinstance(record.get('documents', []), list) or len(record.get('documents', [])) != len(documents):
        raise DirectorInputError('Cloud transport must include every document in exact order')
    for document, item in zip(documents, record.get('documents', []), strict=True):
        if (set(item) != {'attachment', 'url', 'issued_at', 'expires_at'}
                or document.artifact.project_id != record['project_id']
                or item['attachment'] != document.manifest()):
            raise DirectorInputError('Cloud document transport changed its complete provenance')
        claims = _token(item['url'], origin=record['origin'], bucket=document.artifact.bucket,
            object_key=document.artifact.object_key)
        if (item['issued_at'] != claims['iat'] or item['expires_at'] != claims['exp']
                or claims['exp']-claims['iat'] != policy.expires_in_seconds):
            raise DirectorInputError('Cloud document URL lifetime differs from its immutable policy')


async def issue_cloud_images(*, cloud, prepared, project_id: str, user_id: str,
                             policy: CloudImageURLPolicy) -> dict:
    policy.validate()
    await cloud.authorize(project_id, user_id)
    origin = cloud.client.settings.url.rstrip('/')
    images = []
    for image in prepared.transport_attachments():
        # Prepared inputs already contain full verified bytes. Recheck current
        # ownership/index identity before signing; never sign a thumbnail path.
        artifact = await cloud.describe(project_id=project_id, user_id=user_id,
            artifact_id=image.artifact.artifact_id, maximum_bytes=20*1024*1024)
        if artifact != image.artifact:
            raise DirectorInputError('Cloud image changed before request preparation')
        url = await cloud.client.create_signed_url(artifact.bucket, artifact.object_key,
            expires_in=policy.expires_in_seconds)
        claims = _token(url, origin=origin, bucket=artifact.bucket, object_key=artifact.object_key)
        images.append({'attachment': image.manifest(), 'url': url,
            'issued_at': claims['iat'], 'expires_at': claims['exp']})
    record = {'format': FORMAT, 'policy': policy.record(), 'project_id': project_id,
        'owner_user_id': user_id, 'origin': origin, 'images': images}
    documents = []
    for document in getattr(prepared, 'transport_documents', lambda: ())():
        artifact = await cloud.describe(project_id=project_id, user_id=user_id,
            artifact_id=document.artifact.artifact_id, maximum_bytes=50*1024*1024)
        if artifact != document.artifact or artifact.role != 'pdf' or artifact.media_type != 'application/pdf':
            raise DirectorInputError('Cloud document changed before request preparation')
        url = await cloud.client.create_signed_url(artifact.bucket, artifact.object_key,
            expires_in=policy.expires_in_seconds)
        claims = _token(url, origin=origin, bucket=artifact.bucket, object_key=artifact.object_key)
        documents.append({'attachment': document.manifest(), 'url': url,
            'issued_at': claims['iat'], 'expires_at': claims['exp']})
    if documents:
        record['documents'] = documents
    validate_cloud_images(prepared, record, policy, project_id=project_id, user_id=user_id, origin=origin)
    return record


def require_image_url_lifetime(record: dict | None, *, timeout_seconds: int, now: int | None = None) -> None:
    if record is None:
        return
    policy = CloudImageURLPolicy(**record['policy'])
    policy.validate()
    current = int(time.time()) if now is None else now
    if (type(timeout_seconds) is not int or timeout_seconds < 1
            or policy.minimum_remaining_seconds < timeout_seconds+300):
        raise DirectorInputError('Cloud image URLs require a full provider timeout plus five-minute margin')
    if any(item['issued_at'] > current+60 or item['expires_at']-current < policy.minimum_remaining_seconds
            for item in [*record['images'], *record.get('documents', [])]):
        raise DirectorInputError('Original image URLs lack submission lifetime; create a separately authorized request, never renew this one')
