"""
Morpheus Generation Pipelines Module.

High-level orchestration of generation flows:
- OutlinePipeline: Story outline generation
- SceneWriterPipeline: Scene prose generation
- SynthesisPipeline: Context synthesis and preparation
- VerboseEventPipeline: Event description generation
"""

from .outline import OutlinePipeline
from .scene_writer import SceneWriterPipeline
from .synthesis import SynthesisPipeline

__all__ = [
    "OutlinePipeline",
    "SceneWriterPipeline",
    "SynthesisPipeline",
]
