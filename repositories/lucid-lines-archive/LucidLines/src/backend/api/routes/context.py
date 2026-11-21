"""
Lucid Lines AI - Context Routes
API endpoints for Context Engine operations.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

from ...services.project_manager import project_manager
from ...engines.context_engine import ContextEngine

router = APIRouter()

# Cache of context engines per project
_context_engines: Dict[str, ContextEngine] = {}


def get_context_engine(project_id: str) -> ContextEngine:
    """Get or create a context engine for a project."""
    if project_id not in _context_engines:
        project_path = project_manager.get_project_path(project_id)
        if not project_path:
            raise HTTPException(status_code=404, detail="Project not found")
        _context_engines[project_id] = ContextEngine(project_path)
    return _context_engines[project_id]


class CreateNodeRequest(BaseModel):
    element_type: str
    name: str
    display_name: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class CreateEdgeRequest(BaseModel):
    source_id: str
    target_id: str
    relation: str
    label: Optional[str] = ""
    bidirectional: Optional[bool] = False


@router.get("/projects/{project_id}/context/graph")
async def get_graph(project_id: str) -> Dict[str, Any]:
    """Get the full context graph for a project."""
    engine = get_context_engine(project_id)
    
    return {
        "success": True,
        "data": engine.get_full_graph()
    }


@router.get("/projects/{project_id}/context/stats")
async def get_stats(project_id: str) -> Dict[str, Any]:
    """Get context graph statistics."""
    engine = get_context_engine(project_id)
    
    return {
        "success": True,
        "data": engine.get_stats()
    }


@router.post("/projects/{project_id}/context/nodes")
async def create_node(project_id: str, request: CreateNodeRequest) -> Dict[str, Any]:
    """Create a new node in the context graph."""
    engine = get_context_engine(project_id)
    
    node_id = engine.create_node(
        element_type=request.element_type,
        name=request.name,
        display_name=request.display_name,
        metadata=request.metadata
    )
    
    # Save the graph
    engine.save_graph()
    
    return {
        "success": True,
        "data": {"id": node_id},
        "message": f"Node '{request.name}' created"
    }


@router.get("/projects/{project_id}/context/nodes/{node_id}")
async def get_node(project_id: str, node_id: str) -> Dict[str, Any]:
    """Get a specific node."""
    engine = get_context_engine(project_id)
    node = engine.get_node(node_id)
    
    if not node:
        raise HTTPException(status_code=404, detail="Node not found")
    
    return {
        "success": True,
        "data": node
    }


@router.get("/projects/{project_id}/context/nodes/{node_id}/context")
async def get_node_context(project_id: str, node_id: str, depth: int = 2) -> Dict[str, Any]:
    """Get context around a node."""
    engine = get_context_engine(project_id)
    context = engine.get_context_for_node(node_id, depth=depth)
    
    return {
        "success": True,
        "data": context
    }


@router.post("/projects/{project_id}/context/edges")
async def create_edge(project_id: str, request: CreateEdgeRequest) -> Dict[str, Any]:
    """Create an edge between nodes."""
    engine = get_context_engine(project_id)
    
    success = engine.create_edge(
        source_id=request.source_id,
        target_id=request.target_id,
        relation=request.relation,
        label=request.label or "",
        bidirectional=request.bidirectional or False
    )
    
    if not success:
        raise HTTPException(status_code=400, detail="Failed to create edge - check node IDs")
    
    engine.save_graph()
    
    return {
        "success": True,
        "message": "Edge created"
    }


@router.get("/projects/{project_id}/context/characters")
async def get_characters(project_id: str) -> Dict[str, Any]:
    """Get all character nodes."""
    engine = get_context_engine(project_id)
    
    return {
        "success": True,
        "data": engine.get_characters()
    }


@router.get("/projects/{project_id}/context/locations")
async def get_locations(project_id: str) -> Dict[str, Any]:
    """Get all location nodes."""
    engine = get_context_engine(project_id)
    
    return {
        "success": True,
        "data": engine.get_locations()
    }


@router.get("/projects/{project_id}/context/plot-points")
async def get_plot_points(project_id: str) -> Dict[str, Any]:
    """Get all plot point nodes."""
    engine = get_context_engine(project_id)
    
    return {
        "success": True,
        "data": engine.get_plot_points()
    }

