"""
Cost tracking for pipeline LLM and image generation usage.

Tracks estimated costs per pipeline run based on model pricing.
Writes records to the cost_tracking table on completion.

Usage in pipelines:
    tracker = CostTracker(pipeline_run_id, project_id, user_id, pipeline_type)
    tracker.record_llm_call(model="grok-4-1-fast", tokens_in=1500, tokens_out=800)
    tracker.record_image_generation(model="flux_2_pro", count=1)
    tracker.save()
"""

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# Estimated cost per 1K tokens (USD) - updated as pricing changes
LLM_COST_PER_1K_INPUT = {
    "grok-4-1-fast": 0.003,
    "grok-4-1-fast-reasoning": 0.003,
    "grok-4-1-fast-non-reasoning": 0.002,
    "grok-4": 0.006,
    "gemini-3-pro": 0.00125,
    "gemini-2.5-flash-image": 0.001,
    "gemini-3-pro-image-preview": 0.00125,
    "claude-haiku-4.5": 0.001,
    "claude-sonnet-4": 0.003,
    "claude-opus-4.5": 0.015,
}

LLM_COST_PER_1K_OUTPUT = {
    "grok-4-1-fast": 0.015,
    "grok-4-1-fast-reasoning": 0.015,
    "grok-4-1-fast-non-reasoning": 0.010,
    "grok-4": 0.018,
    "gemini-3-pro": 0.005,
    "gemini-2.5-flash-image": 0.004,
    "gemini-3-pro-image-preview": 0.005,
    "claude-haiku-4.5": 0.005,
    "claude-sonnet-4": 0.015,
    "claude-opus-4.5": 0.075,
}

# Estimated cost per image generation (USD)
IMAGE_COST_PER_GENERATION = {
    "flux_2_pro": 0.05,
    "seedream": 0.03,
    "nano_banana_pro": 0.04,
    "nano_banana": 0.02,
    "z_image_turbo": 0.01,
    "flux_1_1_pro": 0.04,
    "p_image_edit": 0.03,
    "sd_3_5": 0.03,
    "sdxl": 0.02,
}


@dataclass
class CostTracker:
    """Tracks costs for a single pipeline run."""

    pipeline_run_id: str
    project_id: str
    user_id: str = ""
    pipeline_type: str = ""

    # LLM accumulators
    llm_provider: str = ""
    llm_model: str = ""
    llm_calls: int = 0
    llm_tokens_in: int = 0
    llm_tokens_out: int = 0

    # Image generation accumulators
    image_provider: str = ""
    image_model: str = ""
    image_generations: int = 0

    def record_llm_call(
        self,
        model: str = "",
        tokens_in: int = 0,
        tokens_out: int = 0,
        provider: str = "xai",
    ):
        """Record an LLM API call with token usage."""
        self.llm_provider = provider
        if model:
            self.llm_model = model
        self.llm_calls += 1
        self.llm_tokens_in += tokens_in
        self.llm_tokens_out += tokens_out

    def record_image_generation(
        self,
        model: str = "",
        count: int = 1,
        provider: str = "replicate",
    ):
        """Record image generation(s)."""
        self.image_provider = provider
        if model:
            self.image_model = model
        self.image_generations += count

    def estimate_llm_cost(self) -> float:
        """Estimate LLM cost based on token usage and model pricing."""
        input_rate = LLM_COST_PER_1K_INPUT.get(self.llm_model, 0.003)
        output_rate = LLM_COST_PER_1K_OUTPUT.get(self.llm_model, 0.015)
        return (self.llm_tokens_in / 1000 * input_rate) + (
            self.llm_tokens_out / 1000 * output_rate
        )

    def estimate_image_cost(self) -> float:
        """Estimate image generation cost."""
        rate = IMAGE_COST_PER_GENERATION.get(self.image_model, 0.03)
        return self.image_generations * rate

    def save(self):
        """Write cost record to cost_tracking table."""
        try:
            from greenlight.core.supabase_client import get_admin_client

            llm_cost = self.estimate_llm_cost()
            image_cost = self.estimate_image_cost()
            total_cost = llm_cost + image_cost

            # Skip if nothing was tracked
            if self.llm_calls == 0 and self.image_generations == 0:
                return

            client = get_admin_client()
            client.table("cost_tracking").insert(
                {
                    "pipeline_run_id": self.pipeline_run_id,
                    "project_id": self.project_id,
                    "user_id": self.user_id or None,
                    "pipeline_type": self.pipeline_type,
                    "llm_provider": self.llm_provider,
                    "llm_model": self.llm_model,
                    "llm_calls": self.llm_calls,
                    "llm_tokens_in": self.llm_tokens_in,
                    "llm_tokens_out": self.llm_tokens_out,
                    "llm_estimated_cost_usd": llm_cost,
                    "image_provider": self.image_provider,
                    "image_model": self.image_model,
                    "image_generations": self.image_generations,
                    "image_estimated_cost_usd": image_cost,
                    "total_estimated_cost_usd": total_cost,
                }
            ).execute()

            logger.info(
                f"Cost tracked for {self.pipeline_type}: "
                f"LLM={self.llm_calls} calls/${llm_cost:.4f}, "
                f"Images={self.image_generations}/${image_cost:.4f}, "
                f"Total=${total_cost:.4f}"
            )
        except Exception as e:
            logger.warning(f"Failed to save cost tracking: {e}")
