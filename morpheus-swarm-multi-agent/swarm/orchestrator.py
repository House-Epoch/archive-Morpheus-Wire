from __future__ import annotations

from pathlib import Path

from .compatibility import capture_compatibility_baseline, snapshot_manifest_projection
from .context import build_graph_slice
from .models import AssignmentPacket, ChunkSpec, GovernorCheckpoint, WaveName
from .partition import build_chunks
from .workspace import SwarmWorkspace


PROMPT_TEMPLATES = {
    WaveName.WAVE_1_INITIAL: "agent_prompts/swarm/wave_1_extractor.md",
    WaveName.WAVE_2_REVIEW: "agent_prompts/swarm/wave_2_reviewer.md",
    WaveName.WAVE_3_ENRICHMENT: "agent_prompts/swarm/wave_3_enricher.md",
}


class SwarmOrchestrator:
    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir)
        self.workspace = SwarmWorkspace(self.project_dir)
        self.workspace.ensure_dirs()

    def bootstrap(self) -> dict:
        compatibility_path = capture_compatibility_baseline(self.project_dir, self.workspace)
        projection_path = snapshot_manifest_projection(self.project_dir, self.workspace)
        chunks = build_chunks(self.project_dir, self.workspace)
        assignments = self._build_wave_assignments(
            wave=WaveName.WAVE_1_INITIAL,
            chunks=chunks,
            compatibility_path=compatibility_path,
        )
        checkpoint = GovernorCheckpoint(
            checkpoint_id="bootstrap",
            stage="bootstrap",
            summary={
                "chunk_count": len(chunks),
                "assignment_count": len(assignments),
            },
            input_files=[str(compatibility_path)],
            notes=[
                "Compatibility baseline captured before swarm edits.",
                "Wave 1 assignments emitted without touching canonical graph state.",
            ],
        )
        if projection_path:
            checkpoint.input_files.append(str(projection_path))
        self.workspace.write_json(self.workspace.governor_dir / "bootstrap_checkpoint.json", checkpoint)
        return {
            "compatibility_path": str(compatibility_path),
            "projection_path": str(projection_path) if projection_path else None,
            "chunk_count": len(chunks),
            "assignment_count": len(assignments),
        }

    def prepare_wave(self, wave: WaveName) -> dict:
        chunks_path = self.workspace.partitions_dir / "chunks.json"
        if not chunks_path.exists():
            raise FileNotFoundError("No chunk partition found. Run bootstrap first.")
        chunks = [
            ChunkSpec.model_validate(item)
            for item in self.workspace.read_json(chunks_path).get("chunks", [])
        ]
        compatibility_path = self.workspace.compatibility_dir / "baseline_contract.json"
        assignments = self._build_wave_assignments(
            wave=wave,
            chunks=chunks,
            compatibility_path=compatibility_path,
        )
        checkpoint = GovernorCheckpoint(
            checkpoint_id=f"{wave.value}_prepared",
            stage=f"{wave.value}_prepared",
            summary={"assignment_count": len(assignments)},
            input_files=[str(compatibility_path)] if compatibility_path.exists() else [],
            notes=[
                f"{wave.value} assignments prepared.",
                "Canonical graph remains unchanged until Morpheus decisions are applied.",
            ],
        )
        self.workspace.write_json(
            self.workspace.governor_dir / f"{wave.value}_checkpoint.json",
            checkpoint,
        )
        return {"wave": wave.value, "assignment_count": len(assignments)}

    def summarize(self) -> dict:
        summary: dict[str, dict[str, int]] = {}
        for wave in WaveName:
            summary[wave.value] = {
                "assignments": len(self.workspace.list_json_files(self.workspace.wave_dir(wave, "assignments"))),
                "candidate_op_files": len(self.workspace.list_jsonl_files(self.workspace.wave_dir(wave, "candidate_ops"))),
                "finding_files": len(self.workspace.list_jsonl_files(self.workspace.wave_dir(wave, "findings"))),
                "decision_files": len(self.workspace.list_jsonl_files(self.workspace.wave_dir(wave, "decisions"))),
            }
        return {
            "project_dir": str(self.project_dir),
            "workspace": str(self.workspace.root),
            "waves": summary,
        }

    def _build_wave_assignments(
        self,
        wave: WaveName,
        chunks: list[ChunkSpec],
        compatibility_path: Path,
    ) -> list[AssignmentPacket]:
        assignments: list[AssignmentPacket] = []
        for chunk in chunks:
            graph_slice_path = build_graph_slice(self.project_dir, chunk, self.workspace)
            packet = AssignmentPacket(
                assignment_id=f"{wave.value}__{chunk.chunk_id}",
                wave=wave,
                role=self._role_for_wave(wave),
                chunk=chunk,
                prompt_template=PROMPT_TEMPLATES[wave],
                graph_slice_path=str(graph_slice_path),
                compatibility_path=str(compatibility_path),
                expected_output_path=str(self._expected_output_path(wave, chunk)),
                notes=self._notes_for_wave(wave),
                payload={
                    "project_dir": str(self.project_dir),
                    "graph_workspace": str(self.workspace.root),
                    "preserve_contracts": True,
                    "write_mode": "sidecar_only",
                },
            )
            out_path = self.workspace.wave_dir(wave, "assignments") / f"{chunk.chunk_id}.json"
            self.workspace.write_json(out_path, packet)
            assignments.append(packet)
        return assignments

    def _expected_output_path(self, wave: WaveName, chunk: ChunkSpec) -> Path:
        if wave == WaveName.WAVE_2_REVIEW:
            return self.workspace.wave_dir(wave, "findings") / f"{chunk.chunk_id}.jsonl"
        return self.workspace.wave_dir(wave, "candidate_ops") / f"{chunk.chunk_id}.jsonl"

    @staticmethod
    def _role_for_wave(wave: WaveName) -> str:
        if wave == WaveName.WAVE_1_INITIAL:
            return "extractor"
        if wave == WaveName.WAVE_2_REVIEW:
            return "reviewer"
        return "enricher"

    @staticmethod
    def _notes_for_wave(wave: WaveName) -> list[str]:
        if wave == WaveName.WAVE_1_INITIAL:
            return [
                "Optimize for recall and chunk-local coverage.",
                "Do not mutate canonical graph files directly.",
                "Emit candidate operations only.",
            ]
        if wave == WaveName.WAVE_2_REVIEW:
            return [
                "Review chunk output against the graph slice and compatibility baseline.",
                "Flag duplicates, contradictions, and noisy claims.",
                "Do not enrich content in this wave.",
            ]
        return [
            "Enrich only after structure is stable.",
            "Use the canonical graph slice as the source of truth.",
            "Emit additive candidate operations only.",
        ]
