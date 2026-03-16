"""
Pipeline Context adapter for Project Greenlight.

Creates a temporary filesystem that mirrors the project directory structure.
Syncs data from Supabase before pipeline execution and uploads results after.

This adapter allows ALL existing pipeline code to run unchanged - they still
use Path(project_path) for file I/O, but the path points to a temp directory.
"""

import asyncio
import json
import shutil
import tempfile
from pathlib import Path

from greenlight.core.dal import DAL
from greenlight.core.storage_service import StorageService
from greenlight.utils.async_files import (
    async_write_text,
    async_write_bytes,
    async_read_text,
    async_read_bytes,
)


class PipelineContext:
    """
    Manages a temporary project directory for pipeline execution.

    Usage:
        ctx = PipelineContext(project_id, supabase_client)
        await ctx.setup(needed=["world_bible/pitch.md", "world_bible/world_config.json"])

        # Pipeline runs against temp directory
        pipeline = WriterPipeline(project_path=ctx.project_path, ...)
        result = await pipeline.run()

        # Sync results back to Supabase
        await ctx.sync_back(outputs=["world_bible/world_config.json"])
        await ctx.cleanup()
    """

    def __init__(self, project_id: str, client):
        self.project_id = project_id
        self.dal = DAL(client)
        # Storage uses admin client to bypass bucket RLS for pipeline writes
        self.storage = StorageService()
        self.temp_dir: Path | None = None

    @property
    def project_path(self) -> Path:
        """Return the temp directory path (drop-in replacement for project_path)."""
        if self.temp_dir is None:
            raise RuntimeError("PipelineContext not set up. Call setup() first.")
        return self.temp_dir

    async def setup(self, needed: list[str] = None):
        """
        Create temp directory and download needed files from Supabase.

        Args:
            needed: List of relative file paths the pipeline needs.
                    e.g., ["world_bible/pitch.md", "world_bible/world_config.json"]
        """
        self.temp_dir = Path(tempfile.mkdtemp(prefix=f"gl_{self.project_id[:8]}_"))

        # Create standard directory structure
        for subdir in [
            "world_bible", "scripts", "storyboard", "references",
            "storyboard_output/generated", "outlines", "ingestion",
            "checkpoints",
        ]:
            (self.temp_dir / subdir).mkdir(parents=True, exist_ok=True)

        if needed:
            await asyncio.gather(*[self._download_file(f) for f in needed])

    async def _download_file(self, relative_path: str):
        """Download a file from Supabase to the temp directory."""
        target = self.temp_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)

        # Map file paths to DAL methods
        if relative_path == "world_bible/pitch.md":
            content = self.dal.get_pitch(self.project_id)
            await async_write_text(target, content, encoding="utf-8")

        elif relative_path == "world_bible/world_config.json":
            config = self.dal.get_world_config(self.project_id)
            # Remove computed imagePath fields
            for entity_type in ["characters", "locations", "props"]:
                for entity in config.get(entity_type, []):
                    entity.pop("imagePath", None)
            await async_write_text(target, json.dumps(config, indent=2), encoding="utf-8")

        elif relative_path == "outlines/outline_variants.json":
            data = self.dal.get_outlines(self.project_id)
            # Extract just the variants data
            await async_write_text(target, json.dumps(data.get("variants", {}), indent=2), encoding="utf-8")

        elif relative_path == "outlines/confirmed_outline.json":
            data = self.dal.get_confirmed_outline(self.project_id)
            if data:
                await async_write_text(target, json.dumps(data, indent=2), encoding="utf-8")

        elif relative_path == "storyboard/visual_script.json":
            script = self.dal.get_visual_script(self.project_id)
            await async_write_text(target, json.dumps(script, indent=2), encoding="utf-8")

        elif relative_path == "storyboard/prompts.json":
            prompts = self.dal.get_prompts(self.project_id)
            await async_write_text(target, json.dumps(prompts, indent=2), encoding="utf-8")

        elif relative_path == "ingestion/confirmed_entities.json":
            entities = self.dal.get_confirmed_entities(self.project_id)
            await async_write_text(target, json.dumps(entities, indent=2), encoding="utf-8")

        elif relative_path == "ingestion/source_text.json":
            data = self.dal.get_ingestion_data(self.project_id)
            source_text = data.get("source_text", "")
            await async_write_text(target, json.dumps({
                "text": source_text,
                "char_count": len(source_text),
            }, indent=2), encoding="utf-8")

        elif relative_path == "ingestion/extracted_entities.json":
            data = self.dal.get_ingestion_data(self.project_id)
            await async_write_text(target, json.dumps(data.get("extracted_entities", {}), indent=2), encoding="utf-8")

        elif relative_path.startswith("references/"):
            # Download reference image from storage
            filename = Path(relative_path).name
            try:
                image_data = self.storage.download_image(
                    "references", f"{self.project_id}/{filename}"
                )
                await async_write_bytes(target, image_data)
            except Exception:
                pass  # Reference might not exist yet

    async def download_all_references(self):
        """Download all reference images for the project."""
        files = self.storage.list_files("references", self.project_id)
        for filename in files:
            try:
                image_data = self.storage.download_image(
                    "references", f"{self.project_id}/{filename}"
                )
                target = self.temp_dir / "references" / filename
                await async_write_bytes(target, image_data)
            except Exception:
                pass

    async def sync_back(self, outputs: list[str] = None):
        """
        Upload output files from temp directory back to Supabase.

        Args:
            outputs: List of relative file paths the pipeline produced.
        """
        if not outputs or self.temp_dir is None:
            return

        for file_path in outputs:
            await self._upload_file(file_path)

    async def _upload_file(self, relative_path: str):
        """Upload a file from temp directory to Supabase."""
        source = self.temp_dir / relative_path

        if not source.exists():
            return

        # Map file paths to DAL methods
        if relative_path == "world_bible/world_config.json":
            content = await async_read_text(source, encoding="utf-8")
            config = json.loads(content)
            self.dal.save_world_config(self.project_id, config)

        elif relative_path == "scripts/script.md":
            # Script is informational, saved as part of world config or separately
            pass

        elif relative_path == "outlines/outline_variants.json":
            content = await async_read_text(source, encoding="utf-8")
            data = json.loads(content)
            self.dal.save_outlines(self.project_id, {"variants": data, "status": "draft"})

        elif relative_path == "outlines/confirmed_outline.json":
            content = await async_read_text(source, encoding="utf-8")
            data = json.loads(content)
            self.dal.save_confirmed_outline(self.project_id, data)

        elif relative_path == "storyboard/visual_script.json":
            content = await async_read_text(source, encoding="utf-8")
            script = json.loads(content)
            self.dal.save_visual_script(self.project_id, script)

        elif relative_path == "storyboard/prompts.json":
            content = await async_read_text(source, encoding="utf-8")
            prompts = json.loads(content)
            self.dal.save_prompts(self.project_id, prompts)

        elif relative_path == "ingestion/extracted_entities.json":
            content = await async_read_text(source, encoding="utf-8")
            data = json.loads(content)
            self.dal.save_extracted_entities(self.project_id, data)

        elif relative_path == "ingestion/confirmed_entities.json":
            content = await async_read_text(source, encoding="utf-8")
            data = json.loads(content)
            self.dal.save_confirmed_entities(self.project_id, data)

        elif relative_path == "ingestion/source_text.json":
            content = await async_read_text(source, encoding="utf-8")
            data = json.loads(content)
            text = data.get("text", "")
            self.dal.save_source_text(self.project_id, text)

        elif relative_path == "ingestion/chunks.json":
            content = await async_read_text(source, encoding="utf-8")
            chunks = json.loads(content)
            self.dal.save_chunks(self.project_id, chunks)

    async def sync_generated_images(self):
        """Upload all generated storyboard images from temp directory to storage."""
        gen_dir = self.temp_dir / "storyboard_output" / "generated"
        if not gen_dir.exists():
            return

        for image_file in gen_dir.glob("*.png"):
            image_data = await async_read_bytes(image_file)
            self.storage.upload_image(
                "storyboard", self.project_id, image_file.name, image_data
            )

    async def sync_reference_images(self, skip_tags: set[str] | None = None):
        """Upload all reference images from temp directory to storage.

        Args:
            skip_tags: Optional set of entity tags to skip (e.g. user-uploaded).
                       A file is skipped when its stem exactly matches a tag or
                       starts with ``{tag}_`` (covers directional variants).
        """
        refs_dir = self.temp_dir / "references"
        if not refs_dir.exists():
            return

        for image_file in refs_dir.glob("*.png"):
            if skip_tags:
                stem = image_file.stem
                should_skip = any(
                    stem == tag or stem.startswith(f"{tag}_")
                    for tag in skip_tags
                )
                if should_skip:
                    continue
            image_data = await async_read_bytes(image_file)
            self.storage.upload_image(
                "references", self.project_id, image_file.name, image_data
            )

    async def cleanup(self):
        """Remove the temporary directory."""
        if self.temp_dir and self.temp_dir.exists():
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None
