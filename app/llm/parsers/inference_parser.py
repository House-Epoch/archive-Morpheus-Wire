"""Parser for inference LLM responses."""

import logging
from typing import Dict, Any
import json
import re

from app.models.inference import InferenceResult, InferenceType

logger = logging.getLogger(__name__)


def parse_inference_response(
    response: str,
    entity_id: str,
    inference_type: InferenceType
) -> InferenceResult:
    """Parse inference response into structured result."""
    logger.info(f"[parse_inference] Parsing response for entity {entity_id}, type={inference_type}")
    logger.info(f"[parse_inference] Response preview: {response[:200]}...")

    # Try to extract JSON from response
    try:
        # Handle markdown code blocks
        if "```json" in response:
            match = re.search(r"```json\s*(.*?)\s*```", response, re.DOTALL)
            if match:
                response = match.group(1)
                logger.info("[parse_inference] Extracted JSON from ```json block")
        elif "```" in response:
            match = re.search(r"```\s*(.*?)\s*```", response, re.DOTALL)
            if match:
                response = match.group(1)
                logger.info("[parse_inference] Extracted JSON from ``` block")

        data = json.loads(response)
        logger.info(f"[parse_inference] Parsed JSON successfully, keys: {list(data.keys())}")
    except json.JSONDecodeError as e:
        logger.error(f"[parse_inference] JSON parse failed: {e}")
        logger.error(f"[parse_inference] Raw response: {response[:500]}")
        # Return empty result on parse failure
        from datetime import datetime
        return InferenceResult(
            entity_id=entity_id,
            inference_type=inference_type,
            inferred_fields={},
            rolling_context_updated=False,
            created_at=datetime.utcnow()
        )

    inferred_fields = data.get("inferred_fields", {})
    logger.info(f"[parse_inference] Found {len(inferred_fields)} inferred fields: {list(inferred_fields.keys())}")

    from datetime import datetime
    return InferenceResult(
        entity_id=entity_id,
        inference_type=inference_type,
        inferred_fields=inferred_fields,
        rolling_context_updated=True,
        created_at=datetime.utcnow()
    )

