"""
HTTP client wrappers for external services.

CineProAgent — Prompt engineering engine (staging + parallel generation)
Lucidboard   — Multi-model asset generation with timeline UI
Quora        — Cognitive engine (vision analysis, narrative evaluation)

All clients are async, use aiohttp sessions, and inject API keys from settings.
Greenlight acts as a proxy — the frontend never talks to these services directly.
"""

import logging
from typing import Any, Optional

import aiohttp

from greenlight.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

class ServiceError(Exception):
    """Raised when an external service returns a non-2xx response."""
    def __init__(self, service: str, status: int, message: str):
        self.service = service
        self.status = status
        super().__init__(f"{service} error {status}: {message}")


async def _request(
    method: str,
    url: str,
    *,
    api_key: str = "",
    service_name: str = "external",
    json: Any = None,
    params: dict = None,
    timeout_s: int = 120,
) -> dict:
    """Generic async HTTP request with error handling."""
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["X-API-Key"] = api_key

    try:
        timeout = aiohttp.ClientTimeout(total=timeout_s)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(
                method, url, json=json, params=params, headers=headers
            ) as resp:
                body = await resp.json()
                if resp.status >= 400:
                    detail = body.get("detail", body.get("error", str(body)))
                    raise ServiceError(service_name, resp.status, str(detail))
                return body
    except aiohttp.ClientError as exc:
        raise ServiceError(service_name, 0, f"Connection error: {exc}") from exc


# ===========================================================================
# CineProAgent Client
# ===========================================================================

class CineProClient:
    """
    Client for CineProAgent — the prompt engineering engine.

    Pipeline:
        1. /estimate  — Get cost/token estimates before committing
        2. /stage     — Claude Haiku stages visual script into scene graph
        3. /generate  — Grok 4.1 Fast generates 4 prompt types in parallel
        4. /session/{id} — Poll session status
    """

    def __init__(self):
        self.base_url = settings.cinepro_api_url.rstrip("/")
        self.api_key = settings.cinepro_api_key

    async def health(self) -> dict:
        """Check CineProAgent health."""
        return await _request(
            "GET", f"{self.base_url}/health",
            service_name="CineProAgent",
        )

    async def estimate(self, visual_script: dict, world_config: dict) -> dict:
        """
        Get cost/token estimate for generating prompts.

        Returns: {estimated_cost, estimated_tokens, scene_count, frame_count, ...}
        """
        return await _request(
            "POST", f"{self.base_url}/api/cinepro/estimate",
            json={"visual_script": visual_script, "world_config": world_config},
            api_key=self.api_key,
            service_name="CineProAgent",
        )

    async def stage(
        self,
        visual_script: dict,
        world_config: dict,
        entities: list[dict],
        reference_urls: dict[str, str] | None = None,
    ) -> dict:
        """
        Stage visual script with Claude Haiku — enriches the scene graph.

        Returns: {session_id, status, staged_scenes, ...}
        """
        return await _request(
            "POST", f"{self.base_url}/api/cinepro/stage",
            json={
                "visual_script": visual_script,
                "world_config": world_config,
                "entities": entities,
                "reference_urls": reference_urls or {},
            },
            api_key=self.api_key,
            service_name="CineProAgent",
            timeout_s=180,  # Staging can take longer
        )

    async def generate(self, session_id: str, config: dict | None = None) -> dict:
        """
        Start parallel prompt generation with Grok 4.1 Fast.

        Generates 4 prompt types: image, video, dialogue, sound.

        Returns: {session_id, status, ...}
        """
        payload: dict[str, Any] = {"session_id": session_id}
        if config:
            payload["config"] = config
        return await _request(
            "POST", f"{self.base_url}/api/cinepro/generate",
            json=payload,
            api_key=self.api_key,
            service_name="CineProAgent",
            timeout_s=300,  # Generation can be slow
        )

    async def get_session(self, session_id: str) -> dict:
        """
        Poll session status.

        Returns: {session_id, status, progress, prompts, costs, ...}
        """
        return await _request(
            "GET", f"{self.base_url}/api/cinepro/session/{session_id}",
            api_key=self.api_key,
            service_name="CineProAgent",
        )


# ===========================================================================
# Lucidboard Client
# ===========================================================================

class LucidboardClient:
    """
    Client for Lucidboard — DaVinci Resolve-style multi-model asset generation.

    Pipeline:
        1. /storyboards/import     — Import storyboard from CineProAgent output
        2. /storyboards/{id}       — Get storyboard data (frames, timeline)
        3. /storyboards/{id}/generate — Start asset generation (image/video/audio)
        4. /storyboards/{id}/jobs  — Get generation job statuses
        5. /storyboards/{id}/costs — Get cost breakdown
    """

    def __init__(self):
        self.base_url = settings.lucidboard_api_url.rstrip("/")
        self.api_key = settings.lucidboard_api_key

    async def health(self) -> dict:
        """Check Lucidboard health."""
        return await _request(
            "GET", f"{self.base_url}/health",
            service_name="Lucidboard",
        )

    async def import_storyboard(
        self,
        storyboard_data: dict,
        frame_prompts: list[dict],
        frame_tags: dict[str, list[str]] | None = None,
    ) -> dict:
        """
        Import storyboard from CineProAgent output.

        Returns: {storyboard_id, status, frame_count, ...}
        """
        return await _request(
            "POST", f"{self.base_url}/storyboards/import",
            json={
                "storyboard": storyboard_data,
                "frame_prompts": frame_prompts,
                "frame_tags": frame_tags or {},
            },
            api_key=self.api_key,
            service_name="Lucidboard",
        )

    async def get_storyboard(self, storyboard_id: str) -> dict:
        """
        Get full storyboard data including frames and timeline.

        Returns: {storyboard_id, frames, timeline, scenes, ...}
        """
        return await _request(
            "GET", f"{self.base_url}/storyboards/{storyboard_id}",
            api_key=self.api_key,
            service_name="Lucidboard",
        )

    async def start_generation(
        self,
        storyboard_id: str,
        config: dict | None = None,
    ) -> dict:
        """
        Start multi-modal asset generation.

        Config can specify per-type models:
        {
            "image_model": "flux_2_pro",
            "video_model": "veo",
            "audio_model": "elevenlabs",
            "resolution": "2K",
            "frame_filter": [frame_ids],
        }

        Returns: {job_ids, status, ...}
        """
        return await _request(
            "POST", f"{self.base_url}/storyboards/{storyboard_id}/generate",
            json=config or {},
            api_key=self.api_key,
            service_name="Lucidboard",
            timeout_s=60,
        )

    async def get_jobs(self, storyboard_id: str) -> dict:
        """
        Get all generation job statuses.

        Returns: {jobs: [{job_id, type, frame_id, status, progress, ...}]}
        """
        return await _request(
            "GET", f"{self.base_url}/storyboards/{storyboard_id}/jobs",
            api_key=self.api_key,
            service_name="Lucidboard",
        )

    async def get_costs(self, storyboard_id: str) -> dict:
        """
        Get cost breakdown for the storyboard.

        Returns: {total, by_type: {image, video, audio}, by_model, per_frame, ...}
        """
        return await _request(
            "GET", f"{self.base_url}/storyboards/{storyboard_id}/costs",
            api_key=self.api_key,
            service_name="Lucidboard",
        )

    async def get_frame_assets(self, storyboard_id: str, frame_id: str) -> dict:
        """
        Get generated assets for a specific frame.

        Returns: {frame_id, image, video, dialogue, sound, status, ...}
        """
        return await _request(
            "GET", f"{self.base_url}/storyboards/{storyboard_id}/frames/{frame_id}/assets",
            api_key=self.api_key,
            service_name="Lucidboard",
        )


# ===========================================================================
# Quora Client
# ===========================================================================

class QuoraClient:
    """
    Client for Quora — cognitive engine with vision analysis and narrative evaluation.

    Uses the lucidlines domain for creative tasks, Isaac interactor for vision.
    """

    def __init__(self):
        self.base_url = settings.quora_api_url.rstrip("/")
        self.api_key = settings.quora_api_key

    async def health(self) -> dict:
        """Check Quora health."""
        return await _request(
            "GET", f"{self.base_url}/health",
            service_name="Quora",
        )

    async def think(
        self,
        domain: str,
        task: str,
        params: dict,
    ) -> dict:
        """
        Main cognitive endpoint — routes to appropriate interactor.

        Returns: {success, result, quality, episode_id, latency_ms, ...}
        """
        return await _request(
            "POST", f"{self.base_url}/think",
            json={
                "domain": domain,
                "task": task,
                "input": {"params": params},
            },
            api_key=self.api_key,
            service_name="Quora",
            timeout_s=60,
        )

    async def evaluate(
        self,
        episode_id: str,
        score: float,
        feedback: str = "",
        rubric_scores: dict | None = None,
    ) -> dict:
        """
        Submit quality feedback for a previous /think response.
        Closes the learning loop.
        """
        return await _request(
            "POST", f"{self.base_url}/evaluate",
            json={
                "episode_id": episode_id,
                "score": score,
                "feedback": feedback,
                "rubric_scores": rubric_scores or {},
            },
            api_key=self.api_key,
            service_name="Quora",
        )

    # -- Convenience wrappers for common lucidlines tasks --

    async def analyze_image(self, image_url: str) -> dict:
        """Analyze an image using Isaac (Quora's vision interactor)."""
        return await self.think("lucidlines", "analyze_image", {"image_url": image_url})

    async def evaluate_image(self, image_url: str, criteria: str) -> dict:
        """Score image quality against criteria."""
        return await self.think(
            "lucidlines", "evaluate_image",
            {"image_url": image_url, "criteria": criteria},
        )

    async def evaluate_coherence(self, narrative: str, pattern: str = "") -> dict:
        """Score narrative coherence."""
        params: dict[str, str] = {"narrative": narrative}
        if pattern:
            params["pattern"] = pattern
        return await self.think("lucidlines", "evaluate_coherence", params)


# ===========================================================================
# Singleton factory
# ===========================================================================

_cinepro: Optional[CineProClient] = None
_lucidboard: Optional[LucidboardClient] = None
_quora: Optional[QuoraClient] = None


def get_cinepro_client() -> CineProClient:
    """Get singleton CineProAgent client."""
    global _cinepro
    if _cinepro is None:
        _cinepro = CineProClient()
    return _cinepro


def get_lucidboard_client() -> LucidboardClient:
    """Get singleton Lucidboard client."""
    global _lucidboard
    if _lucidboard is None:
        _lucidboard = LucidboardClient()
    return _lucidboard


def get_quora_client() -> QuoraClient:
    """Get singleton Quora client."""
    global _quora
    if _quora is None:
        _quora = QuoraClient()
    return _quora
