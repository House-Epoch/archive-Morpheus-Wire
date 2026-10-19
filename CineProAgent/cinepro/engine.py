"""
CineProAgent - Core Engine
Main orchestrator for the generation pipeline.
"""

import asyncio
from typing import Optional

from .models import (
    GenerateRequest,
    GenerateResponse,
    StageResponse,
    SessionStatus,
    CostBreakdown,
    CostItem,
    SceneGraph
)
from .staging import StagingProcessor
from .generators import ImageGenerator, VideoGenerator, DialogueGenerator, SoundGenerator
from .cost_tracker import CostTracker
from .db import SupabaseClient


class CineProEngine:
    """Main orchestrator for CineProAgent pipeline."""
    
    def __init__(self, db: SupabaseClient):
        self.db = db
        self.staging = StagingProcessor()
        self.generators = {
            "image": ImageGenerator(),
            "video": VideoGenerator(),
            "dialogue": DialogueGenerator(),
            "sound": SoundGenerator()
        }
        self.cost_tracker = CostTracker(db)
    
    async def generate(
        self,
        request: GenerateRequest,
        user_id: str
    ) -> GenerateResponse:
        """
        Run the full generation pipeline.
        
        1. Create session
        2. Stage input (if text)
        3. Run selected generators in parallel
        4. Assemble outputs
        5. Log costs
        """
        # Serialize content for storage
        if isinstance(request.content, dict):
            import json
            content_str = json.dumps(request.content)
        else:
            content_str = request.content
        
        # Create session
        session = await self.db.create_session(
            user_id=user_id,
            input_type=request.input_type,
            input_content=content_str,
            generators_requested=[g.value for g in request.generators],
            project_id=request.project_id
        )
        
        session_id = session["id"]
        
        try:
            # Update status
            await self.db.update_session_status(session_id, SessionStatus.STAGING)
            
            # Stage input if text
            if request.input_type == "text":
                staged = await self.staging.process(
                    content=request.content,
                    session_id=session_id,
                    cost_tracker=self.cost_tracker
                )
            else:
                # JSON input - validate and use directly
                staged = self._validate_json_input(request.content)
            
            # Save staged output
            await self.db.update_session_staged(session_id, staged)
            
            # Update status
            await self.db.update_session_status(session_id, SessionStatus.GENERATING)
            
            # Run generators in parallel
            outputs = await self._run_generators(
                staged=staged,
                generators=[g.value for g in request.generators],
                session_id=session_id
            )
            
            # Save outputs to database
            for gen_name, output in outputs.items():
                if "error" not in output:
                    await self.db.save_output(
                        session_id=session_id,
                        generator_type=gen_name,
                        content_json=output.get("json", {}),
                        content_markdown=output.get("markdown", "")
                    )
            
            # Calculate total costs
            costs = await self.cost_tracker.get_session_costs(session_id)

            # Update session as completed
            await self.db.complete_session(
                session_id=session_id,
                total_cost=costs.total.cost
            )

            # Update project stats if session belongs to a project
            if request.project_id:
                await self.db.increment_project_stats(
                    project_id=request.project_id,
                    cost=costs.total.cost
                )

            return GenerateResponse(
                session_id=session_id,
                status=SessionStatus.COMPLETED,
                staged=staged,
                outputs=outputs,
                costs=costs
            )
        
        except Exception as e:
            await self.db.fail_session(session_id, str(e))
            raise
    
    async def stage_only(
        self,
        content: str,
        user_id: str
    ) -> StageResponse:
        """Run staging only to preview scene breakdown."""
        # Create session for staging only
        session = await self.db.create_session(
            user_id=user_id,
            input_type="text",
            input_content=content,
            generators_requested=[]
        )
        
        session_id = session["id"]
        
        try:
            await self.db.update_session_status(session_id, SessionStatus.STAGING)
            
            staged = await self.staging.process(
                content=content,
                session_id=session_id,
                cost_tracker=self.cost_tracker
            )
            
            await self.db.update_session_staged(session_id, staged)
            
            # Get costs and estimate for generators
            costs = await self.cost_tracker.get_session_costs(session_id)
            estimate = self._estimate_generator_costs(staged)
            
            await self.db.complete_session(session_id, costs.total.cost)
            
            return StageResponse(
                session_id=session_id,
                staged=staged,
                estimate=estimate,
                costs=costs
            )
        
        except Exception as e:
            await self.db.fail_session(session_id, str(e))
            raise

    async def _run_generators(
        self,
        staged: dict,
        generators: list[str],
        session_id: str
    ) -> dict:
        """Run selected generators in parallel."""
        tasks = []
        for gen_name in generators:
            generator = self.generators[gen_name]
            task = generator.generate(
                scene_graph=staged,
                session_id=session_id,
                cost_tracker=self.cost_tracker
            )
            tasks.append((gen_name, task))

        # Run all in parallel
        results = await asyncio.gather(
            *[task for _, task in tasks],
            return_exceptions=True
        )

        outputs = {}
        for (gen_name, _), result in zip(tasks, results):
            if isinstance(result, Exception):
                outputs[gen_name] = {"error": str(result)}
            else:
                outputs[gen_name] = result

        return outputs

    def _validate_json_input(self, content: dict) -> dict:
        """Validate JSON input matches expected schema."""
        scene_graph = SceneGraph(**content)
        return scene_graph.model_dump()

    def _estimate_generator_costs(self, staged: dict) -> dict[str, float]:
        """Estimate costs for each generator based on staged output."""
        estimates = {}
        for gen_name, generator in self.generators.items():
            est = generator.estimate_cost(staged)
            estimates[gen_name] = est["estimated_cost"]
        estimates["total"] = sum(estimates.values())
        return estimates

    def estimate_full_pipeline(
        self,
        content: str,
        generators: list[str]
    ) -> dict:
        """Estimate costs for full pipeline without running."""
        # Estimate staging
        staging_est = self.staging.estimate_cost(content)

        # Rough estimate for generators (based on typical output size)
        generator_estimates = {}
        for gen_name in generators:
            if gen_name in self.generators:
                # Use a placeholder scene graph for estimation
                placeholder = {"scenes": [{"id": 1, "title": "Est", "frames": []}]}
                est = self.generators[gen_name].estimate_cost(placeholder)
                # Scale by content length
                scale_factor = len(content) / 500  # Normalize to ~500 chars
                generator_estimates[gen_name] = est["estimated_cost"] * max(1, scale_factor)

        total = staging_est["estimated_cost"] + sum(generator_estimates.values())

        return {
            "staging": staging_est["estimated_cost"],
            **generator_estimates,
            "total": total
        }
