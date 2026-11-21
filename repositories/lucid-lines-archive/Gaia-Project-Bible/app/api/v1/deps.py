"""API dependencies for authentication and database access."""

from typing import Optional
from uuid import UUID
from fastapi import Depends, HTTPException, Header
from supabase import Client

from app.db.supabase import get_supabase_client, get_supabase_admin
from app.models.project import User


async def get_current_user(
    authorization: Optional[str] = Header(None)
) -> User:
    """Get current authenticated user from Supabase JWT."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")
    
    token = authorization[7:]
    
    try:
        client = get_supabase_client()
        # Verify token with Supabase
        user_response = client.auth.get_user(token)
        
        if not user_response or not user_response.user:
            raise HTTPException(status_code=401, detail="Invalid token")
        
        return User(
            id=user_response.user.id,
            email=user_response.user.email
        )
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")


async def get_db() -> Client:
    """Get Supabase admin client for database operations.

    Note: We use the admin client (service role) because the anon client
    with RLS requires the JWT to be set on the client, which is complex
    with the supabase-py library. The admin client bypasses RLS, so we
    handle authorization in the API layer via get_current_user.
    """
    return get_supabase_admin()


async def get_admin_db() -> Client:
    """Get admin Supabase client (bypasses RLS)."""
    return get_supabase_admin()


async def verify_project_access(
    project_id: UUID,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> UUID:
    """Verify user has access to the project."""
    response = db.table("gaia_bible_projects").select("user_id").eq("id", str(project_id)).execute()
    
    if not response.data:
        raise HTTPException(status_code=404, detail="Project not found")
    
    if response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")
    
    return project_id


async def verify_entity_access(
    entity_id: UUID,
    user: User = Depends(get_current_user),
    db: Client = Depends(get_db)
) -> UUID:
    """Verify user has access to the entity's project."""
    response = db.table("gaia_bible_entities").select("project_id").eq("id", str(entity_id)).execute()
    
    if not response.data:
        raise HTTPException(status_code=404, detail="Entity not found")
    
    project_id = response.data[0]["project_id"]
    
    # Verify project access
    project_response = db.table("gaia_bible_projects").select("user_id").eq("id", project_id).execute()
    
    if not project_response.data or project_response.data[0]["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied")
    
    return entity_id

