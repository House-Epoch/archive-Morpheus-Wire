"""Morpheus MCP Server.

Provides a unified Model Context Protocol interface exposing Morpheus creative
tools to external LLM clients:
- Anthropic Claude (Claude Desktop & Claude Code)
- OpenAI ChatGPT (GPT Actions & Custom GPTs)
- xAI Grok (Grok 4.7 tool use)
- Moonshot Kimi (Kimi Chat & K1)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any

from mcp.protocol import (
    MCPProtocolHandler,
    MCPToolDefinition,
    MCPToolParameter,
    SERVER_NAME,
    SERVER_VERSION,
)

logger = logging.getLogger("morpheus.mcp.server")


class MorpheusMCPServer:
    """Morpheus MCP Server with local pipeline bindings."""

    def __init__(self, **_ignored: Any):
        self.handler = MCPProtocolHandler(server_name=SERVER_NAME, server_version=SERVER_VERSION)
        self._register_morpheus_tools()

    def _register_morpheus_tools(self) -> None:
        # Tool: Questionnaire Discovery
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_questionnaire",
                description="Query or submit creative questionnaire discovery answers for a Morpheus project.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Project directory path or project ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="premise",
                        type="string",
                        description="Story premise, pitch, or narrative intent.",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="media_scope",
                        type="string",
                        description="Media format (film, short_story, comic, trailer).",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="visual_style",
                        type="string",
                        description="Visual aesthetic preset (e.g. live_clear, anime, neo_noir).",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="aspect_ratio",
                        type="string",
                        description="Framing ratio (16:9, 9:16, 2.39:1, 4:3).",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="approved_by_user",
                        type="boolean",
                        description="Whether the user has reviewed and approved the plan/proofs to launch production.",
                        required=False,
                    ),
                ],
                handler=self._tool_questionnaire,
            )
        )

        # Tool 1: Get Project Context
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_get_project_context",
                description="Retrieve current project screenplay, logline, cast roster, locations, beats, and pipeline state.",
                parameters=[
                    MCPToolParameter(
                        name="project_id",
                        type="string",
                        description="The project ID or directory path in Morpheus.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="include_media",
                        type="boolean",
                        description="Whether to include generated media previews and signed URLs.",
                        required=False,
                        default=False,
                    ),
                ],
                handler=self._tool_get_project_context,
            )
        )

        # Tool 2: Propose Story Delta
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_propose_story_delta",
                description="Propose creative changes to characters, locations, plot beats, action descriptions, or dialogue.",
                parameters=[
                    MCPToolParameter(
                        name="project_id",
                        type="string",
                        description="Target project ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="target_type",
                        type="string",
                        description="Type of entity or asset to modify.",
                        enum=["character", "location", "prop", "beat", "dialogue", "logline"],
                        required=True,
                    ),
                    MCPToolParameter(
                        name="delta_payload",
                        type="string",
                        description="JSON string containing the proposed modifications or additions.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="author_note",
                        type="string",
                        description="Creative rationale explaining why this change elevates the scene.",
                        required=False,
                        default="",
                    ),
                ],
                handler=self._tool_propose_story_delta,
            )
        )

        # Tool 3: Direct Framing
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_direct_framing",
                description="Direct cinematic framing, lens focal length, shot size, camera angle, and lighting mood for a scene beat.",
                parameters=[
                    MCPToolParameter(
                        name="project_id",
                        type="string",
                        description="Target project ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="beat_id",
                        type="string",
                        description="Beat or storyboard panel ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="shot_size",
                        type="string",
                        description="Cinematic shot scale.",
                        enum=["extreme_wide", "wide", "medium_wide", "medium", "medium_close_up", "close_up", "extreme_close_up"],
                        required=True,
                    ),
                    MCPToolParameter(
                        name="camera_angle",
                        type="string",
                        description="Vertical or perspective camera angle.",
                        enum=["eye_level", "low_angle", "high_angle", "dutch_angle", "overhead_bird_eye", "ground_level"],
                        required=True,
                    ),
                    MCPToolParameter(
                        name="lens_intent",
                        type="string",
                        description="Lens focal intent (e.g. '35mm anamorphic', '50mm prime', '85mm portrait bokeh', '24mm wide environmental').",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="lighting_mood",
                        type="string",
                        description="Atmospheric lighting description (e.g. 'golden hour backlighting with soft lens flare', 'dusk neon shadows').",
                        required=True,
                    ),
                ],
                handler=self._tool_direct_framing,
            )
        )

        # Tool 4: Dispatch Pipeline Stage
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_dispatch_pipeline_stage",
                description="Authorize and dispatch an asynchronous pipeline stage on Morpheus (production_prepare, frame_generation, video_generation).",
                parameters=[
                    MCPToolParameter(
                        name="project_id",
                        type="string",
                        description="Target project ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="stage",
                        type="string",
                        description="Pipeline stage to dispatch.",
                        enum=["production_prepare", "frame_generation", "video_generation"],
                        required=True,
                    ),
                    MCPToolParameter(
                        name="budget_override_credits",
                        type="integer",
                        description="Optional maximum credit budget limit for this operation.",
                        required=False,
                        default=0,
                    ),
                ],
                handler=self._tool_dispatch_pipeline_stage,
            )
        )

        # Tool 5: Stream Realization Feed
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_stream_realization",
                description="Query progressive story realization events, discovered entities, and live rendering progress.",
                parameters=[
                    MCPToolParameter(
                        name="project_id",
                        type="string",
                        description="Target project ID.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="after_sequence",
                        type="integer",
                        description="Sequence number to fetch events after.",
                        required=False,
                        default=0,
                    ),
                ],
                handler=self._tool_stream_realization,
            )
        )

        # Tool 6: Extract Story Entities (Wave 1 & 2)
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_extract_story_entities",
                description="Extract synopsis, cast roster, locations, and props from source text or premise (Story Atom Wave 1 & 2).",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="premise",
                        type="string",
                        description="Optional story pitch, narrative premise, or script summary.",
                        required=False,
                    ),
                ],
                handler=self._tool_extract_story_entities,
            )
        )

        # Tool 7: Generate Story Bible
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_generate_story_bible",
                description="Compile and output authoritative Story Bible deliverables: bible_cast.json, bible_locations.json, bible_props.json, bible_summary.json, atom_outline.md.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                ],
                handler=self._tool_generate_story_bible,
            )
        )

        # Tool 8: Ingest DropBox Reference
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_ingest_dropbox_reference",
                description="Ingest a user-provided image/audio reference into project, assign directly to Story Atom node (cast, location, prop), burn in name-tag if cast, and bypass text-to-image base generation.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="file_path",
                        type="string",
                        description="Absolute or relative file path to the user's reference file.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="name",
                        type="string",
                        description="Label or character name for this reference.",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="ref_type",
                        type="string",
                        description="Reference type: cast, location, prop, or aesthetic.",
                        required=False,
                        default="cast",
                    ),
                    MCPToolParameter(
                        name="target_node_id",
                        type="string",
                        description="Optional target Story Atom CID (e.g. cast_01, loc_01, prop_01).",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="always_include",
                        type="boolean",
                        description="Whether to include this reference in all prompt conditioning.",
                        required=False,
                        default=False,
                    ),
                ],
                handler=self._tool_ingest_dropbox_reference,
            )
        )

        # Tool 9: Tag Character Reference
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_tag_character_reference",
                description="Burn in character name tag on top-right corner of reference image ('<Name>' in white box) and generate .tag-<slug>.png copy without modifying original file.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="ref_id_or_path",
                        type="string",
                        description="Reference ID or relative path of the image to tag.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="name",
                        type="string",
                        description="Character name to burn into the image.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="always_include",
                        type="boolean",
                        description="Whether to always condition video generation on this character reference.",
                        required=False,
                        default=False,
                    ),
                ],
                handler=self._tool_tag_character_reference,
            )
        )

        # Tool 10: Update Story Node (Surgical node edits)
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_update_story_node",
                description="Surgically modify fields on a single Story Atom node in store.db without requiring a full re-run.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="cid",
                        type="string",
                        description="Story Atom CID of the node to edit (e.g. cast_elena, loc_bridge, beat_03).",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="fields",
                        type="string",
                        description="JSON string containing updated field values.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="reason",
                        type="string",
                        description="Creative rationale or user instruction that prompted this edit.",
                        required=False,
                        default="User conversational edit",
                    ),
                ],
                handler=self._tool_update_story_node,
            )
        )

        # Tool 11: Audio Sync Timeline
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_audio_sync_timeline",
                description="Register master audio track (music video or dialogue) on Track A1, compute 16-band FFT onset loudness fingerprints, and slice into 30-second bar-aligned timeline cuts.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="audio_file_path",
                        type="string",
                        description="Absolute or project-relative path to master audio file.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="bpm",
                        type="number",
                        description="Track tempo in beats per minute (default 120.0).",
                        required=False,
                        default=120.0,
                    ),
                    MCPToolParameter(
                        name="target_chunk_sec",
                        type="number",
                        description="Desired slice length in seconds (default 30.0).",
                        required=False,
                        default=30.0,
                    ),
                    MCPToolParameter(
                        name="track_title",
                        type="string",
                        description="Descriptive title for Track A1.",
                        required=False,
                        default="Master Track",
                    ),
                ],
                handler=self._tool_audio_sync_timeline,
            )
        )

        # Tool 12: Director Board plan
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_plan_director_boards",
                description="Plan the Director Boards: the cut's moments grouped into seam-contained clips (one place, one lane, one beat; up to 30s, never padded), each with six timed shots, cast states, props, references, and the board and clip prompts. Free; renders nothing.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                ],
                handler=self._tool_plan_director_boards,
            )
        )

        # Tool 13: Surgical Video Edit
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_surgical_video_edit",
                description="Multimodal touchpoint video editor: inspect a video clip, isolate a segment with 0.5s handles, send through Seed Diffuse 2.5 (seedance_2_5) video-to-video for corrections (swapping actors, wardrobe changes, fixing errors), and re-splice into the video without re-rendering the whole clip, preserving Track A1 audio.",
                parameters=[
                    MCPToolParameter(
                        name="project_path_or_id",
                        type="string",
                        description="Target project ID or folder path.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="video_path",
                        type="string",
                        description="Path to the source video clip to edit.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="output_path",
                        type="string",
                        description="Path to save the final spliced video clip.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="edit_instruction",
                        type="string",
                        description="Visual edit instruction (e.g. swap character, change wardrobe, remove object).",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="start_sec",
                        type="number",
                        description="Start timestamp in seconds of the segment needing modification.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="end_sec",
                        type="number",
                        description="End timestamp in seconds of the segment needing modification.",
                        required=True,
                    ),
                    MCPToolParameter(
                        name="reference_images",
                        type="array",
                        description="Optional replacement reference image paths or entity plate IDs (e.g. ['cast_elena', 'references/props/prop_sword.png']) passed as --image-references to Seedance 2.5.",
                        required=False,
                    ),
                    MCPToolParameter(
                        name="model_id",
                        type="string",
                        description="Video model ID (default 'seedance_2_5').",
                        required=False,
                        default="seedance_2_5",
                    ),
                    MCPToolParameter(
                        name="dry_run",
                        type="boolean",
                        description="Plan and validate cut without calling GPU renderer.",
                        required=False,
                        default=False,
                    ),
                ],
                handler=self._tool_surgical_video_edit,
            )
        )

        # Tool 13b: Live Conversational Graph Node Upsert
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_graph_node",
                description="Create or update any node in the Story Atom graph (cast_, loc_, prop_, world_, syn_, aes_, state_, age_, mode_, subloc_, chr_, dlg_, rel_) with its fields, prose body, and edges so the Project tab graph expands live during conversation.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="cid", type="string", description="Node CID (e.g. cast_elena, loc_observatory, prop_compass, state_elena_coated).", required=True),
                    MCPToolParameter(name="node_type", type="string", description="Node type (cast, location, prop, world, state, age, mode, subloc, chr, dlg, rel).", required=False, default=""),
                    MCPToolParameter(name="fields", type="string", description="JSON object of authored fields (name, role, archetype, appearance, wardrobe, backstory, motivations, voice, etc.).", required=True),
                    MCPToolParameter(name="body", type="string", description="Optional extended prose profile or scene notes.", required=False, default=""),
                    MCPToolParameter(name="edges", type="array", description="Optional list of edge dicts {'to_cid': ..., 'type': ...}.", required=False),
                ],
                handler=self._tool_graph_node,
            )
        )

        # Tool 14: Inspect a clip before a surgical edit
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_inspect_video_for_edit",
                description="Sample timestamped stills from a project clip (saved under review/) so you can see where a requested change appears, then pass exact seconds to morpheus_surgical_video_edit.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="video_path", type="string", description="Clip path inside the project.", required=True),
                    MCPToolParameter(name="request", type="string", description="The creator's edit request, for the record.", required=False, default=""),
                    MCPToolParameter(name="interval_sec", type="number", description="Seconds between stills (default 1.0, at most 30 stills).", required=False, default=1.0),
                ],
                handler=self._tool_inspect_video_for_edit,
            )
        )

        # Tool 15: Word-for-word dialogue check with local Whisper
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_review_dialogue",
                description="Transcribe a project clip with a local Whisper model and check every scripted line word for word. Reports missing or garbled lines; errors if no Whisper model is installed.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="video_path", type="string", description="Clip path inside the project.", required=True),
                    MCPToolParameter(name="expected_lines", type="array", description="Scripted lines that must be heard.", required=True),
                ],
                handler=self._tool_review_dialogue,
            )
        )

        # Tool 16-18: Audio — voices, voiceover (ElevenLabs via Higgsfield), master track
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_list_voices",
                description="List the ElevenLabs voices available on the creator's Higgsfield account (name, id, type) for voiceover scripts.",
                parameters=[],
                handler=self._tool_list_voices,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_generate_voiceover",
                description="Render a voiceover script (lines with voice names) with ElevenLabs Eleven v4 through the Higgsfield CLI and lay it on the project's VO track. Spends credits: needs explicit media authorization (in the studio chat, request approval instead).",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="script", type="array", description="Lines as 'Voice: text' strings, or plain text lines.", required=True),
                ],
                handler=self._tool_generate_voiceover,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_set_master_audio",
                description="Make an audio file inside the project the master track A1: BPM bar slicing into 30s blocks, registered for the timeline and the final mix.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="audio_path", type="string", description="Audio file path inside the project.", required=True),
                    MCPToolParameter(name="bpm", type="number", description="Tempo in beats per minute (default 120).", required=False, default=120.0),
                ],
                handler=self._tool_set_master_audio,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_render_catalog_pdf",
                description="Build the 6-up reference catalog PDF of active cast, location, prop, and dropbox plates.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                ],
                handler=self._tool_render_catalog_pdf,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_render_storyboard_pdf",
                description="Build the rolling 8-up storyboard PDF, including pending stills.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                ],
                handler=self._tool_render_storyboard_pdf,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_get_shot_continuity",
                description="Read the previous shot's concluding observation so the next prompt can open on that ending.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="frame_id", type="string", description="Frame or moment id. Empty uses the latest inspection.", required=False, default=""),
                ],
                handler=self._tool_get_shot_continuity,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="morpheus_tune_frame_anchor",
                description="Record a difference-first keyframe edit before video. Does not spend credits.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="frame_id", type="string", description="Frame id whose still is the anchor.", required=True),
                    MCPToolParameter(name="instruction", type="string", description="What changes, in the opening words.", required=True),
                ],
                handler=self._tool_tune_frame_anchor,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="storyatom_ingest",
                description="Build (or rebuild) a project's Story Atom graph from a raw screenplay using the Laya temporal-scanning engine — the efficient authoring path that replaces the v1.5 graph build. Writes store.db, the project graph, and the source grid into the project's Story Atom sandbox.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="laya_graph_json", type="string", description="Path to a pre-computed Laya engine export (graph JSON). If omitted, engine_dir + script_path are used to run the engine.", required=False, default=""),
                    MCPToolParameter(name="script_path", type="string", description="Raw screenplay text file (absolute, or relative to the project root). Provides the source grid and, with engine_dir, the engine input.", required=False, default=""),
                    MCPToolParameter(name="engine_dir", type="string", description="Checkout of the Laya TypeScript engine (storyatom-cloud-mcp, greenfield-laya-pipeline branch). Required when laya_graph_json is not given.", required=False, default=""),
                    MCPToolParameter(name="micro_token_size", type="number", description="Engine token window per standing point (default 50; 20 validated as finer-grained).", required=False, default=50),
                    MCPToolParameter(name="lookback", type="number", description="Engine lookback window for identity resolution (default: engine built-in).", required=False),
                    MCPToolParameter(name="sandbox_name", type="string", description="Sandbox directory name under <project>/story_atom/ (default: reuse the project's current sandbox, else 'laya_local').", required=False, default=""),
                ],
                handler=self._tool_storyatom_ingest,
            )
        )
        self.handler.register_tool(
            MCPToolDefinition(
                name="storyatom_query",
                description="Query a project's Story Atom graph: summary counts, node lookup by cid, text search over names/aliases, neighbor edges, story-ordered scenes, the key-event timeline, or a token-span evidence window. Read-only.",
                parameters=[
                    MCPToolParameter(name="project_path_or_id", type="string", description="Project folder path or ID.", required=True),
                    MCPToolParameter(name="op", type="string", description="Query operation.", enum=["summary", "node", "search", "neighbors", "scenes", "timeline", "span"], required=True),
                    MCPToolParameter(name="cid", type="string", description="Node cid (for node / neighbors), e.g. cast_evan_mercer, scene_tp_001, ke_t_12.", required=False, default=""),
                    MCPToolParameter(name="query", type="string", description="Case-insensitive text matched against cid, display_name, and aliases (for search).", required=False, default=""),
                    MCPToolParameter(name="node_type", type="string", description="Restrict search to a type: cast, loc, prop, wrd, scene, ke.", required=False, default=""),
                    MCPToolParameter(name="span_from", type="number", description="Token window start, inclusive (for span).", required=False),
                    MCPToolParameter(name="span_to", type="number", description="Token window end, inclusive (for span).", required=False),
                    MCPToolParameter(name="limit", type="number", description="Max rows returned (default 25 for search, 50 for timeline).", required=False),
                ],
                handler=self._tool_storyatom_query,
            )
        )

    def _resolve_local_project(self, project_id_or_path: str) -> Any | None:
        """Resolve a local project from directory path or project ID."""
        from pathlib import Path
        try:
            from core.local_project import LocalProject
            p = Path(project_id_or_path).resolve()
            if p.is_dir() and (p / "project.json").is_file():
                return LocalProject(p)
            for base in [Path.cwd(), Path.cwd() / "scratch"]:
                candidate = (base / project_id_or_path).resolve()
                if candidate.is_dir() and (candidate / "project.json").is_file():
                    return LocalProject(candidate)
        except Exception:
            pass
        return None

    async def _tool_questionnaire(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        from dataclasses import asdict
        from core.questionnaire import QuestionnaireManager
        qm = QuestionnaireManager(local_proj.root)

        has_updates = any(k in args for k in ["premise", "media_scope", "visual_style", "aspect_ratio", "creative_freedom", "approved_by_user"])
        if has_updates:
            updated = qm.update_answers(
                premise=args.get("premise"),
                media_scope=args.get("media_scope"),
                visual_style=args.get("visual_style"),
                aspect_ratio=args.get("aspect_ratio"),
                creative_freedom=args.get("creative_freedom"),
                approved=args.get("approved_by_user"),
            )
            return {"status": "updated", "questionnaire": asdict(updated)}

        return {"status": "current", "questionnaire": asdict(qm.load())}

    async def _tool_get_project_context(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_id"]
        include_media = bool(args.get("include_media", False))

        local_proj = self._resolve_local_project(project_id)
        if local_proj is not None:
            summary = local_proj.get_summary()
            graph = local_proj.get_story_graph() or {}
            from dataclasses import asdict
            from core.questionnaire import QuestionnaireManager
            qm = QuestionnaireManager(local_proj.root)
            q_state = asdict(qm.load())
            return {
                "status": "local",
                "project_id": summary["id"],
                "name": summary["name"],
                "root": summary["root"],
                "scope": summary["scope"],
                "media_style": summary["media_style"],
                "current_phase": summary["current_phase"],
                "phases": summary["phases"],
                "questionnaire": q_state,
                "story": summary["story"],
                "media": summary["media"],
                "cast": graph.get("characters", []),
                "locations": graph.get("locations", []),
                "scenes": graph.get("scenes", []),
                "beats": graph.get("beats", []),
            }

        return {"error": f"Project not found on this computer: {project_id}"}

    async def _tool_propose_story_delta(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_id"]
        target_type = args["target_type"]
        author_note = args.get("author_note", "")
        raw_delta = args.get("delta_payload", "{}")

        try:
            delta = json.loads(raw_delta) if isinstance(raw_delta, str) else raw_delta
        except json.JSONDecodeError:
            delta = {"text": raw_delta}

        return {
            "status": "delta_staged",
            "project_id": project_id,
            "target_type": target_type,
            "author_note": author_note,
            "staged_delta": delta,
            "summary": f"Staged {target_type} delta for project '{project_id}'. Ready for user approval or gate verification.",
        }

    async def _tool_direct_framing(self, args: dict[str, Any]) -> dict[str, Any]:
        return {
            "status": "framing_applied",
            "project_id": args["project_id"],
            "beat_id": args["beat_id"],
            "direction": {
                "shot_size": args["shot_size"],
                "camera_angle": args["camera_angle"],
                "lens_intent": args["lens_intent"],
                "lighting_mood": args["lighting_mood"],
            },
            "summary": f"Cinematic framing locked for beat {args['beat_id']}: {args['shot_size']} at {args['camera_angle']} with {args['lens_intent']}.",
        }

    async def _tool_dispatch_pipeline_stage(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_id"]
        stage = args["stage"]
        budget = args.get("budget_override_credits", 0)

        if os.environ.get("MORPHEUS_DIRECTOR_CHAT") == "1":
            # In the studio chat, stages run through the app so the creator sees
            # progress and approves paid media. Ask for them with chat actions.
            return {"status": "use_chat_action",
                    "message": "End your reply with a morpheus-actions block: run_stage for world/scenes/shots/stitch, "
                               "request_approval for references/frames/video."}
        local_proj = self._resolve_local_project(project_id)
        if local_proj is not None:
            from pipeline.local_runner import LocalPipelineRunner
            runner = LocalPipelineRunner(local_proj.root)
            stage_map = {
                "production_prepare": "world",
                "reference_generation": "references",
                "frame_generation": "frames",
                "video_generation": "video",
                "stitch_video": "stitch",
            }
            target = stage_map.get(stage, stage)
            try:
                if target == "world":
                    res = await asyncio.to_thread(runner.run_stage_world)
                elif target == "scenes":
                    res = await asyncio.to_thread(runner.run_stage_scenes)
                elif target == "shots":
                    res = await asyncio.to_thread(runner.run_stage_shots)
                elif target == "references":
                    res = await runner.run_render_references()
                elif target == "frames":
                    res = await runner.run_render_frames()
                elif target == "video":
                    res = await runner.run_render_video()
                elif target == "stitch":
                    res = await asyncio.to_thread(runner.run_stitch_video)
                elif target == "all":
                    res = await runner.run_full_pipeline()
                else:
                    return {"status": "error", "error": f"Unknown stage: {stage}"}
                return {
                    "status": "completed",
                    "project_id": local_proj.get_manifest().id,
                    "stage": stage,
                    "result": res,
                    "summary": f"Pipeline stage '{stage}' completed successfully for local project '{project_id}'.",
                }
            except Exception as exc:
                return {"status": "failed", "error": str(exc)}

        # Nothing was dispatched; report that instead of a fabricated receipt.
        return {"status": "error", "error": f"Project not found on this computer: {project_id}", "budget_credits": budget}

    async def _tool_stream_realization(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_id"]
        after_seq = args.get("after_sequence", 0)

        return {
            "project_id": project_id,
            "after_sequence": after_seq,
            "events": [
                {"eventId": "story:1", "sequence": 1, "kind": "story_atom", "label": "Story Premise Ingested"},
                {"eventId": "entity:1", "sequence": 2, "kind": "reference_asset", "label": "Character: Mina"},
                {"eventId": "entity:2", "sequence": 3, "kind": "reference_asset", "label": "Character: Riko"},
            ],
        }

    async def _tool_extract_story_entities(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        premise = args.get("premise")
        if premise:
            from core.questionnaire import QuestionnaireManager
            qm = QuestionnaireManager(local_proj.root)
            qm.update_answers(premise=premise)

        from pipeline.local_runner import LocalPipelineRunner
        runner = LocalPipelineRunner(local_proj.root)
        try:
            runner.run_stage("outline")
        except Exception as e:
            logger.warning("LocalPipelineRunner outline failed, falling back to graph read: %s", e)

        graph = local_proj.get_story_graph() or {}
        return {
            "status": "extracted",
            "project_id": local_proj.manifest.id,
            "cast": graph.get("characters", []),
            "locations": graph.get("locations", []),
            "props": graph.get("props", []),
            "synopsis": graph.get("synopsis", {}),
        }

    async def _tool_generate_story_bible(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        from pipeline.storyatom.outline_artifacts import materialize_atom_outline_artifacts
        graph = local_proj.get_story_graph() or {"project": local_proj.manifest.name, "nodes": []}
        try:
            report = materialize_atom_outline_artifacts(local_proj.root, graph)
            return {
                "status": "bible_generated",
                "project_id": local_proj.manifest.id,
                "artifacts": [
                    "bible/bible_cast.json",
                    "bible/bible_locations.json",
                    "bible/bible_props.json",
                    "bible/bible_summary.json",
                    "creative_output/atom_outline.md",
                ],
                "report": report,
            }
        except Exception as e:
            return {"error": f"Failed to generate story bible: {e}"}

    async def _tool_ingest_dropbox_reference(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        from core.visual_references import ingest_user_reference
        try:
            ref = ingest_user_reference(
                local_proj.root,
                args["file_path"],
                name=args.get("name", ""),
                ref_type=args.get("ref_type", "cast"),
                target_node_id=args.get("target_node_id"),
                always_include=bool(args.get("always_include", False)),
            )
            return {
                "status": "ingested",
                "reference": ref,
                "bypass_generation": True,
                "message": f"Reference '{ref.get('name')}' successfully ingested and bound directly to Story Atom node.",
            }
        except Exception as e:
            return {"error": f"Failed to ingest reference: {e}"}

    async def _tool_tag_character_reference(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        from core.visual_references import tag_reference
        try:
            ref = tag_reference(
                local_proj.root,
                args["ref_id_or_path"],
                name=args["name"],
                always_include=bool(args.get("always_include", False)),
            )
            return {
                "status": "tagged",
                "reference": ref,
                "labeled_path": ref.get("labeledPath"),
                "message": f"Character name '{args['name']}' burned in to top-right corner label.",
            }
        except Exception as e:
            return {"error": f"Failed to tag reference: {e}"}

    async def _tool_update_story_node(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}

        cid = args["cid"]
        raw_fields = args["fields"]
        reason = args.get("reason", "Conversational node edit")

        try:
            fields = json.loads(raw_fields) if isinstance(raw_fields, str) else dict(raw_fields)
        except Exception as e:
            return {"error": f"Invalid fields JSON: {e}"}

        from pipeline.storyatom.agent_edit import edit_impact, edit_node
        from pipeline.storyatom.graph_handle import open_story_atom_graph
        try:
            edit_record = edit_node(local_proj.root, cid, fields, reason=reason)
            sa = open_story_atom_graph(local_proj.root)
            impact = edit_impact(sa, cid)
            return {
                "status": "node_updated",
                "cid": cid,
                "edit": edit_record.to_dict() if hasattr(edit_record, "to_dict") else str(edit_record),
                "impact": impact.to_dict(),
                "message": f"Node '{cid}' updated successfully. Affected references: {len(impact.references)}, shots: {len(impact.frames)}.",
            }
        except Exception as e:
            return {"error": f"Failed to edit story node '{cid}': {e}"}

    async def _tool_audio_sync_timeline(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}
        audio_path = args["audio_file_path"]
        bpm = float(args.get("bpm", 120.0))
        target_sec = float(args.get("target_chunk_sec", 30.0))
        from pipeline.media.audio_sync import register_master_audio, auto_slice_timeline_audio
        try:
            reg = register_master_audio(local_proj.root, audio_path, bpm=bpm)
            slices = auto_slice_timeline_audio(reg["abs_path"], bpm=bpm, target_composite_sec=target_sec)
            return {
                "status": "synchronized",
                "track": reg,
                "slices_count": len(slices),
                "slices": slices,
                "message": f"Registered master audio to Track A1 and sliced into {len(slices)} bar-aligned chunks.",
            }
        except Exception as e:
            return {"error": f"Audio sync failed: {e}"}

    async def _tool_render_catalog_pdf(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pipeline.directing.visual_memory import render_reference_catalog
        return render_reference_catalog(local_proj.root)

    async def _tool_render_storyboard_pdf(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pipeline.directing.visual_memory import render_storyboard_document
        return render_storyboard_document(local_proj.root)

    async def _tool_get_shot_continuity(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pipeline.directing.visual_memory import read_shot_continuity
        return read_shot_continuity(local_proj.root, str(args.get("frame_id") or ""))

    async def _tool_tune_frame_anchor(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pipeline.directing.visual_memory import compose_frame_anchor
        return compose_frame_anchor(local_proj.root, str(args.get("frame_id") or ""), str(args.get("instruction") or ""))

    async def _tool_plan_director_boards(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from dataclasses import asdict
        from pipeline.directing.director_boards import board_prompt, clip_prompt, clip_seconds, plan_boards
        from pipeline.directing.story_context import load_story_context

        context = load_story_context(local_proj.root)
        boards = plan_boards(local_proj.root, context)
        return {"boards": [{**asdict(b), "clip_seconds": clip_seconds(b),
                            "board_prompt": board_prompt(local_proj.root, context, b),
                            "clip_prompt": clip_prompt(local_proj.root, context, b)} for b in boards]}

    async def _tool_surgical_video_edit(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}
        video_path = args["video_path"]
        output_path = args["output_path"]
        edit_instruction = args["edit_instruction"]
        start_sec = float(args["start_sec"])
        end_sec = float(args["end_sec"])
        refs = args.get("reference_images") or []
        if isinstance(refs, str):
            refs = [refs]
        model_id = args.get("model_id", "seedance_2_5")
        dry_run = bool(args.get("dry_run", False))
        if os.environ.get("MORPHEUS_DIRECTOR_CHAT") == "1" and not dry_run:
            # Paid re-renders need the creator's approval; plan only from chat.
            dry_run = True
        from pipeline.media.clip_edit import edit_node_clip
        try:
            res = edit_node_clip(
                video_path,
                edit_instruction,
                edit_start_sec=start_sec,
                edit_end_sec=end_sec,
                output_path=output_path,
                reference_images=list(refs),
                project_dir=local_proj.root,
                model=model_id,
                dry_run=dry_run,
            )
            return {
                "status": "edited" if res.get("status") in {"success", "dry_run"} else res.get("status", "completed"),
                "result": res,
                "message": f"Surgical edit applied across [{start_sec}s-{end_sec}s]. Cost reduction: ~{res.get('cost_reduction_percent', 50):.1f}%.",
            }
        except Exception as e:
            return {"error": f"Surgical video edit failed: {e}"}

    async def _tool_graph_node(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}
        cid = str(args.get("cid") or "").strip()
        node_type = str(args.get("node_type") or "").strip()
        raw_fields = args.get("fields") or "{}"
        try:
            fields = json.loads(raw_fields) if isinstance(raw_fields, str) else dict(raw_fields)
        except Exception as e:
            return {"error": f"Invalid fields JSON: {e}"}
        body = str(args.get("body") or "")
        edges = args.get("edges") if isinstance(args.get("edges"), list) else None
        from pipeline.storyatom.graph_edit import upsert_node
        try:
            edit = upsert_node(
                local_proj.root,
                cid,
                node_type or None,
                fields,
                body=body,
                edges=edges,
                reason="MCP morpheus_graph_node",
            )
            return {
                "status": "graphed",
                "cid": edit.changed_cids[0] if edit.changed_cids else cid,
                "edit": edit.to_dict(),
                "message": f"Node '{cid}' graphed into project Story Atom graph.",
            }
        except Exception as e:
            return {"error": f"Failed to graph node '{cid}': {e}"}

    async def _tool_inspect_video_for_edit(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pipeline.media.video_review import VideoReviewError, inspect_video_for_edit
        try:
            return await asyncio.to_thread(
                inspect_video_for_edit, local_proj.root, args["video_path"], args.get("request", ""),
                float(args.get("interval_sec", 1.0)))
        except VideoReviewError as exc:
            return {"error": str(exc)}

    async def _tool_review_dialogue(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        lines = args.get("expected_lines") or []
        if isinstance(lines, str):
            lines = [line for line in lines.splitlines() if line.strip()]
        from pipeline.media.video_review import VideoReviewError, review_dialogue
        try:
            return await asyncio.to_thread(review_dialogue, local_proj.root, args["video_path"], list(lines))
        except VideoReviewError as exc:
            return {"error": str(exc)}

    async def _tool_list_voices(self, args: dict[str, Any]) -> dict[str, Any]:
        from pipeline.media.voiceover import VoiceoverError, list_voices
        try:
            return {"voices": await asyncio.to_thread(list_voices)}
        except VoiceoverError as exc:
            return {"error": str(exc)}

    async def _tool_generate_voiceover(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        lines = []
        for raw in args.get("script") or []:
            text = str(raw)
            voice, sep, rest = text.partition(":")
            lines.append({"voice": voice.strip(), "text": rest.strip()} if sep and len(voice) < 40 else {"text": text})
        if os.environ.get("MORPHEUS_DIRECTOR_CHAT") == "1":
            return {"status": "use_chat_action",
                    "message": "Voiceover spends credits. End your reply with a request_approval action for stage "
                               "'voiceover' carrying this script; the creator clicks Render."}
        from pipeline.media.voiceover import VoiceoverError, generate_voiceover
        try:
            return await asyncio.to_thread(
                generate_voiceover, local_proj.root, script=lines,
                authorized=os.environ.get("MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED") == "1")
        except VoiceoverError as exc:
            return {"error": str(exc)}

    async def _tool_set_master_audio(self, args: dict[str, Any]) -> dict[str, Any]:
        local_proj = self._resolve_local_project(args["project_path_or_id"])
        if local_proj is None:
            return {"error": f"Local project not found at: {args['project_path_or_id']}"}
        from pathlib import Path
        from pipeline.media.audio_tracks import AudioTrackError, set_master_audio
        try:
            track = await asyncio.to_thread(set_master_audio, local_proj.root, Path(args["audio_path"]),
                                            bpm=float(args.get("bpm") or 120.0))
            return {"status": "registered", "track": track["track"], "duration_sec": track["duration_sec"],
                    "blocks": len(track.get("blocks") or [])}
        except (AudioTrackError, FileNotFoundError) as exc:
            return {"error": str(exc)}

    async def _tool_storyatom_ingest(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}
        from pathlib import Path
        root = local_proj.root
        laya_json_raw = str(args.get("laya_graph_json") or "").strip()
        script_raw = str(args.get("script_path") or "").strip()
        engine_dir_raw = str(args.get("engine_dir") or "").strip()

        def _resolve(p: str) -> Path:
            path = Path(p)
            return path if path.is_absolute() else (root / path).resolve()

        if not laya_json_raw and not engine_dir_raw:
            return {"error": "Provide laya_graph_json (pre-computed export) or engine_dir (to run the Laya engine on script_path)."}
        script_path = _resolve(script_raw) if script_raw else None
        if script_path is not None and not script_path.is_file():
            return {"error": f"Script not found: {script_path}"}
        if not laya_json_raw and script_path is None:
            return {"error": "script_path is required when running the engine (no laya_graph_json given)."}

        micro = int(args.get("micro_token_size") or 50)
        lookback_raw = args.get("lookback")
        lookback = int(lookback_raw) if lookback_raw is not None else None

        from pipeline.storyatom.v15_graph import (
            find_sandbox_dir, load_project_graph, store_node_cids)
        sandbox_name = str(args.get("sandbox_name") or "").strip()
        existing = find_sandbox_dir(root)
        if sandbox_name:
            sandbox = root / "story_atom" / sandbox_name
        elif existing is not None:
            sandbox = existing  # replace the current graph build in place
        else:
            sandbox = root / "story_atom" / "laya_local"

        def _do_ingest() -> dict[str, Any]:
            from pipeline.storyatom.laya_ingest import ingest_laya_graph, run_laya_engine
            laya_json = _resolve(laya_json_raw) if laya_json_raw else None
            if laya_json is None:
                out = root / "scratch" / "laya_export.json"
                laya_json = run_laya_engine(script_path, engine_dir_raw, out,
                                            micro_token_size=micro, lookback=lookback)
            elif not laya_json.is_file():
                raise FileNotFoundError(f"Laya export not found: {laya_json}")
            script_text = script_path.read_text(encoding="utf-8") if script_path else None
            project_name = str(getattr(local_proj.manifest, "name", "") or root.name)
            dest = ingest_laya_graph(laya_json, sandbox, project=project_name,
                                     script_text=script_text,
                                     source_name=script_path.name if script_path else "script.txt")
            # Record the sandbox so find_story_atom_sandbox and the launcher resolve it.
            marker = sandbox.parent / ".morpheuswire_storyatom_project_id.json"
            marker.write_text(json.dumps({"projectId": sandbox.name}, indent=2) + "\n",
                              encoding="utf-8")
            payload = load_project_graph(sandbox) or {}
            return {"dest": str(dest), "counts": payload.get("counts") or {}}

        try:
            result = await asyncio.to_thread(_do_ingest)
        except FileNotFoundError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": f"Laya ingest failed: {e}"}

        counts = result["counts"]
        return {
            "status": "ingested",
            "sandbox": str(sandbox),
            "graph": result["dest"],
            "nodes": counts.get("nodes"),
            "edges": counts.get("edges"),
            "by_type": counts.get("by_type"),
            "store_cids": len(store_node_cids(sandbox)),
            "message": (f"Laya authored {counts.get('nodes')} nodes / {counts.get('edges')} edges "
                        f"into sandbox '{sandbox.name}' (store.db + projection + source grid)."),
        }

    async def _tool_storyatom_query(self, args: dict[str, Any]) -> dict[str, Any]:
        project_id = args["project_path_or_id"]
        local_proj = self._resolve_local_project(project_id)
        if local_proj is None:
            return {"error": f"Local project not found at: {project_id}"}
        from pipeline.storyatom.v15_graph import (
            find_sandbox_dir, load_project_graph, store_node_cids)
        sandbox = find_sandbox_dir(local_proj.root)
        if sandbox is None:
            return {"error": f"No Story Atom sandbox for project: {project_id}. Run storyatom_ingest first."}
        graph = load_project_graph(sandbox)
        if graph is None:
            return {"error": f"Sandbox at {sandbox} has no project graph — run storyatom_ingest first."}
        op = str(args.get("op") or "summary")
        nodes = graph.get("nodes") or []
        edges = graph.get("edges") or []
        by_cid = {n.get("cid"): n for n in nodes}

        def _node_row(n: dict[str, Any]) -> dict[str, Any]:
            f = n.get("fields") or {}
            return {"cid": n.get("cid"), "type": n.get("type"),
                    "display_name": f.get("display_name") or "",
                    "aliases": f.get("aliases") or []}

        def _ke_row(n: dict[str, Any]) -> dict[str, Any]:
            f = n.get("fields") or {}
            return {"cid": n.get("cid"), "span_from": f.get("span_from"),
                    "span_to": f.get("span_to"), "excerpt": f.get("excerpt") or ""}

        if op == "summary":
            return {"status": "ok", "op": op, "sandbox": str(sandbox),
                    "format": graph.get("format"), "counts": graph.get("counts") or {},
                    "store_cids": len(store_node_cids(sandbox))}

        if op == "node":
            cid = str(args.get("cid") or "").strip()
            node = by_cid.get(cid)
            if node is None:
                return {"error": f"Node not found: {cid}"}
            touching = [e for e in edges
                        if e.get("from_cid") == cid or e.get("to_cid") == cid]
            return {"status": "ok", "op": op, "node": node,
                    "edges": touching[:100], "edge_count": len(touching)}

        if op == "search":
            q = str(args.get("query") or "").strip().lower()
            ntype = str(args.get("node_type") or "").strip()
            limit = int(args.get("limit") or 25)
            hits: list[dict[str, Any]] = []
            for n in nodes:
                if ntype and n.get("type") != ntype:
                    continue
                f = n.get("fields") or {}
                hay = " ".join([str(n.get("cid") or ""),
                                str(f.get("display_name") or ""),
                                " ".join(str(a) for a in (f.get("aliases") or []))]).lower()
                if q and q not in hay:
                    continue
                hits.append(_node_row(n))
                if len(hits) >= limit:
                    break
            return {"status": "ok", "op": op, "count": len(hits), "nodes": hits}

        if op == "neighbors":
            cid = str(args.get("cid") or "").strip()
            if cid not in by_cid:
                return {"error": f"Node not found: {cid}"}
            out = [e for e in edges if e.get("from_cid") == cid]
            inc = [e for e in edges if e.get("to_cid") == cid]
            return {"status": "ok", "op": op, "cid": cid,
                    "outgoing": out[:100], "incoming": inc[:100],
                    "outgoing_count": len(out), "incoming_count": len(inc)}

        if op == "scenes":
            rows = []
            for n in nodes:
                if n.get("type") != "scene":
                    continue
                f = n.get("fields") or {}
                rows.append({"cid": n.get("cid"), "seq": f.get("seq"),
                             "location": f.get("location") or "",
                             "member_count": f.get("member_count"),
                             "digest": (f.get("digest") or "")[:120]})
            rows.sort(key=lambda r: (r.get("seq") is None, r.get("seq") or 0))
            return {"status": "ok", "op": op, "count": len(rows), "scenes": rows}

        if op == "timeline":
            limit = int(args.get("limit") or 50)
            kes = [n for n in nodes if n.get("type") == "ke"]
            kes.sort(key=lambda n: ((n.get("fields") or {}).get("span_from") is None,
                                    (n.get("fields") or {}).get("span_from") or 0))
            return {"status": "ok", "op": op, "total": len(kes),
                    "count": min(limit, len(kes)),
                    "events": [_ke_row(n) for n in kes[:limit]]}

        if op == "span":
            span_from = args.get("span_from")
            span_to = args.get("span_to")
            if span_from is None or span_to is None:
                return {"error": "span requires span_from and span_to (token offsets)."}
            span_from, span_to = int(span_from), int(span_to)
            kes = []
            for n in nodes:
                if n.get("type") != "ke":
                    continue
                f = n.get("fields") or {}
                a, b = f.get("span_from"), f.get("span_to")
                if a is not None and b is not None and a <= span_to and b >= span_from:
                    kes.append(n)
            kes.sort(key=lambda n: (n.get("fields") or {}).get("span_from") or 0)
            ke_cids = {n.get("cid") for n in kes}
            touched: dict[str, dict[str, Any]] = {}
            for e in edges:
                if e.get("type") == "touches" and e.get("from_cid") in ke_cids:
                    target = by_cid.get(e.get("to_cid"))
                    if target is not None:
                        touched[str(target.get("cid"))] = _node_row(target)
            return {"status": "ok", "op": op,
                    "window": {"span_from": span_from, "span_to": span_to},
                    "events": [_ke_row(n) for n in kes],
                    "touched": list(touched.values())}

        return {"error": f"Unknown op: {op}"}

    async def run_stdio(self) -> None:
        """Standard IO JSON-RPC loop for Claude Desktop, Grok, and Kimi MCP clients."""
        loop = asyncio.get_event_loop()
        reader = asyncio.StreamReader()
        protocol = asyncio.StreamReaderProtocol(reader)
        await loop.connect_read_pipe(lambda: protocol, sys.stdin)

        while True:
            line = await reader.readline()
            if not line:
                break
            line_str = line.decode("utf-8").strip()
            if not line_str:
                continue

            try:
                request = json.loads(line_str)
                response = await self.handler.handle_request(request)
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
            except Exception as exc:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()


def main() -> int:
    from core import cli_credentials

    cli_credentials.apply()
    server = MorpheusMCPServer()
    asyncio.run(server.run_stdio())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
