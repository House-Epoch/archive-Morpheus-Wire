"""
I/O contracts for all media generation handlers.

Defines typed input/output Pydantic models, model routing table,
resolution specs, and live-action detection for the handler layer.

@AI_STATUS:COMPLETE
@AI_REASONING: Pydantic models for type-safe handler interfaces consistent
    with the rest of the codebase (graph/schema.py). Each handler pair
    (Input/Output) defines the exact contract. Common bases reduce
    duplication and enforce consistency across all 5 handlers.
    BatchResult added for generate_batch() return type — aggregates
    per-item results with total/succeeded/failed counters.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Awaitable, Callable, Literal, Optional

from pydantic import BaseModel, Field


# ── Model Routing ──────────────────────────────────────────────────


class ModelRoute(BaseModel):
    """Defines which Replicate models a handler uses and its fallback chain."""

    primary: str
    fallback: list[str] = Field(default_factory=list)
    upscale: Optional[str] = None


MODEL_ROUTES: dict[str, ModelRoute] = {
    # Northstar image-generation override: all image lanes use Nano Banana 2
    # Lite, with Pro retained as the explicit fallback.
    #
    # The prunaai/p-image-upscale post-process is OFF. Leaving `upscale`
    # unset is the whole switch: CastImageHandler gates the step on
    # `is_live_action(media_style) and route.upscale`, so a null route skips
    # the second Replicate call, the upload_to_replicate round trip, and the
    # extra billed generation. Every other piece of the lane is intact --
    # the handler branch, the p-image-upscale input adapter in
    # handlers/base.py, and its rate-card rows -- so re-enabling is a matter
    # of restoring this one field.
    "cast_image": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-pro"],
    ),
    # img2img lane for cast/prop STATE variants conditioned on the approved
    # base composite (northstar Stage 2: states generate from the base image
    # on nano banana). p-image is deliberately absent: its input schema is
    # text-only (adapt_input_for_model drops image_input), which would
    # silently regress states to unconditioned re-prompts.
    "cast_state_img2img": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-2", "google/nano-banana-pro"],
    ),
    # Northstar Stage 2: the location grid generates on nano banana; pro
    # fallback keeps the chain consistent with the frame route below.
    "location_grid": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-pro"],
    ),
    "frame": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-pro"],
    ),
    # A comic page is the deliverable, not a conditioning image. The frame lane
    # runs on the lite tier because a frame exists to be fed to r2v; a page is
    # the only output a reader looks at directly, so it takes the full model.
    # FrameHandler renders both (a page is `reference_mode="page_panels"`) and
    # picks the route by the same name it picks RESOLUTION_SPECS by -- the two
    # used to disagree, so a page was drawn at page proportions and 4K on the
    # economy model.
    # GPT Image 2 draws the page, and nothing else does. No fallback, by
    # product direction: pages are the one lane where the model choice IS the
    # product — a reader looks at this image directly and at nothing else the
    # pipeline makes. The nano-banana tiers used to sit behind it "so an outage
    # still produces an issue rather than none", but `_run_model_chain` walks
    # the whole chain on ANY terminal failure, not just transient ones, so a
    # single content or capacity rejection silently shipped a nano page under
    # a GPT-Image-2-only lock — and nothing recorded that it had.
    #
    # An empty chain is the enforcement: with no fallback there is no other
    # model to walk to, and a rejected page is a failed page. The two rescue
    # paths that reach outside the chain (`_try_capacity_rescue` ->
    # nano-banana-pro, `_try_xai_image_rescue` -> grok) are refused for this
    # lane in FrameHandler.generate, and the page call sites assert
    # `model_used` against COMIC_PAGE_MODEL before stamping an artifact.
    "comic_page": ModelRoute(
        primary="openai/gpt-image-2",
        fallback=[],
    ),
    # Reference-to-video on xAI's own API rather than through Replicate's
    # proxy of it. The lane was always r2v; this is the same capability from
    # the vendor that owns it, and the native contract is a direct fit for the
    # pack we already build: `reference_images` takes up to 7 (exactly
    # R2V_REFERENCE_IMAGE_LIMIT) and caps at 720p (exactly what we request).
    #
    # A bare model id (no "provider/" prefix) is how the rest of the pipeline
    # tells native xAI from Replicate — see `video_model_provider`. It decides
    # which API the handler calls, which rate-card row prices the clip, and
    # that the Replicate rows' 1.4x 720p scaling must NOT apply, because xAI
    # publishes one flat per-second price across 480p/720p/1080p.
    #
    # No fallback, by direction: all video goes through xAI's own API. The
    # Replicate proxy is deliberately NOT listed here — a second path would
    # mean clips silently rendering on a different SKU at a different price,
    # which is the drift this route exists to prevent. A native outage fails
    # the clip and surfaces, rather than quietly billing elsewhere.
    "video_clip": ModelRoute(
        primary="grok-imagine-video-1.5",
    ),
    "xai_image": ModelRoute(
        primary="grok-imagine-image-pro",
    ),
    # A crowd is a canonical cast-like base plate too. Keep it on the same
    # Nano Banana 2 Lite route as principal cast, extras, props, and location
    # bases so reference quality and provider prompt behavior do not diverge
    # merely because the authored entity represents a group.
    "cast_crowd": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-pro"],
    ),
    # Style conversion of an image that already exists. Deliberately no
    # fallback: the nano-banana family would re-interpret the picture rather
    # than restyle it, and a restyle that quietly redraws the content is worse
    # than one that fails and refunds.
    "restyle_image": ModelRoute(
        primary="prunaai/p-image-edit",
    ),
    # Swapping one character out of a picture that is already right.
    #
    # When a user renames a cast member into someone else -- "make the crow a
    # cat" -- every shot they appear in is wrong, but only in one respect: the
    # staging, the light, the location and everyone else in the frame are still
    # exactly what was asked for. Re-rendering the shot from its prompt throws
    # all of that away and draws a new picture that merely satisfies the same
    # description. This lane edits the picture instead, so the frame that comes
    # back is the frame that was there with one entity replaced.
    #
    # Same tier as the frame lane it edits: a swapped frame is still a
    # conditioning image for r2v, so paying the Pro premium buys nothing.
    "image_edit": ModelRoute(
        primary="google/nano-banana-2-lite",
        fallback=["google/nano-banana-pro"],
    ),
}

# The style picker is the only creative input to provider routing.  Keep this
# as slugs, not prefix prose: custom prefix wording must not accidentally
# change a project's provider or spend plan.
SEEDANCE_ANIMATION_MEDIA_STYLES = frozenset({
    "new_digital_anime",
    "chiaroscuro_anime",
    "black_ink_anime",
    "2d_animation",
    "claymation",
    "chiaroscuro_3d",
    "seedance",
    "seedance-2.5",
    "seedance_2.5",
})
SEEDANCE_VIDEO_MODEL = "bytedance/seedance-2.5"


# ── Comic page provider lock ──────────────────────────────────────

# The comic page route name, used for BOTH the model chain and the resolution
# spec (they used to disagree; see FrameHandler.generate).
COMIC_PAGE_ROUTE = "comic_page"
COMIC_PAGE_MODEL = MODEL_ROUTES[COMIC_PAGE_ROUTE].primary
# `reference_mode` on FrameInput that selects the page lane.
COMIC_PAGE_REFERENCE_MODE = "page_panels"


class ComicPageProviderLockError(RuntimeError):
    """A comic page was drawn by something other than the locked model.

    Product lock: comic pages render on GPT Image 2 and nothing else. A page is
    the deliverable a reader looks at; a page quietly drawn by a fallback is a
    different product shipped under the same name. The route carries no
    fallback, so this only fires if a rescue path or a future edit reaches
    around the chain — in which case failing is the correct outcome, because the
    alternative is an unmarked off-model page in the finished issue.
    """


def assert_comic_page_model(model_used: str, *, page_id: str = "") -> str:
    """Fail closed unless ``model_used`` is the locked page model."""
    actual = str(model_used or "").strip()
    if actual != COMIC_PAGE_MODEL:
        raise ComicPageProviderLockError(
            f"comic page{' ' + page_id if page_id else ''} was drawn by "
            f"{actual or '<no model recorded>'}, not {COMIC_PAGE_MODEL}"
        )
    return actual


def video_model_for_media_style(media_style: str) -> str:
    """Choose the clip SKU without changing the authored video intent.

    Seedance is reserved for the animation selections and explicit seedance requests.
    Every other style, including illustration-only Western Comic, stays on Grok Imagine.
    """
    ms = str(media_style or "").strip().lower()
    if ms in SEEDANCE_ANIMATION_MEDIA_STYLES or "seedance" in ms:
        return SEEDANCE_VIDEO_MODEL
    return MODEL_ROUTES["video_clip"].primary


# ── Resolution & Aspect Enforcement ───────────────────────────────


class ResolutionSpec(BaseModel):
    """Resolution and aspect constraints enforced per handler."""

    aspect_ratio: Optional[str] = None
    resolution: Optional[str] = None  # "1K", "2K", "4K", "720p"
    target_megapixels: Optional[float] = None
    quality: Optional[str] = None  # gpt-image-2 tier: "low"/"medium"/"high"/"auto"


# All nano-banana-pro and nano-banana-2-lite generations now run at 1K
# resolution. The previous 2K/4K outputs (e.g. frame at 4K =
# ~5504×3072) blew the Replicate gRPC payload limit when sent to
# downstream r2v as conditioning images and contributed to E9243
# "Director: unexpected error handling prediction" failures. 1K is
# more than enough for r2v conditioning and location
# preview, and downstream frame compositing/upscaling can still
# bump quality post-hoc when needed.
#
# Nano Banana 2 Lite and Pro accept the literal string "1K" in their
# `resolution` parameter (provider route contract).
# The cast/prop lane keeps a portrait aspect
# ratio because square full-body prompts tend to produce turnarounds or
# contact sheets instead of one isolated character.
RESOLUTION_SPECS: dict[str, ResolutionSpec] = {
    "cast_image": ResolutionSpec(aspect_ratio="9:16", target_megapixels=1.0),
    # State variants keep the cast portrait aspect; "1K" is nano-banana's
    # literal resolution knob (see the 1K note above).
    "cast_state_img2img": ResolutionSpec(aspect_ratio="9:16", resolution="1K", target_megapixels=1.0),
    # No aspect ratio, deliberately. A swap edits a picture that already has
    # one -- a film frame is 16:9 and a comic panel is not -- and stating an
    # aspect here would re-frame the very shot the prompt is asking to leave
    # alone. Resolution matches the frame lane so the edited frame is still a
    # usable r2v conditioning image.
    "image_edit": ResolutionSpec(resolution="1K"),
    # location_grid: product tour is 21:9 / 2×3 even cells.
    # Call site may still override for legacy spectrum/cardinal modes.
    "location_grid": ResolutionSpec(aspect_ratio="21:9", resolution="1K"),
    "frame": ResolutionSpec(aspect_ratio="16:9", resolution="1K"),
    # A comic page is the render unit, not a composite of rendered panels, so
    # it is the one image in the pipeline nothing downstream conditions on —
    # the 1K cap above exists to keep frames inside the r2v payload limit, and
    # a page is never sent to r2v. It is also the only output a reader looks at
    # directly, at print proportions rather than screen ones.
    # 2:3 ONLY, and that is a lock amendment rather than a preference. GPT
    # Image 2's aspect_ratio accepts 1:1, 3:2 and 2:3 and nothing else, so the
    # 3:4 US comic trim the Goal Lock originally offered as the alternative is
    # not reachable on the locked provider at all. The two halves of the lock —
    # "GPT Image 2 only" and "2:3 or 3:4" — cannot both hold; the provider half
    # wins and 3:4 is withdrawn. Moving pages to a model that offers 3:4 is
    # explicitly not the fix. 2:3 is the nearest portrait: slightly taller and
    # narrower than a comic trim, still wide enough for a multi-panel tier.
    #
    # `quality` is GPT Image 2's tier knob and this lane takes the top one.
    # `resolution` is inert here — GPT Image 2 has no such parameter and
    # adapt_input_for_model drops it — and stays only as the tier this lane
    # reports for itself now that the nano-banana fallbacks, which did read it,
    # are gone from the route.
    "comic_page": ResolutionSpec(aspect_ratio="2:3", resolution="4K", quality="high"),
    # 480p by direction. On the native SKU this is a speed and bandwidth
    # choice, NOT a saving: docs.x.ai prices grok-imagine-video-1.5 at one
    # flat $0.080/sec across 480p/720p/1080p, so a clip costs the same at
    # every tier. What it does buy is "faster processing" (xAI's own words)
    # and it is the API's own default.
    "video_clip": ResolutionSpec(resolution="480p"),
    "xai_image": ResolutionSpec(aspect_ratio="16:9", resolution="1k"),
    # "single 1:1 image of the group" — CastNode's own definition of the tier.
    # Square rather than the cast lane's 9:16: a crowd is a mass across the
    # frame, and the portrait canvas produced one representative figure with
    # the rest of the group cropped away.
    "cast_crowd": ResolutionSpec(aspect_ratio="1:1", target_megapixels=1.0),
    # The source image sets the proportions of a restyle; asking for an aspect
    # would letterbox or crop what the user already approved.
    "restyle_image": ResolutionSpec(),
}


# Props ride the cast_image lane but are NOT portraits. A prop renders one
# image — the all-states grid — and a grid of equal cells wants a square
# canvas: 9:16 gave every cell a tall letterbox around an object that is
# rarely tall, and the Studio prop card is a 1:1 box, so the portrait was
# then centre-cropped on top of that. Callers pass this as the lane's
# ``aspect_ratio`` override; cast keeps 9:16.
PROP_REFERENCE_ASPECT_RATIO = "1:1"


# ── Live-Action Detection ─────────────────────────────────────────

LIVE_ACTION_STYLES: frozenset[str] = frozenset(
    {
        "live_retro_grain",
        "chiaroscuro_live",
        "live_soft_light",
        "live_clear",
    }
)


def is_live_action(media_style: str) -> bool:
    """Check if a media style requires live-action upscaling post-process."""
    return media_style in LIVE_ACTION_STYLES


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  Base I/O
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class HandlerInput(BaseModel):
    """Common fields shared by all image-generation handler inputs."""

    seed: Optional[int] = None
    output_format: str = "png"
    run_id: Optional[str] = None
    phase: str = ""
    sensitive_context: bool = False


class HandlerOutput(BaseModel):
    """Common fields shared by all handler outputs."""

    success: bool
    model_used: str = ""
    elapsed_s: float = 0.0
    error: Optional[str] = None
    error_detail: Optional[dict[str, Any]] = None
    run_id: Optional[str] = None
    phase: str = ""


class BatchResult(BaseModel):
    """Aggregate result for a batch of handler operations.

    Wraps a list of handler-specific outputs with summary counters.
    Used by ``BaseHandler.generate_batch()`` and batch server endpoints.
    """

    results: list[Any] = Field(default_factory=list)
    total: int = 0
    succeeded: int = 0
    failed: int = 0


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  1. Cast Image
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class CastImageInput(HandlerInput):
    """
    Input for cast member reference image generation.

    Model chain: google/nano-banana-2-lite -> google/nano-banana-pro.
    With ``base_image`` set: google/nano-banana-2-lite -> google/nano-banana-pro
    img2img conditioned on that composite (the ``cast_state_img2img`` route),
    so state variants stay anchored to the approved base instead of drifting
    on text-only re-prompts.
    Post-process: live-action styles -> prunaai/p-image-upscale to 2 MP.
    Aspect: 9:16 by default (cast portraits). Callers may override
    ``aspect_ratio`` / ``resolution`` for non-cast uses of this lane
    (e.g. location establishing plates at 16:9).
    Content: one full-body cast member, head-to-toes, one pose.
    """

    cast_id: str
    prompt: str  # Full assembled prompt including media-style prefix
    media_style: str  # e.g. "live_clear" — triggers upscale when live-action
    # Resolved prefix TEXT, when the caller already resolved one. The handler
    # guarantees the prompt leads with the media-style envelope, and resolves
    # that envelope through this field first so a project carrying an
    # onboarding-supplied prefix is led with THAT text rather than the table
    # entry its slug maps to — two different envelopes stacked on one prompt.
    # Empty -> resolve from ``media_style``.
    media_style_prefix: str = ""
    output_dir: Path  # Handler writes to {output_dir}/cast/composites/
    # Parent still to condition this render on (img2img). First plates leave
    # this empty. A set path that is missing on disk fails the job — it does
    # not fall back to text-to-image.
    base_image: Optional[Path] = None
    # Explicit render target under output_dir. State variants render straight
    # to their variant path so they never overwrite the base composite they
    # are conditioned on. Absent -> cast/composites/{cast_id}_ref.png.
    output_path: Optional[Path] = None
    # Optional aspect / resolution overrides. Empty → RESOLUTION_SPECS for the
    # active route (cast_image 9:16, cast_state_img2img 9:16 + 1K).
    aspect_ratio: str = ""
    resolution: str = ""
    # Explicit route key, for lanes that share this handler but not its model
    # chain — currently ``cast_crowd``. Empty → the handler picks as before
    # (``cast_state_img2img`` when conditioned on a base, else ``cast_image``).
    # An unknown key is ignored rather than raising: a payload built against a
    # newer route table must still render, on the default chain.
    route_key: str = ""


class CastImageOutput(HandlerOutput):
    """Output from cast image generation."""

    cast_id: str = ""
    image_path: Optional[Path] = None  # cast/composites/{cast_id}_ref.png
    upscaled: bool = False
    upscale_model_used: Optional[str] = None


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  2. Location Grid
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class LocationGridInput(HandlerInput):
    """
    Input for location reference image generation.

    Model chain: google/nano-banana-2-lite -> fallback google/nano-banana-pro.
    Aspect: 16:9 (or 21:9 spatial tour) | Resolution: 1K.

    Grid mode (env ``MORPHEUSWIRE_LOCATION_GRID_MODE`` or template aliases):
      * spatial_tour_2x3 — spatial-active Northstar 21:9 tour
      * shot_spectrum_3x3 (default) — wide/mid/close × high/eye/low
      * cardinal_2x2 — NORTH/EAST/WEST/SOUTH
    """

    location_id: str
    prompt: str  # Base location description (injected into grid prompt)
    template_type: str = "exterior"  # Preset key or mode alias (see location_grid.py)
    media_style: str = ""  # Optional style line injected into prompt
    output_dir: Path  # Handler writes to {output_dir}/locations/
    # Optional LLM-authored top-down room model (Floorplan.model_dump()), carried
    # as JSON — NOT routed through the text manifest DSL. When present the handler
    # derives per-cardinal panel descriptions from the matching wall and renders a
    # rough directional grid PNG (via the directional engine) to condition the
    # nano-banana generation so each panel shows the intended cardinal geometry.
    # Absent/empty → solid-lit media3d rough grid from location_seed / cardinal_views.
    floorplan: Optional[dict[str, Any]] = None
    # Per-cardinal SEMANTIC view text (northfacing/southfacing/eastfacing/
    # westfacing[/exterior_view]) from the location record — the prompt-driven
    # panel source. Used whenever floorplan-derived panels are unavailable
    # (always, in scene-construction bypass mode).
    cardinal_views: Optional[dict[str, str]] = None
    # Free-text location seed for solid-lit media3d env when Floorplan is empty
    # (structures, architecture_style, facing text). Always preferred for
    # multi-structure class recipes.
    location_seed: Optional[dict[str, Any]] = None
    # SUB-LOCATION generation (sublocations are first-class). When this input is for
    # a sub-location, ``location_id`` IS the sublocation id (so the grid + variants
    # land under the sub's own canonical paths), ``root_floorplan`` carries the
    # parent root's Floorplan JSON (the sub borrows the root geometry), and
    # ``sub_anchor`` is the LLM-authored normalized {x, z} position of the sub
    # within that root room. The handler builds the directional env from
    # ``root_floorplan`` and positions the cardinal cameras at ``sub_anchor`` so the
    # sub gets its own directional grid. Absent → root-location path unchanged.
    root_floorplan: Optional[dict[str, Any]] = None
    sub_anchor: Optional[dict[str, Any]] = None
    # Authoritative native construct supplied by the graph/API handoff. The
    # handler renders its rough grid from ``construct_env`` before considering
    # any legacy floorplan/text fallback. Ignored when location previs is off.
    spatial_construct: Optional[dict[str, Any]] = None
    construct_env: Optional[dict[str, Any]] = None
    construct_hash: str = ""
    # Parent establishing still. Tours must set this; a missing file fails
    # the job instead of inventing the place from prose.
    base_image: Optional[Path] = None
    # Dual photo-tour role (spatial-off plan): ``exterior`` | ``interior`` |
    # empty for legacy single composite. Selects output path
    # ``locations/{id}_{role}_grid.png`` and cell key prefixing.
    grid_role: str = ""


class LocationGridOutput(HandlerOutput):
    """Output from location grid generation, including the complete artifact bundle."""

    location_id: str = ""
    image_path: Optional[Path] = None
    resolution: str = ""
    grid_mode: str = ""
    grid_role: str = ""
    rough_grid_path: Optional[Path] = None
    variant_paths: dict[str, Path] = Field(default_factory=dict)
    provenance_path: Optional[Path] = None


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  3. Frame
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class FrameInput(HandlerInput):
    """
    Input for composed frame image generation at 1K.

    Model chain: google/nano-banana-2-lite -> fallback google/nano-banana-pro.
    Aspect: 16:9 | Resolution: 1K.
    Reference images: prior-frame continuity images plus all cast/prop/location
    reference images relevant to the frame.
    """

    frame_id: str
    prompt: str
    prompt_sheet_nodes_text: str = ""
    reference_images: list[Path] = Field(default_factory=list)
    output_dir: Path
    # Reference-pack semantics. "frame" is the Stage-4 contract: frames/ refs
    # are capped, stamped prior-frame continuity guides and a location plate
    # must ship.
    #
    # "page_panels" is a whole comic page, drawn in one call from the page's
    # own prose and the cast/location/prop references — panels are not rendered
    # separately and then assembled. Any frames/ ref that does ship is panel
    # artwork rather than a continuity guide, so it goes first, in order,
    # unstamped and uncapped; identity composites are allowed because the page
    # carries its own state continuity; and there is no location plate
    # contract. The render also switches to the "comic_page" resolution spec.
    reference_mode: Literal["frame", "page_panels"] = "frame"
    # Story Atom ``position.reuse`` stills. Blocking marked this shot as >=75%
    # the same picture as an earlier frame and named the difference, so the
    # named still is the base image this render continues from: it ships as
    # image1, ahead of the plates, rather than as a "previous" continuity guide.
    sequential_reference_images: list[Path] = Field(default_factory=list)


class FrameOutput(HandlerOutput):
    """Output from frame generation."""

    frame_id: str = ""
    image_path: Optional[Path] = None  # frames/composed/{frame_id}_gen.png
    resolution: str = ""
    downshifted: bool = False  # True if 4K->2K capacity rescue was used
    refs_used: Optional[list[str]] = None  # Relative paths of all refs sent


class ImageEditInput(HandlerInput):
    """Edit a picture that already exists, from images addressed by position.

    **The order is the contract.** These prompts refer to their inputs by
    number — "maintain the structure of image 1", "swap out the entity of
    image 2 ... with the new entity image3" — so position here is meaning, not
    presentation. `images[0]` is always the picture being edited; what follows
    is whatever that instruction refers to, in the order it refers to it.

    Deliberately NOT routed through `build_reference_pack`. That function
    re-buckets references by path (panel / previous / cast / location / prop),
    caps each bucket, and drops any cast reference that is not a state plate —
    all correct for composing a frame from nothing, all fatal for an edit
    addressed by index. Routed through it, the target picture would be
    re-classified as a continuity guide, a reference could be dropped outright,
    and whatever survived would reach the model in a different order than the
    sentence describing it.
    """

    frame_id: str
    prompt: str
    #: Ordered. ``images[0]`` is the picture being edited.
    images: list[Path] = Field(default_factory=list)
    output_dir: Path
    #: An edit keeps the picture's own proportions. Empty means "derive it from
    #: images[0]" (the handler picks the nearest supported ratio). Left unset
    #: entirely, the first live swap (2026-09-03) came back 768x1376 for a
    #: 1376x768 frame; "match_input_image" then matched the portrait plate.
    aspect_ratio: str = ""


class ImageEditOutput(HandlerOutput):
    """Output from an image edit."""

    frame_id: str = ""
    image_path: Optional[Path] = None
    model_used: str = ""
    refs_used: Optional[list[str]] = None


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  4. xAI Image
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class XAIImageInput(HandlerInput):
    """
    Direct xAI image generation/editing request.

    Model: grok-imagine-image-pro by default, env-overridable via
    MORPHEUSWIRE_XAI_IMAGE_MODEL or MORPHEUSWIRE_XAI_IMAGE_RESCUE_MODEL.
    Reference images are collapsed into one rescue sheet before calling
    /images/edits so the fallback is independent from Replicate's
    nano-banana input schema.
    """

    prompt: str
    output_path: Path
    reference_images: list[Path] = Field(default_factory=list)
    aspect_ratio: str = "16:9"
    resolution: str = "1k"
    model: Optional[str] = None
    frame_id: str = ""
    asset_id: str = ""
    rescue_reason: str = ""


class XAIImageOutput(HandlerOutput):
    """Output from direct xAI image generation/editing."""

    image_path: Optional[Path] = None
    reference_count: int = 0
    response_id: Optional[str] = None
    endpoint: str = ""


class RestyleImageInput(HandlerInput):
    """Convert one already-rendered image to a different media style.

    Model: prunaai/p-image-edit, no fallback (see MODEL_ROUTES). The source
    image is the edit target and the ONLY image sent — a restyle has no
    conditioning references, because everything it must preserve is already in
    the picture it is editing.

    ``media_style_prefix`` is the resolved prefix TEXT, not a slug: the handler
    builds the instruction from it via ``pipeline.media_style.restyle_prompt``
    so every lane restyles with the identical wording.
    """

    source_path: Path
    output_path: Path
    media_style_prefix: str
    media_style: str = ""
    # What is being restyled ("frame", "cast", "prop", "location", "page") and
    # its id — carried for cost attribution and progress, never for the prompt.
    asset_kind: str = ""
    asset_id: str = ""


class RestyleImageOutput(HandlerOutput):
    """Output from a media-style restyle."""

    image_path: Optional[Path] = None
    source_path: Optional[Path] = None
    asset_id: str = ""


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  6. Video Clip
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━


class VideoClipInput(BaseModel):
    """
    Input for text-to-video or reference-conditioned video generation.

    Model: grok-imagine-video-1.5 (native xAI reference-to-video).
    Resolution: 480p | Duration: suggested_duration clamped to 1-10s.
    Prompt: Morpheus mechanical prefix, then dialogue and motion/action.
    Audio: native generation — Grok synthesises dialogue + ambient.
    """

    frame_id: str
    dialogue_text: str  # Leads authored content after the mechanical prefix
    motion_prompt: str  # Motion/action description
    # Required for package-native video: the first Story Atom clip frame and
    # provider image1. Legacy callers may still omit it.
    frame_image_path: Optional[Path] = None
    reference_images: list[Path] = Field(default_factory=list)  # Cast/place/prop plates after frame slot
    reference_videos: list[Path] = Field(default_factory=list)  # Input video ingredients (triggers Seedance video_edit mode)
    base_video_path: Optional[Path] = None  # Primary base video ingredient for video editing
    owned_frame_images: list[Path] = Field(default_factory=list)  # Extra stills this clip owns, never prior shots
    authoritative_reference_plan: bool = False  # Exact package order; do not path-classify/re-rank
    prompt_sheet_video_text: str = ""  # Rendered as final R2V reference slot
    media_style: str = ""  # Style slug selects Grok or Seedance routing.
    suggested_duration: int = 5  # Seconds, clamped 1-10
    output_dir: Path
    run_id: Optional[str] = None
    phase: str = ""
    # Explicit director-selected transport bypasses legacy style routing,
    # reference packing and prompt mutation. The executor owns cloud spend
    # authorization and persists receipts before the handler may poll.
    selected_profile_request: Optional[dict[str, Any]] = None
    authorized_request_digest: str = ""
    on_provider_receipt: Optional[Callable[[str, dict[str, Any]], Awaitable[None]]] = Field(default=None, exclude=True)
    recover_request_id: str = ""


class VideoClipOutput(HandlerOutput):
    """Output from video clip generation."""

    frame_id: str = ""
    video_path: Optional[Path] = None  # video/clips/{frame_id}.mp4
    duration: int = 0  # Actual duration used (after clamping)
    resolution: str = "720p"
    provider_url: str = ""
    prediction_id: str = ""
    delivery_status: str = ""
    request_digest: str = ""
    request_profile_id: str = ""
    provider_receipt: dict[str, Any] = Field(default_factory=dict)
