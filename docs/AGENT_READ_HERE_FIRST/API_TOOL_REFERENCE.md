# API & Tool Reference

> **Priority 0 — Agents read this FIRST.**
>
> Detailed reference for all external APIs and tools used by this project
> (endpoints, auth, rate limits, models, pricing, examples). Log everything so the
> next agent doesn't re-research it.

---

## Replicate · `openai/gpt-image-2` (image)  `webinfo` `api`

Used by the **location reference image** handler (`pipeline/handlers/location_grid.py`,
route key `location_grid`). Direct call, no fallback chain.

Input schema (differs from `google/nano-banana-*`):

| param | type | notes |
|---|---|---|
| `prompt` | string | **required** |
| `input_images` | array | conditioning/reference image URIs — NOTE the name (`input_images`, not nano-banana's `image_input`) |
| `aspect_ratio` | enum | **only** `1:1` \| `3:2` \| `2:3` — there is **no `16:9`** |
| `quality` | enum | `low` \| `medium` \| `high` \| `auto` — replaces nano-banana's `resolution` (`1K`/`2K`); there is **no resolution knob** |
| `output_format` | enum | `webp` (default) \| `png` \| `jpeg` |
| `moderation` | enum | `auto` (default) \| `low` — replaces nano-banana's `safety_filter_level` |
| `background` | enum | `auto` \| `opaque` (no transparent support) |
| `number_of_images` | int | up to 10 |
| `openai_api_key` | string | **optional** — when omitted, Replicate bills the call via `REPLICATE_API_TOKEN` (how we run it; we do NOT inject a key) |

There is **no `seed`** param. `adapt_input_for_model("openai/gpt-image-2", …)` in
`pipeline/handlers/base.py` renames `image_input`→`input_images` and whitelists the
above, dropping `resolution`/`safety_filter_level`/`seed`. Output is a URL (string or
1-element list), handled by `BaseHandler.extract_output_url` + `download_output`.
