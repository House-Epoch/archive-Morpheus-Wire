# ScreenWire AI - API Reference

> Generated file. Do not hand-edit this document.
> Rebuild with `python3 scripts/build_api_reference.py`. Source fragments are loaded only from `docs/AGENT_READ_HERE_FIRST/`.

## Source Fragments
- `docs/AGENT_READ_HERE_FIRST/API_TOOL_REFERENCE.md`
- `docs/AGENT_READ_HERE_FIRST/API_grok-4.20-spec-sheet.md`
- `docs/AGENT_READ_HERE_FIRST/replicate_grok-imagine-video.md`
- `docs/AGENT_READ_HERE_FIRST/replicate_nano-banana-2.md`
- `docs/AGENT_READ_HERE_FIRST/replicate_nano-banana-pro.md`
- `docs/AGENT_READ_HERE_FIRST/replicate_p-image-upscale.md`
- `docs/AGENT_READ_HERE_FIRST/replicate_p-image.md`

---

## API & Tool Reference

_Source: `docs/AGENT_READ_HERE_FIRST/API_TOOL_REFERENCE.md`_

> **Priority 0 — Agents read this FIRST.**
>
> Source fragment for the generated repo-root `docs/API_REFERENCE.md`.
>
> Keep API research notes under `docs/AGENT_READ_HERE_FIRST/` only. The aggregate
> reference is built from `API_*.md`, `api_*.md`, and `replicate_*.md` files
> in this directory via `python3 scripts/build_api_reference.py`.
>
> Put shared API contract notes here. Put provider-specific model research in
> sibling source fragments such as `replicate_*.md`.

---

## Grok 4.20 — Full Specification Sheet

_Source: `docs/AGENT_READ_HERE_FIRST/API_grok-4.20-spec-sheet.md`_

**Provider:** xAI (SpaceX/xAI)
**Release Date:** March 31, 2026 (Beta: February 17, 2026)
**Runtime Model ID:** `grok-latest`
**Knowledge Cutoff:** September 1, 2025 (November 2024 for Grok 3/4 base)
**Status:** Generally Available via API, X Premium+, SuperGrok

---

## Model Architecture

| Attribute | Detail |
|---|---|
| **Architecture** | Current Grok text model behind the `grok-latest` alias |
| **Structured Outputs** | Strict JSON schema via `response_format.type = "json_schema"` |
| **Agent Workflow** | Single model call per agent surface; no xAI multi-agent endpoint |
| **Parameters** | ~500B confirmed ("small" variant); larger variants in training |
| **Training Infrastructure** | Colossus supercluster (~200,000+ GPUs, scaling to 1M+) |
| **Training Data** | Public internet, third-party datasets, synthetic data, X firehose (~68M English tweets/day) |
| **Reasoning** | Native reasoning tokens (can be enabled/disabled via API parameter) |
| **Hallucination Rate** | ~4.2% (65% reduction from Grok 4's ~12%) |

---

## Context Window & Limits

| Attribute | Detail |
|---|---|
| **Context Window** | **2,000,000 tokens** |
| **Max Output Tokens** | 128,000 tokens |
| **Image Input** | Supported — jpg/jpeg, png; max 20 MiB per image; no limit on count |
| **Image Tokens** | 256–1,792 tokens per image (depends on resolution) |
| **Video Input** | Supported (via X Video Understanding tool) |
| **Text-to-First-Token Latency** | ~10–11 seconds (reasoning mode); 45–90s for uncached 2M token fills |
| **Output Speed** | ~187–199 tokens/second |

---

## Pricing (per 1M tokens, USD)

| Token Type | Standard | Batch API (50% off) |
|---|---|---|
| **Input** | $2.00 | $1.00 |
| **Cached Input** | Discounted (auto) | Discounted (auto) |
| **Output** | $6.00 | $3.00 |
| **Reasoning** | Billed as output ($6.00) | $3.00 |

### Tool Invocation Costs (per 1,000 calls)

| Tool | Cost | API Name |
|---|---|---|
| Web Search | $5.00 | `web_search` |
| X Search | $5.00 | `x_search` |
| Code Execution | $5.00 | `code_execution` / `code_interpreter` |
| File Attachments | $10.00 | `attachment_search` |
| Collections / RAG | $2.50 | `collections_search` / `file_search` |
| Image Understanding | Token-based | `view_image` |
| X Video Understanding | Token-based | `view_x_video` |
| Remote MCP | Token-based | Per MCP server |

### Other Pricing

| Service | Cost |
|---|---|
| Voice Agent API | $0.05/min ($3.00/hr) |
| Text-to-Speech | $4.20 / 1M characters |
| Usage violation fee | $0.05 per flagged request |

---

## Model Variants

| Model ID | Input/M | Output/M | Context | Notes |
|---|---|---|---|---|
| `grok-4.20-reasoning` | $2.00 | $6.00 | 2M | Flagship — reasoning enabled |
| `grok-latest` | $2.00 | $6.00 | current xAI alias | Morpheus text-agent runtime |
| `grok-4` (0709) | $3.00 | $15.00 | 256K | Previous flagship, always-reasoning |
| `grok-4-fast-reasoning` | $0.20 | $0.50 | 2M | Budget reasoning model |
| `grok-4-fast-non-reasoning` | $0.20 | $0.50 | 2M | Budget, no chain-of-thought |
| `grok-code-fast-1` | $0.20 | $1.50 | 256K | Optimized for agentic coding |

---

## Capabilities

### Core

- **Reasoning:** Native chain-of-thought; enable/disable via `reasoning.enabled` parameter
- **Structured Outputs:** JSON mode with schema enforcement
- **Function Calling:** Full support for custom tool definitions
- **Streaming:** Server-sent events for real-time token delivery
- **Prompt Caching:** Automatic — no configuration needed; use `x-grok-conv-id` header to improve cache hit rate

### Built-in Server-Side Tools

- **Web Search** — live internet search and page browsing
- **X (Twitter) Search** — search posts, profiles, threads; real-time social data
- **Code Execution** — sandboxed Python environment
- **Collections Search (RAG)** — query uploaded document collections
- **File Attachments** — search through attached files
- **Image Understanding** — analyze images found via search tools
- **X Video Understanding** — analyze videos from X posts
- **Remote MCP Tools** — connect any Model Context Protocol server

### Multimodal

- **Input:** Text + Image (jpg/png, base64 or URL)
- **Output:** Text (+ image generation via separate `grok-4` image endpoint)
- **Image Generation:** Supported via dedicated endpoint ($0.02/image standard, $0.07/image high quality)
- **Video Generation:** Grok Imagine Video ($0.05/second)

---

## API Access

### Endpoints

| Protocol | URL |
|---|---|
| **REST API (Responses)** | `https://api.x.ai/v1/responses` |
| **REST API (Chat Completions)** | `https://api.x.ai/v1/chat/completions` |
| **gRPC** | See `xai-proto` public protobuf definitions |

### Regional Endpoints

| Region | Endpoint |
|---|---|
| US (us-east-1) | Default |
| EU (eu-west-1) | Available — same models and pricing |

### Authentication

- API key via `Authorization: Bearer $XAI_API_KEY`
- Keys created at `console.x.ai`
- Environment variable: `XAI_API_KEY`

---

## SDKs & Integration

### Official SDKs

| SDK | Install | Notes |
|---|---|---|
| **xAI Python SDK** | `pip install xai-sdk` | gRPC-based; sync (`Client`) + async (`AsyncClient`); Python 3.10+ |
| **OpenAI Python SDK** | `pip install openai` | Compatible — set `base_url="https://api.x.ai/v1"` |
| **Vercel AI SDK (JS)** | `npm install ai @ai-sdk/xai zod` | Official `@ai-sdk/xai` provider |
| **OpenAI Node SDK** | `npm install openai` | Compatible — set `baseURL` to `https://api.x.ai/v1` |

### API Compatibility

- **OpenAI Responses API** — fully supported (recommended)
- **OpenAI Chat Completions API** — supported
- **gRPC API** — high-performance alternative; public protobuf definitions at `github.com/xai-org/xai-proto`

### Code Editor Integrations

- Cursor, Windsurf, VS Code (via API key configuration)
- Codex CLI (set as custom provider)
- Claude Code (configurable provider)

### Third-Party Platforms

- OpenRouter
- Oracle Cloud Infrastructure (OCI) Generative AI
- LangChain / LlamaIndex (community integrations)

---

## Rate Limits

Rate limits are tiered based on spend. Check current limits at `console.x.ai/team/default/rate-limits`.

| Tier | Typical TPM | Typical RPM |
|---|---|---|
| **Default / Low** | 16K–200K tpm | 60–480 rpm |
| **Grok 4 Fast** | Up to 4M tpm | 480 rpm |
| **Grok 4.20** | Up to 10M tpm | 1,800 rpm |
| **Enterprise** | Custom | Custom |

- Exceeding limits returns HTTP `429`
- Batch API requests do not count against rate limits
- Request tier increases via xAI Console

---

## Advanced Features

### Batch API

- 50% off all token types (input, output, cached, reasoning)
- Asynchronous processing, typically within 24 hours
- No rate limit impact
- Text/language models only (image/video at standard rates)

### Prompt Caching

- Automatic — enabled for all requests, no configuration
- Prefix-matching: identical prompt prefixes served from cache
- Use `x-grok-conv-id` header with a constant UUID to increase cache hit rate
- Cached tokens billed at reduced rate

### Deferred Completions

- Queue requests for later processing
- Useful for non-urgent batch workloads

### Provisioned Throughput

- Reserved capacity for guaranteed performance
- Enterprise feature

### mTLS Authentication

- Mutual TLS for enhanced security
- Enterprise feature

---

## Benchmarks (Preliminary)

| Benchmark | Score | Notes |
|---|---|---|
| **Artificial Analysis Intelligence Index** | 49/100 | Well above median (31) for reasoning models in price tier |
| **LMArena ELO** | ~1505–1535 (est.) | Potentially #1 overall once fully ranked |
| **Alpha Arena (live trading)** | +12–34% returns | Only profitable AI model in competition |
| **ForecastBench** | #2 globally | Outperformed GPT-5, Gemini 3 Pro, Claude Opus 4.5 |
| **Hallucination Rate** | ~4.2% | Down from 12% (Grok 4); 65% reduction |
| **Output Speed** | 199 t/s | Well above median (69 t/s) for price tier |

---

## Limitations & Considerations

- **No fine-tuning** — limited preview only; not generally available
- **Stateless API** — no built-in conversation memory; developers must manage history
- **Long-context latency** — 2M token uncached requests incur 45–90s prefill time
- **Ecosystem maturity** — younger plugin/integration ecosystem vs. OpenAI/Anthropic
- **No `logprobs`** — `logprobs` field is ignored on Grok 4.20
- **No `presencePenalty` / `frequencyPenalty` / `stop`** — not supported on reasoning models
- **No `reasoning_effort`** — not available for Grok 4 models (errors if provided)
- **Image format** — only jpg/jpeg and png supported (no webp, gif, etc.)
- **Knowledge cutoff** — September 2025; requires Web Search / X Search tools for real-time data

---

## Quick Start

```python
# Using xAI native SDK
import os
from xai_sdk import Client
from xai_sdk.chat import user, system

client = Client(api_key=os.getenv("XAI_API_KEY"))
chat = client.chat.create(model="grok-4.20-reasoning")
chat.append(system("You are a helpful assistant."))
chat.append(user("Explain quantum computing in simple terms."))
response = chat.sample()
print(response.content)
```

```python
# Using OpenAI SDK (compatible)
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_XAI_API_KEY",
    base_url="https://api.x.ai/v1",
)
response = client.chat.completions.create(
    model="grok-latest",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain quantum computing in simple terms."},
    ],
    response_format={
        "type": "json_schema",
        "json_schema": {
            "name": "answer",
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
            "strict": True,
        },
    },
)
print(response.choices[0].message.content)
```

```javascript
// Using Vercel AI SDK
import { createXai } from '@ai-sdk/xai';
import { generateText } from 'ai';

const xai = createXai({ apiKey: process.env.XAI_API_KEY });
const { text } = await generateText({
  model: xai.responses('grok-4.20-reasoning'),
  system: "You are a helpful assistant.",
  prompt: "Explain quantum computing in simple terms.",
});
console.log(text);
```

---

## Resources

| Resource | URL |
|---|---|
| API Console | `https://console.x.ai` |
| Documentation | `https://docs.x.ai` |
| REST API Reference | `https://docs.x.ai/developers/rest-api-reference` |
| gRPC API Reference | `https://docs.x.ai/developers/grpc-api-reference` |
| Python SDK (GitHub) | `https://github.com/xai-org/xai-sdk-python` |
| Protobuf Definitions | `https://github.com/xai-org/xai-proto` |
| Cookbook & Examples | `https://github.com/xai-org/xai-cookbook` |
| System Prompts | `https://github.com/xai-org/grok-prompts` |
| Status Page | `https://status.x.ai` |

---

*Sources: xAI official documentation (docs.x.ai), Artificial Analysis, OpenRouter, independent reviews. Specifications current as of April 2026. Verify at docs.x.ai for the latest.*

---

## Replicate: Grok Imagine Video (xAI)

_Source: `docs/AGENT_READ_HERE_FIRST/replicate_grok-imagine-video.md`_

> **Purpose**: Image-to-video model that animates still images into short videos with synchronized audio.

## Links

- **Replicate Model**: https://replicate.com/xai/grok-imagine-video

## Specs

| Property | Value |
|----------|-------|
| Type | Image-to-video / Text-to-video / Video editing |
| Architecture | Autoregressive mixture-of-experts (Aurora) |
| Video Duration | 1–15 seconds for initial generation; extension model adds 2–10 seconds |
| Resolutions | 480p, 720p |
| Aspect Ratios | 16:9, 9:16, 1:1, 4:3, 3:4, 3:2, 2:3 |
| Audio | Native generation, auto-synchronized |
| Video Extension Input | MP4, H.264/H.265/AV1, 2–15 seconds |

## Pricing

Pricing is usage-based on Replicate. Exact per-run cost not published on the model page — check Replicate billing for current rates. Video models are typically priced per second of output.

## Generation Modes

| Mode | Description |
|------|-------------|
| **Normal** | Balanced, professional results |
| **Fun** | Dynamic, playful interpretations |
| **Custom** | Precise control over generation |

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `prompt` | string | *required* | Text description of desired video content |
| `image` | URI | — | Input image to animate (image-to-video mode) |
| `video` | URI | — | Input video to edit (video editing mode, max 8.7s) |
| `mode` | string | `"normal"` | `normal`, `fun`, or `custom` |
| `duration` | integer | — | Video length in seconds (1–15) |
| `resolution` | string | `"720p"` | `480p` or `720p` |
| `aspect_ratio` | string | `"16:9"` | 16:9, 9:16, 1:1, 4:3, 3:4, 3:2, 2:3 |

*Note: Full parameter schema not published on Replicate — above is inferred from documentation. Check the API tab for definitive schema.*

## Output

Returns a video file URL (MP4) with synchronized audio.

## Model Notes

- **Three modes**: text-to-video, image-to-video, and video editing
- **Extension workflow**: Phase 5 seeds extension from the last 3 seconds of the prior clip. The pipeline trims the leading 3-second overlap from each returned extension segment (via `_trim_extension_overlap` in `phase6_dialogue_extension.py`) before concatenation, producing seamless playback without repeated frames.
- Native audio generation — background music, sound effects, and ambient audio are generated and synced automatically
- Supports character animation with potential lip-sync capabilities
- Prompt structure recommendation: "Subject + Action + Setting + Camera + Lighting/Mood" in natural sentences
- Good for: product showcases, portrait animation, creative content, social media clips
- Video editing mode accepts input videos up to 8.7 seconds
- Uses xAI's Aurora autoregressive mixture-of-experts architecture

---

## Replicate: Nano Banana 2 (Google)

_Source: `docs/AGENT_READ_HERE_FIRST/replicate_nano-banana-2.md`_

> **Purpose**: Fast, high-quality image generation with multi-image reference support, conversational editing, and 14 aspect ratios. Powered by Gemini 3.1 Flash Image.

## Links

- **Replicate Model**: https://replicate.com/google/nano-banana-2
- **Google API Docs**: https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-image-preview

## Specs

| Property | Value |
|----------|-------|
| Type | Text-to-image / Image editing |
| Underlying Model | Gemini 3.1 Flash Image |
| Output Formats | JPG (default), PNG |
| Resolutions | 512px, 1K, 2K, 4K |
| Max Reference Images | 14 |
| Aspect Ratios | 1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 1:4, 4:1, 1:8, 8:1 |

## Pricing

Pricing is usage-based on Replicate. Exact per-image cost not published on the model page — check Replicate billing for current rates. Expected to be comparable to nano-banana-pro (see that doc for reference pricing).

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `prompt` | string | *required* | Text description of the desired image |
| `image_input` | array[URI] | `[]` | Up to 14 reference images for style transfer, editing, or multi-image fusion |
| `aspect_ratio` | string | `"1:1"` | One of 14 presets or `match_input_image` |
| `resolution` | string | `"2K"` | `512`, `1K`, `2K`, or `4K` |
| `output_format` | string | `"jpg"` | `jpg` or `png` |
| `match_input_image` | boolean | `false` | Auto-match aspect ratio to input image |

## Output

Returns a single image URL.

## Model Notes

- **Flash variant** — optimized for speed over the Pro model
- Strong text rendering with multilingual support
- Conversational editing: send an image + text prompt to modify it
- Multi-image fusion: blend up to 14 reference images in one composition
- Ultra-wide aspect ratios (1:8, 8:1) unique to this model
- Higher fidelity and stronger instruction following vs original Nano Banana
- Good for: rapid prototyping, product mockups, illustrations with text, batch generation

---

## Replicate: Nano Banana Pro (Google)

_Source: `docs/AGENT_READ_HERE_FIRST/replicate_nano-banana-pro.md`_

> **Purpose**: Google's state-of-the-art image generation and editing model. Powered by Gemini 3 Pro Image.

## Links

- **Replicate Model**: https://replicate.com/google/nano-banana-pro

## Specs

| Property | Value |
|----------|-------|
| Type | Text-to-image / Image editing |
| Underlying Model | Gemini 3 Pro Image |
| Output Formats | JPG (default), PNG |
| Resolutions | 1K, 2K, 4K |
| Max Reference Images | 14 |
| Max People Consistency | 5 people |
| Aspect Ratios | 1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9 |
| Watermark | SynthID (Google's digital watermark) |
| Total Runs | 20.7M+ |

## Pricing

| Resolution | Cost Per Image | Volume per $10 |
|------------|----------------|----------------|
| 1K | **$0.15** | ~66 images |
| 2K | **$0.15** | ~66 images |
| 4K | **$0.30** | ~33 images |
| Fallback model | **$0.035** | ~285 images |

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `prompt` | string | *required* | Text description of the desired image |
| `image_input` | array[URI] | `[]` | Up to 14 reference images for editing, style transfer, or multi-image fusion |
| `aspect_ratio` | enum | `match_input_image` | 1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9 |
| `resolution` | enum | `"2K"` | `1K`, `2K`, or `4K` |
| `output_format` | enum | `"jpg"` | `jpg` or `png` |
| `safety_filter_level` | enum | `"block_only_high"` | `block_low_and_above` (strictest), `block_medium_and_above`, `block_only_high` (most permissive) |
| `allow_fallback_model` | boolean | `false` | Routes to bytedance/seedream-5 if at capacity |

## Output

Returns a single image URL (string, URI format).

## Model Notes

- **Pro variant** — higher quality than Nano Banana 2 (Flash) but slower and more expensive
- Generates accurate, legible text in multiple languages
- Uses Gemini 3 Pro's reasoning for context-rich, detailed visuals
- Can blend up to 14 images while maintaining consistency
- Maintains resemblance of up to 5 people across compositions
- Can access Google Search for real-time information integration
- Professional editing: camera angles, lighting, color grading, depth of field
- SynthID watermarking on all outputs
- `allow_fallback_model` routes to bytedance/seedream-5 when at capacity ($0.035/image)(do not default on please)
- Known limitations: occasional inaccuracies, text quality varies by language, visual artifacts with advanced features, character consistency not perfect, capacity constraints possible

---

## Replicate: P-Image-Upscale (PrunaAI)

_Source: `docs/AGENT_READ_HERE_FIRST/replicate_p-image-upscale.md`_

> **Purpose**: Fast AI image upscaler supporting outputs up to 8 megapixels.

## Links

- **Replicate Model**: https://replicate.com/prunaai/p-image-upscale
- **Pruna API Docs**: https://docs.api.pruna.ai/guides/models/p-image-upscale

## Specs

| Property | Value |
|----------|-------|
| Type | Image upscaling |
| Speed | Under 1 second for 4 MP output |
| Max Output | 8 megapixels |
| Output Formats | JPEG, PNG, WebP |

## Pricing

| Resolution Range | Cost Per Image |
|------------------|----------------|
| 1–4 MP | **$0.005** |
| 5–8 MP | **$0.01** |

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `image` | URI | *required* | Input image to upscale |
| `mode` | string | `"target"` | `"target"` (set megapixels) or `"factor"` (set multiplier) |
| `target_megapixels` | number | — | Desired output in MP (1–8), target mode only |
| `factor` | number | — | Scale multiplier (1–8x), factor mode; output capped at 8 MP |
| `enhance_realism` | boolean | `true` | Improves realism, especially for AI-generated images |
| `enhance_details` | boolean | `false` | Sharpens textures and fine details |
| `output_format` | string | `"jpeg"` | `"jpeg"`, `"png"`, or `"webp"` |
| `quality` | integer | `80` | JPEG/WebP quality 0–100 |

## Output

Returns a single upscaled image URL in the specified format.

## Model Notes

- Two operational modes: target (set desired MP) vs factor (set multiplier)
- `enhance_realism` is on by default — particularly effective on AI-generated images
- `enhance_details` adds sharpening for textures and contrast
- Extremely cost-effective for pipeline upscaling workflows
- Ideal pairing: generate with p-image at low res → upscale with p-image-upscale to 4K+

---

## Replicate: P-Image (PrunaAI)

_Source: `docs/AGENT_READ_HERE_FIRST/replicate_p-image.md`_

> **Purpose**: Sub-1-second text-to-image generation built for production use cases.

## Links

- **Replicate Model**: https://replicate.com/prunaai/p-image
- **Pruna Docs**: https://docs.pruna.ai/en/docs-add-performance-pages/docs%5Fpruna%5Fendpoints/performance%5Fmodels/p-image.html
- **Prompting Guide**: https://docs.pruna.ai/en/docs-add-performance-pages/docs%5Fpruna%5Fendpoints/image%5Fgeneration/advanced.html

## Specs

| Property | Value |
|----------|-------|
| Type | Text-to-image |
| Speed | Sub-1 second per image |
| Output Format | JPG |
| Resolution | 256–1440px per dimension (multiples of 16) |
| Preset Aspect Ratios | 1:1, 16:9, 9:16, 4:3, 3:4, 3:2, 2:3, custom |

## Pricing

| Metric | Cost |
|--------|------|
| Per image | **$0.005** |

## Input Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `prompt` | string | *required* | Text description for image generation |
| `aspect_ratio` | string | `"16:9"` | Preset ratio or `"custom"` for explicit w/h |
| `width` | integer | — | 256–1440px, multiples of 16 (custom mode only) |
| `height` | integer | — | 256–1440px, multiples of 16 (custom mode only) |
| `seed` | integer | random | Reproducible generation seed |
| `disable_safety_checker` | boolean | `false` | Toggle safety filtering |

## Output

Returns a single JPG image URL.

## Model Notes

- Strongest selling points: speed, prompt adherence, and text rendering quality
- Built for production workloads — high throughput, low cost
- Pruna also offers a direct API at `https://api.pruna.ai/v1/predictions` (separate from Replicate)
- Supports async (polling) and sync (`Try-Sync: true` header) generation modes via Pruna's own API
- Good for: retail product shots, gaming assets, advertising creatives, concept art
