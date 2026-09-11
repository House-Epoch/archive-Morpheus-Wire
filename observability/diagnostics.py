"""One owner-scoped durable diagnostic snapshot for Studio and run inspection."""
from uuid import UUID

from observability.redaction import redact_observability_payload
from pipeline.production.artifacts import CloudArtifacts


class RunDiagnostics:
    def __init__(self, persistence):
        self.client = persistence
        self.cloud = CloudArtifacts(persistence)

    async def get(self, *, project_id: str, user_id: str, run_id: str) -> dict | None:
        await self.cloud.authorize(project_id,user_id)
        rows = await self.client.select_rows('morpheuswire_run_diagnostics', filters={
            'project_id':'eq.'+project_id,'owner_user_id':'eq.'+str(UUID(user_id)),
            'production_run_id':'eq.'+str(UUID(run_id)),'limit':'1'})
        return redact_observability_payload(rows[0]) if rows else None

    async def refresh(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        await self.cloud.authorize(project_id,user_id)
        result = await self.client.rpc('morpheuswire_refresh_run_diagnostic', {
            'p_project_id':project_id,'p_owner_user_id':str(UUID(user_id)),'p_run_id':str(UUID(run_id))})
        return redact_observability_payload(result)
