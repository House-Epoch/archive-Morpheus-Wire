"""Inference service for field generation."""

import logging
from typing import Dict, Any, List, AsyncGenerator
from uuid import UUID

from app.db.supabase import get_supabase_admin
from app.db.repositories import EntityRepository, FieldRepository
from app.llm import GrokClient, get_grok_client, ContextBuilder
from app.llm.prompts import INFERENCE_SYSTEM, build_inference_prompt
from app.llm.parsers import parse_inference_response
from app.models.inference import InferenceRequest, InferenceResult, InferenceType, StreamingInferenceChunk
from app.models.field import FieldUpdate
from app.config import settings

logger = logging.getLogger(__name__)


class InferenceService:
    """Service for AI-powered field inference."""

    def __init__(self):
        client = get_supabase_admin()
        self.entity_repo = EntityRepository(client)
        self.field_repo = FieldRepository(client)
        self.grok = get_grok_client()
        self.context_builder = ContextBuilder()

    async def infer(self, request: InferenceRequest) -> InferenceResult:
        """Infer field values for an entity."""
        logger.info(f"[infer] Starting inference for entity_id={request.entity_id}, type={request.inference_type}")

        # Get entity
        entity = await self.entity_repo.get(request.entity_id)
        if not entity:
            logger.error(f"[infer] Entity not found: {request.entity_id}")
            raise ValueError("Entity not found")

        logger.info(f"[infer] Entity: {entity.get('name')} ({entity.get('category_prefix')})")

        # Get existing fields
        existing_fields = await self.field_repo.get_all_for_entity(request.entity_id)
        logger.info(f"[infer] Existing fields: {len(existing_fields)} tabs")

        # Determine target fields based on inference type
        target_fields = await self._get_target_fields(
            request.entity_id,
            entity["category_prefix"],
            request.inference_type,
            request.tab_number,
            request.field_path
        )

        if not target_fields:
            logger.warning(f"[infer] No target fields found for {entity.get('category_prefix')}")
            from datetime import datetime
            return InferenceResult(
                entity_id=request.entity_id,
                inference_type=request.inference_type,
                inferred_fields={},
                rolling_context_updated=False,
                created_at=datetime.utcnow()
            )

        logger.info(f"[infer] Target fields to infer: {target_fields}")

        # Build context
        world_context = await self.context_builder.build_world_context(entity["project_id"])
        related_context = await self.context_builder.build_related_context(
            request.entity_id,
            entity["project_id"]
        )
        logger.info(f"[infer] Context built - world: {len(world_context)} chars, related: {len(related_context)} chars")

        # Flatten existing fields for prompt
        flat_existing = {}
        for tab, fields in existing_fields.items():
            for path, field in fields.items():
                value = field.get("field_value") or field.get("field_value_json")
                if value:
                    flat_existing[f"{tab}.{path}"] = value

        logger.info(f"[infer] Existing field values: {list(flat_existing.keys())}")

        # Build prompt
        user_prompt = build_inference_prompt(
            entity_name=entity["name"],
            category_prefix=entity["category_prefix"],
            foundation_data=entity.get("foundation_data", {}),
            existing_fields=flat_existing,
            target_fields=target_fields,
            world_context=world_context,
            related_context=related_context
        )

        logger.info(f"[infer] Calling LLM with prompt length: {len(user_prompt)} chars")

        # Call LLM
        try:
            response = await self.grok.fast_complete(
                messages=[
                    {"role": "system", "content": INFERENCE_SYSTEM},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=settings.INFERENCE_MAX_TOKENS
            )
            logger.info(f"[infer] LLM response length: {len(response)} chars")
        except Exception as e:
            logger.error(f"[infer] LLM call failed: {e}")
            raise

        # Parse response
        result = parse_inference_response(response, str(request.entity_id), request.inference_type)
        logger.info(f"[infer] Parsed {len(result.inferred_fields)} inferred fields")

        # Save inferred fields
        saved_count = 0
        for field_path, value in result.inferred_fields.items():
            parts = field_path.split(".", 1)
            if len(parts) == 2:
                tab_number = int(parts[0])
                path = parts[1]
            else:
                tab_number = request.tab_number or 2
                path = field_path

            try:
                await self.field_repo.update_field(
                    entity_id=request.entity_id,
                    tab_number=tab_number,
                    field_path=path,
                    update=FieldUpdate(field_value=str(value) if value else None),
                    source="ai_generated"
                )
                saved_count += 1
                logger.info(f"[infer] Saved field: {tab_number}.{path}")
            except Exception as e:
                logger.error(f"[infer] Failed to save field {tab_number}.{path}: {e}")

        logger.info(f"[infer] Saved {saved_count}/{len(result.inferred_fields)} fields")

        # Recalculate completion
        await self.entity_repo.recalculate_completion(request.entity_id)
        logger.info(f"[infer] Completion recalculated for entity {request.entity_id}")

        return result
    
    async def _get_target_fields(
        self,
        entity_id: UUID,
        category_prefix: str,
        inference_type: InferenceType,
        tab_number: int = None,
        field_path: str = None
    ) -> List[str]:
        """Get list of target fields to infer.

        Uses canonical prefixes: CHAR_, LOC_, PROP_, POLITICAL_, SPECIES_,
        BIOME_, CELESTIAL_, TECH_, STYLE_, CULTURE_
        """
        import logging
        logger = logging.getLogger(__name__)

        logger.info(f"[_get_target_fields] category_prefix={category_prefix}, inference_type={inference_type}, tab_number={tab_number}, field_path={field_path}")

        if inference_type == InferenceType.FIELD and field_path:
            return [f"{tab_number or 2}.{field_path}"]

        # Import schema functions
        from app.schemas.category_schemas import get_schema_for_category, get_fields_for_tab

        # Ensure prefix ends with underscore (canonical format)
        if not category_prefix.endswith("_"):
            category_prefix = category_prefix + "_"

        logger.info(f"[_get_target_fields] Using canonical prefix: {category_prefix}")

        # Get schema for this category (uses canonical prefixes directly)
        schema = get_schema_for_category(category_prefix)
        if not schema:
            logger.warning(f"[_get_target_fields] No schema found for {category_prefix}")
            return []

        # Build list of target fields
        target_fields = []

        if inference_type == InferenceType.SECTION and tab_number:
            # Get fields for specific tab
            tab_fields = get_fields_for_tab(category_prefix, tab_number)
            target_fields = [f"{tab_number}.{f}" for f in tab_fields]
            logger.info(f"[_get_target_fields] Section fields for tab {tab_number}: {target_fields}")
        else:
            # Get all fields for all tabs (except foundation tab 1)
            for tab_num, tab_info in schema.get("tabs", {}).items():
                if tab_num == 1:  # Skip foundation tab
                    continue
                for field in tab_info.get("fields", []):
                    target_fields.append(f"{tab_num}.{field}")
            logger.info(f"[_get_target_fields] All fields: {target_fields}")

        return target_fields

