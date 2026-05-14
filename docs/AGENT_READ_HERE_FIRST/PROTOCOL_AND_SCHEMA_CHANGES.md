# Protocol & Schema Changes

> **Priority 0 — Agents read this FIRST.**
>
> Tracks changes to protocols, schemas, external tool behaviors, CLI interfaces,
> and any other external dependency that behaves differently from what agents
> might expect based on training data.

## 2026-05-02 — All nano-banana generations now run at `resolution: "1K"`

**What changed.** Every Replicate call to `google/nano-banana-2` and
`google/nano-banana-pro` now passes `resolution: "1K"` in the input
dict. Previously: storyboard / location at 2K, frame at 4K.

**Why.** A 4K nano-banana frame returns ~5504×3072 PNG (≈18 MB). When
that frame is forwarded to `xai/grok-imagine-r2v` as a conditioning
image, the gRPC payload bumps against Replicate's message size cap
and the model returns "Director: unexpected error handling
prediction (E9243)". 1K (≈1280×720 at 16:9, ≈1024×1024 at 1:1) is
plenty of resolution for r2v conditioning, storyboard preview, and
location reference. Frame compositing/upscaling can still bump
quality post-hoc when needed.

**Where the change lives.**
- `handlers/models.py:RESOLUTION_SPECS` — frame / storyboard /
  location_grid set to `"1K"`.
- `server.py:/internal/edit-image` and `/internal/fresh-generation` —
  hard-coded `"resolution": "4K"` flipped to `"1K"`.
- `server.py:_build_pro_capacity_rescue_input` — rescue path also
  stays at `"1K"` instead of downshifting from 4K → 2K.
- `cast_image` (prunaai/p-image, NOT nano-banana) is unaffected —
  it uses `target_megapixels` not the nano-banana `resolution`
  enum. Bumped from 2.0 MP → 1.0 MP for parity.

**API param shape (both nano-banana models).** Per
`docs/AGENT_READ_HERE_FIRST/replicate_nano-banana-{2,pro}.md`:

| Param | Type | Accepted values |
|---|---|---|
| `resolution` | enum string | `"1K"`, `"2K"`, `"4K"` (n-b-2 also accepts `"512"`) |
| `image_input` | array[URI] | up to 14 reference image URLs |
| `aspect_ratio` | enum string | `"1:1"`, `"16:9"`, `"9:16"`, etc. |
| `output_format` | enum | `"jpg"` (default) or `"png"` |

**Verification.** After deploy, check that frames in
`screenwire_project_assets` are roughly 1280×720 instead of 5504×3072.
E9243 incidence on Phase 6 video generation should drop materially.
