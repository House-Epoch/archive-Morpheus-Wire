"""
Storyboard v2 Models for Project Greenlight.

Comprehensive models for:
- Hierarchical scene-frame layout
- Composition control
- Prompt versioning
- Timeline management
- Undo/redo tracking
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


# =============================================================================
# ENUMS
# =============================================================================

class ShotType(str, Enum):
    """Camera shot types."""
    ECU = "ECU"           # Extreme Close Up
    CU = "CU"             # Close Up
    MCU = "MCU"           # Medium Close Up
    MS = "MS"             # Medium Shot
    MWS = "MWS"           # Medium Wide Shot
    WS = "WS"             # Wide Shot
    EWS = "EWS"           # Extreme Wide Shot
    OTS = "OTS"           # Over The Shoulder
    INS = "INS"           # Insert Shot
    POV = "POV"           # Point of View
    TWO_SHOT = "TWO-SHOT"
    THREE_SHOT = "THREE-SHOT"
    GROUP_SHOT = "GROUP-SHOT"


class CameraAngle(str, Enum):
    """Camera angles."""
    EL = "EL"             # Eye Level
    LA = "LA"             # Low Angle
    HA = "HA"             # High Angle
    DA = "DA"             # Dutch Angle
    BEL = "BEL"           # Bird's Eye Level
    WORM = "WORM"         # Worm's Eye
    PROFILE = "PROFILE"   # Side view
    THREE_QUARTER = "3/4" # Three-quarter view


class CameraMovement(str, Enum):
    """Camera movement types."""
    STATIC = "static"
    HANDHELD = "handheld"
    TRACKING = "tracking"
    DOLLY = "dolly"
    CRANE = "crane"
    STEADICAM = "steadicam"
    DRONE = "drone"
    GIMBAL = "gimbal"
    PAN = "pan"
    TILT = "tilt"
    ZOOM = "zoom"


class SubjectPosition(str, Enum):
    """Subject positioning in frame."""
    LEFT_THIRD = "left-third"
    CENTER = "center"
    RIGHT_THIRD = "right-third"
    RULE_OF_THIRDS = "rule-of-thirds"
    GOLDEN_RATIO = "golden-ratio"
    CENTERED_WITH_HEADROOM = "centered-headroom"


class DepthOfField(str, Enum):
    """Depth of field settings."""
    SHALLOW = "shallow"    # f/1.4 - f/2.8
    MEDIUM = "medium"      # f/4 - f/5.6
    DEEP = "deep"          # f/8 - f/16


class TimeOfDay(str, Enum):
    """Time of day for lighting."""
    DAWN = "dawn"
    MORNING = "morning"
    DAY = "day"
    AFTERNOON = "afternoon"
    GOLDEN_HOUR = "golden-hour"
    DUSK = "dusk"
    BLUE_HOUR = "blue-hour"
    NIGHT = "night"


class ColorGrade(str, Enum):
    """Color grading styles."""
    WARM = "warm"
    COOL = "cool"
    DESATURATED = "desaturated"
    HIGH_CONTRAST = "high-contrast"
    LOW_CONTRAST = "low-contrast"
    MONOCHROME = "monochrome"
    SEPIA = "sepia"
    TEAL_ORANGE = "teal-orange"
    VINTAGE = "vintage"
    CYBERPUNK = "cyberpunk"


class TransitionType(str, Enum):
    """Transition types between frames."""
    CUT = "cut"
    FADE = "fade"
    DISSOLVE = "dissolve"
    WIPE = "wipe"
    MATCH_CUT = "match-cut"
    JUMP_CUT = "jump-cut"
    CROSSFADE = "crossfade"


class FrameStatus(str, Enum):
    """Frame generation status."""
    PENDING = "pending"
    PREVIEW_GENERATING = "preview-generating"
    PREVIEW_READY = "preview-ready"
    GENERATING = "generating"
    COMPLETE = "complete"
    ERROR = "error"
    OUTDATED = "outdated"  # References changed since generation


# =============================================================================
# COMPOSITION SETTINGS
# =============================================================================

class DepthLayers(BaseModel):
    """Depth layer descriptions for composition."""
    foreground: str = ""   # e.g., "out-of-focus window frame"
    midground: str = ""    # e.g., "primary subject"
    background: str = ""   # e.g., "distant city skyline"


class LightingSetup(BaseModel):
    """Lighting configuration."""
    time_of_day: TimeOfDay = TimeOfDay.DAY
    key_light_direction: str = ""   # e.g., "45° left, top"
    key_light_quality: str = ""     # e.g., "soft diffused"
    fill_light: str = ""            # e.g., "bounce from right"
    practical_lights: list[str] = Field(default_factory=list)  # e.g., ["lamp", "window"]
    shadows: str = ""               # e.g., "soft, directional"


class LensSettings(BaseModel):
    """Lens and optical settings."""
    focal_length_mm: int = 35       # 24, 35, 50, 85, 135, etc.
    aperture: str = "f/2.8"         # f/1.4, f/2.8, f/5.6, etc.
    depth_of_field: DepthOfField = DepthOfField.MEDIUM
    lens_type: str = ""             # e.g., "anamorphic", "vintage", "modern"
    filters: list[str] = Field(default_factory=list)  # e.g., ["ND", "polarizer"]


class CompositionSettings(BaseModel):
    """
    Comprehensive composition settings for a frame.
    
    Provides structured camera metadata beyond just text prompts.
    """
    # Camera positioning
    shot_type: ShotType = ShotType.MS
    angle: CameraAngle = CameraAngle.EL
    movement: CameraMovement = CameraMovement.STATIC
    
    # Framing
    subject_position: SubjectPosition = SubjectPosition.CENTER
    depth_layers: DepthLayers = Field(default_factory=DepthLayers)
    
    # Lens/optical
    lens: LensSettings = Field(default_factory=LensSettings)
    
    # Lighting
    lighting: LightingSetup = Field(default_factory=LightingSetup)
    
    # Style
    color_grade: ColorGrade = ColorGrade.WARM
    film_stock: str = ""            # e.g., "Kodak 5219", "ARRI LogC3"
    aspect_ratio: str = "16:9"      # 16:9, 2.39:1, 4:3, 9:16, 1:1
    
    # Additional notes
    composition_notes: str = ""     # Freeform notes
    
    def to_prompt_fragment(self) -> str:
        """Convert composition settings to prompt text fragment."""
        parts = []
        
        # Shot description
        parts.append(f"{self.shot_type.value} shot")
        
        # Angle
        angle_desc = {
            CameraAngle.EL: "at eye level",
            CameraAngle.LA: "from low angle",
            CameraAngle.HA: "from high angle",
            CameraAngle.DA: "with dutch angle",
            CameraAngle.BEL: "bird's eye view",
            CameraAngle.WORM: "worm's eye view",
        }.get(self.angle, "")
        if angle_desc:
            parts.append(angle_desc)
        
        # Movement
        if self.movement != CameraMovement.STATIC:
            parts.append(f"{self.movement.value} camera")
        
        # Lens
        parts.append(f"{self.lens.focal_length_mm}mm lens")
        
        # Depth layers
        if self.depth_layers.foreground:
            parts.append(f"foreground: {self.depth_layers.foreground}")
        if self.depth_layers.background:
            parts.append(f"background: {self.depth_layers.background}")
        
        # Lighting
        parts.append(f"{self.lighting.time_of_day.value} lighting")
        
        return ", ".join(parts)


# =============================================================================
# PROMPT VERSIONING
# =============================================================================

class PromptVersion(BaseModel):
    """
    A single version of a frame's prompt.
    
    Tracks changes over time for undo/redo and comparison.
    """
    version_id: str
    version_number: int              # Sequential: 1, 2, 3...
    frame_id: str
    
    # Content at this version
    image_prompt: str
    caption: str = ""
    dialogue: str = ""
    composition: CompositionSettings = Field(default_factory=CompositionSettings)
    characters: list[str] = Field(default_factory=list)
    location: str = ""
    props: list[str] = Field(default_factory=list)
    
    # Generation settings
    model: str = "flux_2_pro"
    visual_style: str = "live_action"
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.now)
    created_by: str = ""             # User ID or "system"
    change_summary: str = ""         # Brief description of what changed
    
    # Parent for branching (optional)
    parent_version_id: Optional[str] = None
    is_branch: bool = False
    branch_name: Optional[str] = None


class VersionComparison(BaseModel):
    """Comparison between two prompt versions."""
    version_a: PromptVersion
    version_b: PromptVersion
    
    # Diff fields
    prompt_changed: bool
    prompt_diff: str                 # Unified diff or description
    composition_changed: bool
    composition_diffs: list[str]     # e.g., ["shot_type: MS → CU", "angle: EL → LA"]
    
    # Visual comparison (if both have images)
    image_a_url: Optional[str]
    image_b_url: Optional[str]


# =============================================================================
# FRAME MODEL (v2)
# =============================================================================

class FrameRelationship(BaseModel):
    """Relationships to other frames for continuity."""
    # Temporal
    previous_frame_id: Optional[str] = None
    next_frame_id: Optional[str] = None
    
    # Continuity
    eyeline_match_frame_id: Optional[str] = None
    eyeline_direction: str = ""      # "left", "right", "up", "down"
    match_cut_frame_id: Optional[str] = None
    reaction_to_frame_id: Optional[str] = None
    
    # Narrative
    parallel_action_frame_id: Optional[str] = None  # Cross-cutting
    callback_frame_id: Optional[str] = None         # Visual callback


class FrameContinuityNotes(BaseModel):
    """Continuity tracking for props, wardrobe, etc."""
    prop_continuity: dict[str, str] = Field(default_factory=dict)
    # e.g., {"PROP_CUP": "in left hand, half full"}
    
    costume_continuity: str = ""     # Notes on wardrobe state
    hair_makeup_continuity: str = "" # Hair/makeup state
    lighting_continuity: str = ""    # Time-of-day consistency notes
    
    # Warnings generated by system
    warnings: list[str] = Field(default_factory=list)


class FrameV2(BaseModel):
    """
    Enhanced Frame model with composition control and versioning.
    
    Maintains backward compatibility with existing Frame model
    while adding rich metadata.
    """
    # Identifiers
    frame_id: str
    frame_number: int                # Global sequence number (1, 2, 3...)
    scene_frame_number: int          # Within scene (F01, F02...)
    
    # Hierarchy
    scene_id: str
    project_id: str
    run_id: str
    
    # Content
    caption: str = ""
    action: str = ""                 # What happens in this frame
    dialogue: str = ""
    notes: str = ""
    emotional_beat: str = ""         # e.g., "tension", "relief", "revelation"
    
    # Entities
    characters: list[str] = Field(default_factory=list)
    location: str = ""
    props: list[str] = Field(default_factory=list)
    
    # Composition (NEW)
    composition: CompositionSettings = Field(default_factory=CompositionSettings)
    
    # Prompt
    image_prompt: str = ""
    style_suffix: str = ""           # Additional style instructions
    negative_prompt: str = ""        # What to avoid
    
    # Generation status
    status: FrameStatus = FrameStatus.PENDING
    
    # Images
    preview_image_url: Optional[str] = None      # Low-res quick preview
    preview_generated_at: Optional[datetime] = None
    
    final_image_url: Optional[str] = None        # Full-res final image
    final_image_storage_path: Optional[str] = None  # Path in storage
    generated_at: Optional[datetime] = None
    
    # Generation metadata
    model_used: str = ""
    generation_time_ms: int = 0
    seed: Optional[int] = None
    
    # Video-specific (for video format)
    duration_seconds: float = 4.0
    transition_in: TransitionType = TransitionType.CUT
    transition_out: TransitionType = TransitionType.CUT
    video_url: Optional[str] = None
    
    # Versioning
    current_version: int = 1
    versions: list[PromptVersion] = Field(default_factory=list)
    
    # Relationships & Continuity
    relationships: FrameRelationship = Field(default_factory=FrameRelationship)
    continuity: FrameContinuityNotes = Field(default_factory=FrameContinuityNotes)
    
    # References used (for smart cache)
    resolved_refs: dict[str, str] = Field(default_factory=dict)
    ref_checksum: str = ""           # Hash to detect stale references
    
    # Timeline position (for visual timeline)
    timeline_start: float = 0.0      # Seconds from start
    timeline_end: float = 4.0        # Seconds from start
    
    # UI state (not persisted)
    selected: bool = False
    collapsed: bool = False
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    def get_full_prompt(self) -> str:
        """Build complete prompt with composition settings."""
        parts = []
        
        # Main prompt
        if self.image_prompt:
            parts.append(self.image_prompt)
        
        # Composition fragment
        comp_fragment = self.composition.to_prompt_fragment()
        if comp_fragment:
            parts.append(comp_fragment)
        
        # Style suffix
        if self.style_suffix:
            parts.append(self.style_suffix)
        
        return ", ".join(parts)
    
    def is_stale(self, current_refs: dict[str, str]) -> bool:
        """Check if frame needs regeneration due to reference changes."""
        import hashlib
        current_hash = hashlib.md5(
            str(sorted(current_refs.items())).encode()
        ).hexdigest()
        return self.ref_checksum != current_hash


# =============================================================================
# SCENE MODEL
# =============================================================================

class Scene(BaseModel):
    """
    Scene container for hierarchical organization.
    
    A scene groups related frames with shared context.
    """
    # Identifiers
    scene_id: str
    scene_number: int                # S01, S02, etc.
    project_id: str
    run_id: str
    
    # Content
    title: str = ""
    summary: str = ""
    location: str = ""               # Primary location tag
    time_of_day: TimeOfDay = TimeOfDay.DAY
    
    # Cast
    characters_present: list[str] = Field(default_factory=list)
    
    # Structure
    frames: list[FrameV2] = Field(default_factory=list)
    
    # Narrative
    narrative_beat: str = ""         # e.g., "inciting incident", "rising action"
    emotional_arc: str = ""          # e.g., "tension → release"
    
    # Timing (for video)
    target_duration: float = 0.0     # Target duration in seconds
    actual_duration: float = 0.0     # Sum of frame durations
    
    # UI state
    collapsed: bool = False
    selected: bool = False
    color_code: Optional[str] = None  # For visual grouping
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    def recalculate_frame_numbers(self) -> None:
        """Renumber frames within scene sequentially."""
        for i, frame in enumerate(self.frames, 1):
            frame.scene_frame_number = i
    
    def recalculate_duration(self) -> None:
        """Recalculate total scene duration from frames."""
        self.actual_duration = sum(f.duration_seconds for f in self.frames)


# =============================================================================
# TIMELINE MODELS
# =============================================================================

class TimelineMarker(BaseModel):
    """Marker on the timeline (beat, note, etc.)."""
    marker_id: str
    time_seconds: float
    label: str
    color: str = "#FFD700"           # Default gold
    type: str = "beat"               # beat, note, cue


class TimelineTrack(BaseModel):
    """A track in the timeline (video, audio, dialogue, etc.)."""
    track_id: str
    track_type: str                  # video, audio, dialogue, sfx, music
    label: str
    color: str = "#4A90E2"
    clips: list[dict] = Field(default_factory=list)
    muted: bool = False


class Timeline(BaseModel):
    """
    Visual timeline representation for storyboard/video.
    
    Enables drag-and-drop editing of timing and sequencing.
    """
    project_id: str
    run_id: str
    
    # Time settings
    total_duration: float = 0.0      # Total duration in seconds
    time_scale: float = 1.0          # Pixels per second
    
    # Tracks
    tracks: list[TimelineTrack] = Field(default_factory=list)
    
    # Scene boundaries on timeline
    scene_boundaries: list[tuple[float, str]] = Field(default_factory=list)
    # [(0.0, "S01"), (12.5, "S02"), (28.0, "S03")]
    
    # Markers
    markers: list[TimelineMarker] = Field(default_factory=list)
    
    # Playhead position
    playhead_position: float = 0.0
    
    # Zoom level
    zoom_level: float = 1.0          # 1.0 = default, 2.0 = zoomed in
    
    # Selection
    selected_clip_ids: list[str] = Field(default_factory=list)
    
    def update_from_scenes(self, scenes: list[Scene]) -> None:
        """Rebuild timeline from scene/frame data."""
        current_time = 0.0
        self.scene_boundaries = []
        
        for scene in scenes:
            self.scene_boundaries.append((current_time, scene.scene_id))
            
            for frame in scene.frames:
                frame.timeline_start = current_time
                frame.timeline_end = current_time + frame.duration_seconds
                current_time += frame.duration_seconds
        
        self.total_duration = current_time


# =============================================================================
# UNDO/REDO
# =============================================================================

class EditActionType(str, Enum):
    """Types of edit actions."""
    CREATE_FRAME = "create_frame"
    UPDATE_FRAME = "update_frame"
    DELETE_FRAME = "delete_frame"
    MOVE_FRAME = "move_frame"
    
    CREATE_SCENE = "create_scene"
    UPDATE_SCENE = "update_scene"
    DELETE_SCENE = "delete_scene"
    REORDER_SCENES = "reorder_scenes"
    
    BATCH_UPDATE = "batch_update"
    REGENERATE = "regenerate"
    
    UPDATE_COMPOSITION = "update_composition"
    UPDATE_PROMPT = "update_prompt"
    UPDATE_TIMING = "update_timing"


class EditAction(BaseModel):
    """
    A single edit action for undo/redo.
    
    Stores before/after state for reverting.
    """
    action_id: str
    action_type: EditActionType
    timestamp: datetime = Field(default_factory=datetime.now)
    user_id: Optional[str] = None
    
    # Target
    project_id: str
    run_id: str
    scene_id: Optional[str] = None
    frame_id: Optional[str] = None
    
    # State
    before_state: dict[str, Any] = Field(default_factory=dict)
    after_state: dict[str, Any] = Field(default_factory=dict)
    
    # Description
    description: str = ""            # Human-readable description
    
    # Batch actions
    affected_item_ids: list[str] = Field(default_factory=list)


class UndoStack(BaseModel):
    """
    Undo/redo stack for a storyboard session.
    
    Persisted per user per project.
    """
    stack_id: str
    project_id: str
    run_id: str
    user_id: str
    
    # Stack
    actions: list[EditAction] = Field(default_factory=list)
    current_position: int = -1       # -1 = nothing to undo
    
    # Limits
    max_stack_size: int = 50         # Keep last 50 actions
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.now)
    last_action_at: Optional[datetime] = None
    
    def can_undo(self) -> bool:
        """Check if undo is available."""
        return self.current_position >= 0
    
    def can_redo(self) -> bool:
        """Check if redo is available."""
        return self.current_position < len(self.actions) - 1
    
    def push(self, action: EditAction) -> None:
        """Add new action to stack."""
        # Remove any actions after current position (we're branching)
        if self.current_position < len(self.actions) - 1:
            self.actions = self.actions[:self.current_position + 1]
        
        # Add new action
        self.actions.append(action)
        self.current_position += 1
        self.last_action_at = datetime.now()
        
        # Trim if exceeds max size
        if len(self.actions) > self.max_stack_size:
            self.actions = self.actions[-self.max_stack_size:]
            self.current_position = len(self.actions) - 1
    
    def undo(self) -> Optional[EditAction]:
        """Get action to undo."""
        if not self.can_undo():
            return None
        
        action = self.actions[self.current_position]
        self.current_position -= 1
        return action
    
    def redo(self) -> Optional[EditAction]:
        """Get action to redo."""
        if not self.can_redo():
            return None
        
        self.current_position += 1
        return self.actions[self.current_position]


# =============================================================================
# REFERENCE CACHE
# =============================================================================

class ReferenceUsage(BaseModel):
    """Tracks which references are used by which frames."""
    project_id: str
    run_id: str
    
    # Map: frame_id -> {entity_tag -> reference_filename}
    frame_refs: dict[str, dict[str, str]] = Field(default_factory=dict)
    
    # Map: entity_tag -> [frame_ids that use it]
    ref_usage_map: dict[str, list[str]] = Field(default_factory=dict)
    
    # Checksums for stale detection
    ref_checksums: dict[str, str] = Field(default_factory=dict)
    
    def register_frame_refs(self, frame_id: str, refs: dict[str, str]) -> None:
        """Register reference usage for a frame."""
        import hashlib
        
        # Update frame -> refs mapping
        self.frame_refs[frame_id] = refs
        
        # Update checksum
        self.ref_checksums[frame_id] = hashlib.md5(
            str(sorted(refs.items())).encode()
        ).hexdigest()
        
        # Update reverse mapping
        for tag in refs.keys():
            if tag not in self.ref_usage_map:
                self.ref_usage_map[tag] = []
            if frame_id not in self.ref_usage_map[tag]:
                self.ref_usage_map[tag].append(frame_id)
    
    def get_stale_frames(self, updated_tag: str) -> list[str]:
        """Get frames that need regeneration when a reference is updated."""
        return self.ref_usage_map.get(updated_tag, [])
    
    def get_affected_frames_count(self, updated_tags: list[str]) -> int:
        """Count frames affected by reference updates."""
        affected = set()
        for tag in updated_tags:
            affected.update(self.ref_usage_map.get(tag, []))
        return len(affected)


# =============================================================================
# API REQUEST/RESPONSE MODELS
# =============================================================================

class BatchOperationRequest(BaseModel):
    """Request for batch operations."""
    operation: str                   # regenerate, update_field, duplicate, delete
    target: str                      # selected, scene, all, filter
    
    # Filter criteria (for target=filter)
    filter_criteria: Optional[dict] = None
    
    # For update_field
    field_updates: dict[str, Any] = Field(default_factory=dict)
    
    # For regenerate
    model: str = "flux_2_pro"
    generate_preview: bool = False   # Generate quick preview first
    preserve_existing: bool = False  # Skip frames that already have images
    
    # Scope
    scene_ids: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)


class PreviewGenerationRequest(BaseModel):
    """Request for quick preview generation."""
    frame_id: str
    resolution: str = "256x144"      # Low-res for speed
    model: str = "flux_schnell"      # Fast model


class CompositionTemplate(BaseModel):
    """Reusable composition template."""
    template_id: str
    name: str
    description: str = ""
    composition: CompositionSettings
    tags: list[str] = Field(default_factory=list)


class UpdateCompositionRequest(BaseModel):
    """Request to update frame composition."""
    frame_id: str
    composition: CompositionSettings
    regenerate: bool = False         # Regenerate image after update


class ReorderScenesRequest(BaseModel):
    """Request to reorder scenes."""
    scene_order: list[str]           # Ordered list of scene_ids


class TimelineUpdateRequest(BaseModel):
    """Request to update timeline (durations, positions)."""
    frame_timings: dict[str, tuple[float, float]]  # frame_id -> (start, end)
    transitions: Optional[dict[str, TransitionType]] = None  # frame_id -> transition


class CompareVersionsRequest(BaseModel):
    """Request to compare two prompt versions."""
    frame_id: str
    version_a: int
    version_b: int


class StoryboardPackageV2(BaseModel):
    """
    Complete storyboard package with all v2 features.
    
    This is the root container for hierarchical storyboard data.
    """
    project_id: str
    run_id: str
    format: str                      # storyboard, comic, video
    
    # Hierarchical structure
    scenes: list[Scene] = Field(default_factory=list)
    
    # Flat access (derived from scenes)
    @property
    def all_frames(self) -> list[FrameV2]:
        """Get all frames in sequence order."""
        frames = []
        for scene in sorted(self.scenes, key=lambda s: s.scene_number):
            frames.extend(sorted(scene.frames, key=lambda f: f.frame_number))
        return frames
    
    # Timeline
    timeline: Optional[Timeline] = None
    
    # Versioning
    version_history: list[PromptVersion] = Field(default_factory=list)
    
    # Undo/Redo
    undo_stack: Optional[UndoStack] = None
    
    # Reference tracking
    reference_usage: Optional[ReferenceUsage] = None
    
    # Metadata
    total_frames: int = 0
    total_duration: float = 0.0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    def recalculate_numbers(self) -> None:
        """Recalculate all sequential numbers."""
        global_frame_num = 1
        
        for scene in sorted(self.scenes, key=lambda s: s.scene_number):
            scene.recalculate_frame_numbers()
            
            for frame in sorted(scene.frames, key=lambda f: f.scene_frame_number):
                frame.frame_number = global_frame_num
                global_frame_num += 1
            
            scene.recalculate_duration()
        
        self.total_frames = global_frame_num - 1
        self.total_duration = sum(s.actual_duration for s in self.scenes)
    
    def build_timeline(self) -> Timeline:
        """Build timeline from current scene structure."""
        timeline = Timeline(
            project_id=self.project_id,
            run_id=self.run_id,
        )
        timeline.update_from_scenes(self.scenes)
        self.timeline = timeline
        return timeline
