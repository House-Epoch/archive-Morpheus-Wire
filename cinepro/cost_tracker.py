"""
CineProAgent - Cost Tracking System
Logs and aggregates API costs to Supabase.
"""

from typing import Optional
from .db import SupabaseClient
from .models import CostBreakdown, CostItem


class CostTracker:
    """Tracks and logs all API costs to Supabase."""
    
    def __init__(self, db: SupabaseClient):
        self.db = db
    
    async def log_call(
        self,
        session_id: str,
        call_type: str,
        model_provider: str,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        input_cost_per_m: float,
        output_cost_per_m: float,
        latency_ms: Optional[int] = None,
        error: Optional[str] = None
    ) -> None:
        """Log a single API call."""
        # Calculate cost
        input_cost = (input_tokens / 1_000_000) * input_cost_per_m
        output_cost = (output_tokens / 1_000_000) * output_cost_per_m
        total_cost = input_cost + output_cost
        
        client = self.db._ensure_client()
        client.table("cinepro_api_calls").insert({
            "session_id": session_id,
            "call_type": call_type,
            "model_provider": model_provider,
            "model_id": model_id,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "input_cost_per_m": input_cost_per_m,
            "output_cost_per_m": output_cost_per_m,
            "total_cost": total_cost,
            "latency_ms": latency_ms,
            "success": error is None,
            "error_message": error
        }).execute()
        
        # Update session totals
        await self._update_session_totals(session_id)
    
    async def _update_session_totals(self, session_id: str) -> None:
        """Update session with aggregated costs."""
        client = self.db._ensure_client()
        result = client.table("cinepro_api_calls")\
            .select("input_tokens, output_tokens, total_cost")\
            .eq("session_id", session_id)\
            .execute()
        
        if not result.data:
            return
        
        total_input = sum(r["input_tokens"] for r in result.data)
        total_output = sum(r["output_tokens"] for r in result.data)
        total_cost = sum(float(r["total_cost"]) for r in result.data)
        
        client.table("cinepro_sessions").update({
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_cost": total_cost
        }).eq("id", session_id).execute()
    
    async def get_session_costs(self, session_id: str) -> CostBreakdown:
        """Get cost breakdown for a session."""
        client = self.db._ensure_client()
        result = client.table("cinepro_api_calls")\
            .select("*")\
            .eq("session_id", session_id)\
            .execute()
        
        breakdown = {}
        total_input = 0
        total_output = 0
        total_cost = 0.0
        
        for call in result.data or []:
            call_type = call["call_type"]
            breakdown[call_type] = CostItem(
                input_tokens=call["input_tokens"],
                output_tokens=call["output_tokens"],
                cost=float(call["total_cost"])
            )
            total_input += call["input_tokens"]
            total_output += call["output_tokens"]
            total_cost += float(call["total_cost"])
        
        return CostBreakdown(
            staging=breakdown.get("staging"),
            image=breakdown.get("image"),
            video=breakdown.get("video"),
            dialogue=breakdown.get("dialogue"),
            sound=breakdown.get("sound"),
            total=CostItem(
                input_tokens=total_input,
                output_tokens=total_output,
                cost=total_cost
            )
        )
    
    async def get_user_costs(
        self,
        user_id: str,
        period: str = "month"
    ) -> dict:
        """Get aggregated costs for a user."""
        client = self.db._ensure_client()
        
        # Get sessions for user
        sessions = client.table("cinepro_sessions")\
            .select("id, total_cost, created_at")\
            .eq("user_id", user_id)\
            .execute()
        
        if not sessions.data:
            return {"total_sessions": 0, "total_cost": 0}
        
        # Get API calls for those sessions
        session_ids = [s["id"] for s in sessions.data]
        calls = client.table("cinepro_api_calls")\
            .select("call_type, input_tokens, output_tokens, total_cost")\
            .in_("session_id", session_ids)\
            .execute()
        
        by_generator = {}
        for call in calls.data or []:
            gen = call["call_type"]
            if gen not in by_generator:
                by_generator[gen] = {"calls": 0, "cost": 0}
            by_generator[gen]["calls"] += 1
            by_generator[gen]["cost"] += float(call["total_cost"])
        
        return {
            "total_sessions": len(sessions.data),
            "total_cost": sum(float(s.get("total_cost", 0) or 0) for s in sessions.data),
            "by_generator": by_generator
        }

