"""Cascade service for change propagation."""

from typing import List, Dict, Any
from uuid import UUID

from app.db.supabase import get_supabase_admin
from app.db.repositories import EntityRepository, FieldRepository, CascadeRepository
from app.llm import GrokClient, get_grok_client, ContextBuilder
from app.llm.prompts import CASCADE_SYSTEM, build_cascade_prompt
from app.llm.parsers import parse_cascade_response
from app.models.cascade import CascadeNotification, CascadeSummary, CascadeAction, CascadeBulkAction
from app.config import settings


class CascadeService:
    """Service for cascade change propagation."""
    
    def __init__(self):
        client = get_supabase_admin()
        self.entity_repo = EntityRepository(client)
        self.field_repo = FieldRepository(client)
        self.cascade_repo = CascadeRepository(client)
        self.grok = get_grok_client()
        self.context_builder = ContextBuilder()
    
    async def analyze_change(
        self,
        project_id: UUID,
        entity_id: UUID,
        field_path: str,
        old_value: str,
        new_value: str
    ) -> List[Dict[str, Any]]:
        """Analyze a field change for cascade effects."""
        # Get entity
        entity = await self.entity_repo.get(entity_id)
        if not entity:
            return []
        
        # Get all entities in project
        all_entities = await self.entity_repo.list_by_project(project_id)
        
        # Build context
        world_context = await self.context_builder.build_world_context(project_id)
        
        # Build prompt
        user_prompt = build_cascade_prompt(
            trigger_entity_tag=entity["tag"],
            trigger_field_path=field_path,
            old_value=old_value,
            new_value=new_value,
            all_entities=all_entities,
            world_context=world_context
        )
        
        # Call LLM
        response = await self.grok.fast_complete(
            messages=[
                {"role": "system", "content": CASCADE_SYSTEM},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=1000
        )
        
        # Parse response
        affected = parse_cascade_response(response)
        
        # Filter by threshold and create notifications
        notifications = []
        for item in affected:
            if item["weight"] >= settings.CASCADE_WEAK_THRESHOLD:
                # Find affected entity
                affected_entity = next(
                    (e for e in all_entities if e["tag"] == item["entity_tag"]),
                    None
                )
                if affected_entity:
                    notification = await self.cascade_repo.create_notification(
                        project_id=project_id,
                        trigger_entity_id=entity_id,
                        trigger_field_path=field_path,
                        trigger_old_value=old_value,
                        trigger_new_value=new_value,
                        affected_entity_id=affected_entity["id"],
                        affected_field_path=item["affected_field"],
                        affected_current_value=item.get("current_value"),
                        suggested_action=item["suggested_action"],
                        weight=item["weight"]
                    )
                    notifications.append(notification)
        
        return notifications
    
    async def get_pending(self, project_id: UUID) -> List[Dict[str, Any]]:
        """Get pending cascade notifications."""
        return await self.cascade_repo.get_pending_full(project_id)
    
    async def get_summary(self, project_id: UUID) -> CascadeSummary:
        """Get cascade summary for project."""
        return await self.cascade_repo.get_summary(project_id)
    
    async def apply_cascade(self, action: CascadeAction) -> Dict[str, Any]:
        """Apply a cascade notification."""
        notification = await self.cascade_repo.get(action.notification_id)
        if not notification:
            raise ValueError("Notification not found")
        
        if action.action == "apply":
            # Apply the suggested change
            from app.models.field import FieldUpdate
            await self.field_repo.update_field(
                entity_id=notification["affected_entity_id"],
                tab_number=1,  # Would parse from field_path
                field_path=notification["affected_field_path"],
                update=FieldUpdate(field_value=notification["suggested_action"]),
                source="ai_generated"
            )
            await self.cascade_repo.update_status(action.notification_id, "applied")
        
        elif action.action == "dismiss":
            await self.cascade_repo.update_status(action.notification_id, "dismissed")
        
        elif action.action == "re_infer":
            # Trigger re-inference for the affected field
            from app.core.inference_service import InferenceService
            from app.models.inference import InferenceRequest, InferenceType
            
            inference_service = InferenceService()
            await inference_service.infer(InferenceRequest(
                entity_id=notification["affected_entity_id"],
                inference_type=InferenceType.FIELD,
                field_path=notification["affected_field_path"]
            ))
            await self.cascade_repo.update_status(action.notification_id, "applied")
        
        return await self.cascade_repo.get(action.notification_id)
    
    async def bulk_action(self, action: CascadeBulkAction) -> int:
        """Apply bulk action to multiple cascades."""
        status = "applied" if action.action == "apply_all" else "dismissed"
        return await self.cascade_repo.bulk_update_status(action.notification_ids, status)

