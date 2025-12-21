"""
Lucid Lines AI - WebSocket Connection Manager
Manages WebSocket connections for real-time updates.
"""

import json
import logging
from typing import Dict, List, Set, Any
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    Manages WebSocket connections for real-time updates.
    Supports project-specific channels and broadcast.
    """
    
    def __init__(self):
        # All active connections
        self._connections: Set[WebSocket] = set()
        
        # Connections grouped by project
        self._project_connections: Dict[str, Set[WebSocket]] = {}
    
    async def connect(self, websocket: WebSocket, project_id: str = None) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        self._connections.add(websocket)
        
        if project_id:
            if project_id not in self._project_connections:
                self._project_connections[project_id] = set()
            self._project_connections[project_id].add(websocket)
        
        logger.info(f"WebSocket connected. Total: {len(self._connections)}")
    
    def disconnect(self, websocket: WebSocket, project_id: str = None) -> None:
        """Remove a WebSocket connection."""
        self._connections.discard(websocket)
        
        if project_id and project_id in self._project_connections:
            self._project_connections[project_id].discard(websocket)
            if not self._project_connections[project_id]:
                del self._project_connections[project_id]
        
        logger.info(f"WebSocket disconnected. Total: {len(self._connections)}")
    
    async def send_personal(self, websocket: WebSocket, message: Dict[str, Any]) -> None:
        """Send a message to a specific connection."""
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.error(f"Error sending personal message: {e}")
    
    async def broadcast(self, message: Dict[str, Any]) -> None:
        """Broadcast a message to all connections."""
        disconnected = []
        
        for connection in self._connections:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting: {e}")
                disconnected.append(connection)
        
        # Clean up disconnected
        for conn in disconnected:
            self._connections.discard(conn)
    
    async def broadcast_to_project(self, project_id: str, message: Dict[str, Any]) -> None:
        """Broadcast a message to all connections for a specific project."""
        if project_id not in self._project_connections:
            return
        
        disconnected = []
        
        for connection in self._project_connections[project_id]:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting to project: {e}")
                disconnected.append(connection)
        
        # Clean up disconnected
        for conn in disconnected:
            self._project_connections[project_id].discard(conn)
            self._connections.discard(conn)
    
    async def send_update(
        self,
        project_id: str,
        update_type: str,
        data: Any
    ) -> None:
        """Send a typed update to project subscribers."""
        message = {
            "type": update_type,
            "project_id": project_id,
            "data": data
        }
        await self.broadcast_to_project(project_id, message)
    
    def get_connection_count(self) -> int:
        """Get total number of active connections."""
        return len(self._connections)
    
    def get_project_connection_count(self, project_id: str) -> int:
        """Get number of connections for a specific project."""
        return len(self._project_connections.get(project_id, set()))


# Global connection manager instance
connection_manager = ConnectionManager()

