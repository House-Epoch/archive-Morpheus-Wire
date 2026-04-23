"""
Webhooks API for Morpheus Scripts.

Provides webhook management and event dispatching:
- Register webhook endpoints
- Configure event subscriptions
- Dispatch events to registered webhooks
- Retry logic and logging
"""
import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel, HttpUrl
import httpx

from core.supabase import get_supabase_client
from core.auth import get_user_id

logger = logging.getLogger("morpheus.api.webhooks")
router = APIRouter()


# ═══════════════════════════════════════════════════════════════════
# EVENT TYPES
# ═══════════════════════════════════════════════════════════════════

class WebhookEventType:
    """Available webhook event types."""
    STORY_CREATED = "story.created"
    STORY_UPDATED = "story.updated"
    STORY_COMPLETED = "story.completed"
    STORY_ARCHIVED = "story.archived"

    OUTLINE_GENERATED = "outline.generated"
    OUTLINE_APPROVED = "outline.approved"

    SCENE_WRITING_STARTED = "scene.writing_started"
    SCENE_WRITING_COMPLETED = "scene.writing_completed"
    SCENE_APPROVED = "scene.approved"
    SCENE_FLAGGED = "scene.flagged"

    ACT_RESPUN = "act.respun"
    ACT_APPROVED = "act.approved"

    CONFLICT_DETECTED = "conflict.detected"
    CONFLICT_RESOLVED = "conflict.resolved"

    TASK_CREATED = "task.created"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"

    BATCH_STARTED = "batch.started"
    BATCH_COMPLETED = "batch.completed"

    @classmethod
    def all_events(cls) -> List[str]:
        """Get all available event types."""
        return [
            value for name, value in vars(cls).items()
            if not name.startswith("_") and isinstance(value, str)
        ]


# ═══════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════

class WebhookCreate(BaseModel):
    """Create a new webhook subscription."""
    url: HttpUrl
    events: List[str]
    secret: Optional[str] = None  # For HMAC signature verification
    description: Optional[str] = None
    active: bool = True


class WebhookUpdate(BaseModel):
    """Update an existing webhook."""
    url: Optional[HttpUrl] = None
    events: Optional[List[str]] = None
    secret: Optional[str] = None
    description: Optional[str] = None
    active: Optional[bool] = None


class WebhookResponse(BaseModel):
    """Webhook configuration response."""
    id: str
    url: str
    events: List[str]
    description: Optional[str]
    active: bool
    created_at: str
    last_triggered: Optional[str]
    success_count: int
    failure_count: int


class WebhookEvent(BaseModel):
    """A webhook event payload."""
    event_id: str
    event_type: str
    timestamp: str
    story_id: Optional[str]
    data: dict


# ═══════════════════════════════════════════════════════════════════
# WEBHOOK MANAGEMENT ENDPOINTS
# ═══════════════════════════════════════════════════════════════════

@router.get("", response_model=List[WebhookResponse])
async def list_webhooks(user_id: str = Depends(get_user_id)):
    """List all webhooks for the current user."""
    supabase = get_supabase_client()

    result = supabase.table("morpheus_webhooks").select("*").eq("user_id", user_id).execute()

    return [
        WebhookResponse(
            id=w["id"],
            url=w["url"],
            events=w["events"],
            description=w.get("description"),
            active=w["active"],
            created_at=w["created_at"],
            last_triggered=w.get("last_triggered"),
            success_count=w.get("success_count", 0),
            failure_count=w.get("failure_count", 0)
        )
        for w in result.data
    ]


@router.post("", response_model=WebhookResponse)
async def create_webhook(
    webhook: WebhookCreate,
    user_id: str = Depends(get_user_id)
):
    """Create a new webhook subscription."""
    supabase = get_supabase_client()

    # Validate event types
    invalid_events = [e for e in webhook.events if e not in WebhookEventType.all_events()]
    if invalid_events:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid event types: {invalid_events}. Valid types: {WebhookEventType.all_events()}"
        )

    data = {
        "user_id": user_id,
        "url": str(webhook.url),
        "events": webhook.events,
        "secret": webhook.secret,
        "description": webhook.description,
        "active": webhook.active,
        "success_count": 0,
        "failure_count": 0
    }

    result = supabase.table("morpheus_webhooks").insert(data).execute()

    if not result.data:
        raise HTTPException(status_code=400, detail="Failed to create webhook")

    w = result.data[0]
    return WebhookResponse(
        id=w["id"],
        url=w["url"],
        events=w["events"],
        description=w.get("description"),
        active=w["active"],
        created_at=w["created_at"],
        last_triggered=w.get("last_triggered"),
        success_count=w.get("success_count", 0),
        failure_count=w.get("failure_count", 0)
    )


@router.put("/{webhook_id}", response_model=WebhookResponse)
async def update_webhook(
    webhook_id: UUID,
    webhook: WebhookUpdate,
    user_id: str = Depends(get_user_id)
):
    """Update a webhook subscription."""
    supabase = get_supabase_client()

    # Verify ownership
    existing = supabase.table("morpheus_webhooks").select("id").eq("id", str(webhook_id)).eq("user_id", user_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Webhook not found")

    update_data = webhook.model_dump(exclude_unset=True)
    if "url" in update_data:
        update_data["url"] = str(update_data["url"])

    if update_data.get("events"):
        invalid_events = [e for e in update_data["events"] if e not in WebhookEventType.all_events()]
        if invalid_events:
            raise HTTPException(status_code=400, detail=f"Invalid event types: {invalid_events}")

    result = supabase.table("morpheus_webhooks").update(update_data).eq("id", str(webhook_id)).execute()

    w = result.data[0]
    return WebhookResponse(
        id=w["id"],
        url=w["url"],
        events=w["events"],
        description=w.get("description"),
        active=w["active"],
        created_at=w["created_at"],
        last_triggered=w.get("last_triggered"),
        success_count=w.get("success_count", 0),
        failure_count=w.get("failure_count", 0)
    )


@router.delete("/{webhook_id}")
async def delete_webhook(
    webhook_id: UUID,
    user_id: str = Depends(get_user_id)
):
    """Delete a webhook subscription."""
    supabase = get_supabase_client()

    # Verify ownership
    existing = supabase.table("morpheus_webhooks").select("id").eq("id", str(webhook_id)).eq("user_id", user_id).execute()
    if not existing.data:
        raise HTTPException(status_code=404, detail="Webhook not found")

    supabase.table("morpheus_webhooks").delete().eq("id", str(webhook_id)).execute()

    return {"message": "Webhook deleted", "id": str(webhook_id)}


@router.get("/events")
async def list_event_types():
    """List all available webhook event types."""
    return {
        "event_types": WebhookEventType.all_events(),
        "categories": {
            "story": ["story.created", "story.updated", "story.completed", "story.archived"],
            "outline": ["outline.generated", "outline.approved"],
            "scene": ["scene.writing_started", "scene.writing_completed", "scene.approved", "scene.flagged"],
            "act": ["act.respun", "act.approved"],
            "conflict": ["conflict.detected", "conflict.resolved"],
            "task": ["task.created", "task.completed", "task.failed"],
            "batch": ["batch.started", "batch.completed"]
        }
    }


@router.post("/{webhook_id}/test")
async def test_webhook(
    webhook_id: UUID,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_user_id)
):
    """Send a test event to a webhook."""
    supabase = get_supabase_client()

    result = supabase.table("morpheus_webhooks").select("*").eq("id", str(webhook_id)).eq("user_id", user_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Webhook not found")

    webhook = result.data[0]

    # Create test event
    test_event = WebhookEvent(
        event_id=f"test_{int(time.time())}",
        event_type="webhook.test",
        timestamp=datetime.utcnow().isoformat(),
        story_id=None,
        data={
            "message": "This is a test webhook event",
            "webhook_id": str(webhook_id)
        }
    )

    # Dispatch in background
    background_tasks.add_task(dispatch_single_webhook, webhook, test_event)

    return {
        "message": "Test event dispatched",
        "webhook_id": str(webhook_id),
        "event_id": test_event.event_id
    }


# ═══════════════════════════════════════════════════════════════════
# WEBHOOK DISPATCH FUNCTIONS
# ═══════════════════════════════════════════════════════════════════

async def dispatch_single_webhook(webhook: dict, event: WebhookEvent, retries: int = 3) -> bool:
    """
    Dispatch a single webhook with retries.

    Returns True if successful, False otherwise.
    """
    supabase = get_supabase_client()
    payload = event.model_dump()

    # Create signature if secret is set
    headers = {"Content-Type": "application/json"}
    if webhook.get("secret"):
        signature = hmac.new(
            webhook["secret"].encode(),
            json.dumps(payload).encode(),
            hashlib.sha256
        ).hexdigest()
        headers["X-Morpheus-Signature"] = f"sha256={signature}"

    for attempt in range(retries):
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    webhook["url"],
                    json=payload,
                    headers=headers
                )

                if response.status_code < 400:
                    # Success - atomically bump success_count and last_triggered
                    # via an RPC so concurrent dispatchers don't lose increments.
                    try:
                        supabase.rpc(
                            "morpheus_webhook_record_success",
                            {"webhook_id": webhook["id"]}
                        ).execute()
                    except Exception as rpc_err:
                        logger.error(
                            f"[WEBHOOK] Failed to record success for {webhook['id']}: {rpc_err}"
                        )

                    logger.info(f"[WEBHOOK] Dispatched {event.event_type} to {webhook['url']}")
                    return True

                logger.warning(f"[WEBHOOK] Attempt {attempt + 1} failed: {response.status_code}")

        except Exception as e:
            logger.error(f"[WEBHOOK] Attempt {attempt + 1} error: {e}")

        # Exponential backoff
        if attempt < retries - 1:
            await asyncio.sleep(2 ** attempt)

    # All retries failed - atomically bump failure_count via RPC.
    try:
        supabase.rpc(
            "morpheus_webhook_record_failure",
            {"webhook_id": webhook["id"]}
        ).execute()
    except Exception as rpc_err:
        logger.error(
            f"[WEBHOOK] Failed to record failure for {webhook['id']}: {rpc_err}"
        )

    logger.error(f"[WEBHOOK] Failed to dispatch {event.event_type} to {webhook['url']} after {retries} attempts")
    return False


async def dispatch_event(
    event_type: str,
    story_id: Optional[str],
    data: dict,
    user_id: str
) -> int:
    """
    Dispatch an event to all matching webhooks.

    Returns the number of webhooks notified.
    """
    supabase = get_supabase_client()

    # Find matching webhooks
    webhooks_result = supabase.table("morpheus_webhooks").select("*").eq("user_id", user_id).eq("active", True).execute()

    matching_webhooks = [
        w for w in webhooks_result.data
        if event_type in w.get("events", [])
    ]

    if not matching_webhooks:
        return 0

    # Create event
    event = WebhookEvent(
        event_id=f"{event_type}_{int(time.time() * 1000)}",
        event_type=event_type,
        timestamp=datetime.utcnow().isoformat(),
        story_id=story_id,
        data=data
    )

    # Dispatch to all matching webhooks
    tasks = [dispatch_single_webhook(w, event) for w in matching_webhooks]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    successful = sum(1 for r in results if r is True)
    logger.info(f"[WEBHOOK] Dispatched {event_type} to {successful}/{len(matching_webhooks)} webhooks")

    return successful


def trigger_webhook_event(
    background_tasks: BackgroundTasks,
    event_type: str,
    story_id: Optional[str],
    data: dict,
    user_id: str
):
    """
    Schedule a webhook event to be dispatched in the background.

    Use this from API endpoints to avoid blocking.
    """
    background_tasks.add_task(dispatch_event, event_type, story_id, data, user_id)


# ═══════════════════════════════════════════════════════════════════
# WEBHOOK TABLE MIGRATION (for reference)
# ═══════════════════════════════════════════════════════════════════

WEBHOOK_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS morpheus_webhooks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    events TEXT[] NOT NULL,
    secret TEXT,
    description TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    success_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    last_triggered TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhooks_user_id ON morpheus_webhooks(user_id);
CREATE INDEX IF NOT EXISTS idx_webhooks_active ON morpheus_webhooks(user_id) WHERE active = TRUE;
"""
