"""Optional Audience Context cache in the existing Supabase artifact authority.

The text callback must use the host's authorized, single-submission provider
interface, keyed by cache_key. Constructing this cache never purchases a call.
"""
import json
import re

from pipeline.production.artifacts import CloudArtifacts


class CloudAudienceCache:
    def __init__(self, persistence, *, project_id, user_id):
        self.cloud = CloudArtifacts(persistence, namespace='audience-context')
        self.project_id, self.user_id = project_id, user_id

    async def read(self, key):
        if not re.fullmatch('[a-f0-9]{64}', key):
            raise ValueError('Exact audience cache identity required')
        await self.cloud.authorize(self.project_id, self.user_id)
        rows = await self.cloud.client.select_rows('morpheuswire_project_assets', filters={
            'project_id': 'eq.'+self.project_id, 'metadata->>namespace': 'eq.audience-context',
            'metadata->>source_request_id': 'eq.'+key, 'limit': '2'})
        if not rows:
            return None
        if len(rows) != 1:
            raise ValueError('Audience cache identity is ambiguous')
        artifact, content = await self.cloud.read(project_id=self.project_id, user_id=self.user_id,
            artifact_id=rows[0]['id'], maximum_bytes=100_000)
        if artifact.role != 'manifest' or artifact.media_type != 'application/json':
            raise ValueError('Audience cache artifact type changed')
        stored = json.loads(content)
        if not isinstance(stored, dict) or stored.get("cache_key") != key:
            raise ValueError("Audience cache identity changed")
        return stored["artifact"]

    async def write(self, key, artifact):
        if not re.fullmatch('[a-f0-9]{64}', key):
            raise ValueError('Exact audience cache identity required')
        await self.cloud.put(project_id=self.project_id, user_id=self.user_id,
            content=json.dumps({"cache_key": key, "artifact": artifact},
                               sort_keys=True, ensure_ascii=False, allow_nan=False).encode(),
            media_type='application/json', role='manifest', source_request_id=key)


def cloud_audience_context(persistence, *, project_id, user_id, generate_text, model, **limits):
    # Loaded inside the pinned Story Atom runtime, like the submission journal.
    from storyatom.context.audience import AudienceContext
    return AudienceContext(cache=CloudAudienceCache(persistence, project_id=project_id, user_id=user_id),
                           generate_text=generate_text, model=model, **limits)
