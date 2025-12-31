"""Base repository with common database operations."""

from typing import Optional, List, Dict, Any, TypeVar, Generic
from uuid import UUID
from supabase import Client


T = TypeVar('T')


class BaseRepository(Generic[T]):
    """Base repository with common CRUD operations."""
    
    def __init__(self, client: Client, table_name: str):
        self.client = client
        self.table_name = table_name
    
    async def get(self, id: UUID) -> Optional[Dict[str, Any]]:
        """Get a single record by ID."""
        response = self.client.table(self.table_name).select("*").eq("id", str(id)).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    
    async def list_all(self, limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
        """List all records with pagination."""
        response = self.client.table(self.table_name).select("*").range(offset, offset + limit - 1).execute()
        return response.data or []
    
    async def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new record."""
        response = self.client.table(self.table_name).insert(data).execute()
        return response.data[0] if response.data else {}
    
    async def update(self, id: UUID, data: Dict[str, Any]) -> Dict[str, Any]:
        """Update a record by ID."""
        response = self.client.table(self.table_name).update(data).eq("id", str(id)).execute()
        return response.data[0] if response.data else {}
    
    async def delete(self, id: UUID) -> bool:
        """Delete a record by ID."""
        response = self.client.table(self.table_name).delete().eq("id", str(id)).execute()
        return True
    
    async def count(self, filters: Optional[Dict[str, Any]] = None) -> int:
        """Count records with optional filters."""
        query = self.client.table(self.table_name).select("*", count="exact")
        if filters:
            for key, value in filters.items():
                query = query.eq(key, value)
        response = query.execute()
        return response.count or 0

