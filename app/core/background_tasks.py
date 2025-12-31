"""Background task management for async operations."""

import asyncio
import logging
from typing import Dict, Any, Optional
from uuid import UUID
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# Track running tasks by entity_id
_proposal_tasks: Dict[str, asyncio.Task] = {}


async def generate_proposals_background(entity_id: UUID, project_id: UUID) -> None:
    """
    Generate proposals for an entity in the background.
    
    This is triggered after entity acceptance to pre-generate proposals
    so they're ready when the user navigates to the foundation tab.
    """
    from app.core.proposal_service import ProposalService
    from app.models.proposal import ProposalRequest
    from app.db.supabase import get_supabase_admin
    from app.db.repositories import EntityRepository
    
    task_key = str(entity_id)
    
    try:
        logger.info(f"Starting background proposal generation for entity {entity_id}")
        
        # Update entity status to indicate proposal generation in progress
        client = get_supabase_admin()
        entity_repo = EntityRepository(client)
        
        # Mark as generating proposals
        await entity_repo.update_raw(entity_id, {"proposal_status": "generating"})
        
        # Generate proposals
        service = ProposalService()
        request = ProposalRequest(entity_id=entity_id, refresh=False)
        await service.generate_proposals(request)
        
        # Mark as complete
        await entity_repo.update_raw(entity_id, {"proposal_status": "ready"})
        
        logger.info(f"Completed background proposal generation for entity {entity_id}")
        
    except Exception as e:
        logger.error(f"Failed to generate proposals for entity {entity_id}: {e}")
        
        # Mark as failed
        try:
            client = get_supabase_admin()
            entity_repo = EntityRepository(client)
            await entity_repo.update_raw(entity_id, {"proposal_status": "failed"})
        except Exception:
            pass
    
    finally:
        # Clean up task reference
        if task_key in _proposal_tasks:
            del _proposal_tasks[task_key]


def schedule_proposal_generation(entity_id: UUID, project_id: UUID) -> None:
    """
    Schedule proposal generation as a background task.
    
    This is non-blocking and returns immediately.
    """
    task_key = str(entity_id)
    
    # Don't schedule if already running
    if task_key in _proposal_tasks and not _proposal_tasks[task_key].done():
        logger.info(f"Proposal generation already in progress for entity {entity_id}")
        return
    
    # Create and store the task
    task = asyncio.create_task(generate_proposals_background(entity_id, project_id))
    _proposal_tasks[task_key] = task
    
    logger.info(f"Scheduled background proposal generation for entity {entity_id}")


def get_proposal_task_status(entity_id: UUID) -> Optional[str]:
    """Get the status of a proposal generation task."""
    task_key = str(entity_id)
    
    if task_key not in _proposal_tasks:
        return None
    
    task = _proposal_tasks[task_key]
    if task.done():
        if task.exception():
            return "failed"
        return "complete"
    return "running"

