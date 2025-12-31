# Lucidboard API Cost Matrix

> **Last Updated**: December 2024  
> **Purpose**: Transparent cost tracking and user-facing generation estimates

---

## Quick Reference — Cost Per Unit (Lucidboard Models)

| Category | Model | Provider | Cost | Unit | Notes |
|----------|-------|----------|------|------|-------|
| **Image** | Flux 2 Pro | BFL API | $0.030 | per MP | ~$0.03 @ 1MP (1024×1024) |
| **Image** | SeedDream 4.5 | ByteDance | $0.025 | per image | Fast, 2K in ~1.8s |
| **Image** | Nano Banana Pro (Gemini 3) | Google | $0.039 | per image | 1290 tokens × $30/1M |
| **Video** | Veo 3.1 Fast | Google | $0.100 | per second | No audio |
| **Video** | Veo 3.1 Fast | Google | $0.150 | per second | With audio |
| **Video** | Kling O1 | Kuaishou | $0.112 | per second | First/last frame interp |
| **Video** | Luma Ray 3 (Reasoning) | Luma | $0.066 | per second | 1080p SDR |
| **Audio** | ElevenLabs 3 | ElevenLabs | $0.060 | per minute | Scale tier TTS |
| **Audio** | ElevenLabs SFX | ElevenLabs | $0.010 | per second | Sound effects |
| **Analysis** | Grok 4.1 Fast | xAI | $0.002 | per frame | Vision analysis |
| **Analysis** | Isaac 0.1 | Internal | $0.001 | per frame | Blur/stability detection |

---

## Image Generation Models

### Flux 2 Pro (Black Forest Labs)

**Megapixel-based pricing** — cost scales with output resolution

| Resolution | Megapixels | Cost | Notes |
|------------|------------|------|-------|
| 1024×1024 | 1.0 MP | $0.030 | Standard square |
| 1920×1080 | 2.07 MP | $0.062 | 2K landscape |
| 2048×2048 | 4.0 MP | $0.120 | 2K square |
| 3840×2160 | 8.3 MP | $0.249 | 4K landscape |

**Model ID**: `flux-2-pro` via BFL API  
**Speed**: ~2-3s generation  
**Quality**: ★★★★★  
**Features**: Multi-reference conditioning, state-of-the-art consistency, text rendering

```
Cost = $0.03 × (width × height / 1,000,000)
```

### SeedDream 4.5 (ByteDance)

| Resolution | Cost | Speed | Notes |
|------------|------|-------|-------|
| 1024×1024 | $0.020 | ~1.5s | Draft |
| 2048×2048 | $0.030 | ~1.8s | Production |

**Model ID**: `seedream-4.5` via BytePlus / Fal.ai / Replicate  
**Speed**: Sub-2s for 2K  
**Quality**: ★★★★☆  
**Features**: Natural-language editing, up to 6 reference images, bilingual (EN/CN)

### Nano Banana Pro (Gemini 3 Image)

| Model | Cost/Image | Resolution | Notes |
|-------|------------|------------|-------|
| Gemini 3 Pro Image | $0.039 | 1024×1024 | 1290 tokens @ $30/1M |
| Gemini 3 Flash Image | $0.025 | 1024×1024 | Faster, slightly lower quality |

**Model ID**: `gemini-3.0-pro-image` / `gemini-3.0-flash-image`  
**Speed**: ~2-3s  
**Quality**: ★★★★★  
**Features**: Multimodal native, excellent photorealism, strong text rendering

**Token calculation**: Output images up to 1024×1024 = 1,290 tokens

---

## Video Generation Models

### Veo 3.1 Fast (Google)

| Config | Cost/Second | Cost/8s | Notes |
|--------|-------------|---------|-------|
| No Audio | $0.100 | $0.80 | Silent video |
| With Audio | $0.150 | $1.20 | Native audio generation |

**Model ID**: `veo-3.1-fast-generate-preview`  
**Max Duration**: 8s base, extendable to ~60s  
**Resolution**: Up to 1080p  
**Speed**: ~30-45s generation  
**Quality**: ★★★★☆

**Extension pricing**: Each 7s extension at same per-second rate

| Duration | No Audio | With Audio |
|----------|----------|------------|
| 8s | $0.80 | $1.20 |
| 15s (1 ext) | $1.50 | $2.25 |
| 22s (2 ext) | $2.20 | $3.30 |
| 60s (max) | $6.00 | $9.00 |

### Kling O1 (Kuaishou)

**First-frame-to-last-frame interpolation** — keyframe-constrained generation

| Duration | Cost | Credits (ImagineArt) |
|----------|------|----------------------|
| 5s | $0.56 | 340 credits |
| 10s | $1.12 | 680 credits |

**Model ID**: `kling-o1` / `fal-ai/kling-video/o1`  
**Cost/Second**: $0.112  
**Resolution**: Up to 1080p  
**Speed**: ~60s generation  
**Quality**: ★★★★★

**Use cases**: 
- Timelapse transformations
- Morphing sequences  
- Narrative scene transitions with defined endpoints
- Product transformation videos

**Comparison to other Kling models**:

| Model | Cost/5s | Use Case |
|-------|---------|----------|
| Kling O1 | $0.56 | Keyframe interpolation |
| Kling 2.1 Standard | $0.14 | General I2V |
| Kling 2.1 Pro | $0.49 | Higher quality I2V |
| Kling 2.5 Pro | $0.42 | 210 credits, faster |
| Kling 2.6 Pro | $0.84 | 420 credits, newest |

### Luma Ray 3 with Reasoning

| Resolution | Duration | Credits | Est. Cost |
|------------|----------|---------|-----------|
| 720p SDR | 5s | 320 | $0.64 |
| 720p SDR | 10s | 640 | $1.28 |
| 1080p SDR | 5s | 330 | $0.66 |
| 1080p SDR | 10s | 660 | $1.32 |
| 1080p SDR | 20s | 1320 | $2.64 |

**Model ID**: `ray3-1080p-sdr` with reasoning mode  
**Cost/Second**: ~$0.066 (1080p)  
**Resolution**: Up to 1080p  
**Speed**: ~40-50s generation  
**Quality**: ★★★★☆

**Reasoning features**:
- Enhanced prompt understanding
- Better physics simulation
- Improved narrative coherence
- Camera motion concepts (dolly, orbit, etc.)

---

## Audio Generation — ElevenLabs

### ElevenLabs 3 (Text-to-Speech)

**Latest TTS model with enhanced emotional awareness**

| Plan | Included Minutes | Overage Rate | Per Character |
|------|------------------|--------------|---------------|
| Creator | ~200 min | $0.15/min | ~$0.001 |
| Pro | ~1,000 min | $0.12/min | ~$0.0008 |
| Scale | ~4,000 min | $0.09/min | ~$0.0006 |
| Business | ~22,000 min | $0.06/min | ~$0.0004 |

**Model ID**: `eleven_multilingual_v3` / `eleven_flash_v3`  
**Latency**: 75ms (Flash), 150ms (Multilingual)  
**Languages**: 32+  
**Quality**: ★★★★★

**Character-to-Duration**: ~150 characters ≈ 1 minute

| Dialogue Length | Characters | Scale Tier Cost |
|-----------------|------------|-----------------|
| Short line | 50 | $0.03 |
| Medium line | 100 | $0.06 |
| Long line | 200 | $0.12 |
| Paragraph | 500 | $0.30 |

### ElevenLabs SFX (Sound Effects)

| Feature | Billing | Cost |
|---------|---------|------|
| Text-to-SFX (with duration) | Per second | $0.01/s |
| Text-to-SFX (auto duration) | Per generation | $0.02 |
| SFX Isolation | Per 6s of audio | $0.01 |

**Model ID**: `eleven_text_to_sound_v2`  
**Quality**: ★★★★☆

**Example costs**:

| SFX Type | Duration | Cost |
|----------|----------|------|
| Footstep | 1s | $0.01 |
| Door creak | 2s | $0.02 |
| Thunder | 5s | $0.05 |
| Ambient loop | 30s | $0.30 |

---

## Analysis/Tween Models

### Grok 4.1 Fast (xAI)

**Vision model for frame quality analysis and research**

| Task | Cost | Speed |
|------|------|-------|
| Single frame analysis | $0.002 | ~200ms |
| Batch analysis (10 frames) | $0.018 | ~1.5s |
| Continuity check (2 frames) | $0.004 | ~400ms |

**Model ID**: `grok-4-1-fast`  
**Use cases**:
- Frame quality scoring (blur, noise, artifacts)
- Motion stability analysis
- Composition integrity checking
- Anchor frame selection for video extension

**Analysis output example**:
```json
{
  "blur_score": 0.15,
  "stability_score": 0.92,
  "composition_score": 0.88,
  "recommended_as_anchor": true
}
```

### Isaac 0.1 (Internal)

**Specialized blur detection and stability scoring**

| Task | Cost | Speed |
|------|------|-------|
| Blur detection | $0.001 | ~50ms |
| Stability score | $0.001 | ~50ms |
| Full frame analysis | $0.002 | ~100ms |

**Model ID**: `isaac-0.1-blur-detect`  
**Use cases**:
- Pre-filtering frames before expensive video generation
- Selecting best anchor frames from clip endings
- Quality gate for generation pipeline

**Thresholds**:
- Blur score < 0.3 → Acceptable for anchor
- Stability score > 0.7 → Good for extension
- Combined score > 0.8 → Excellent candidate

---

## Transition Generation

Uses video generation models for AI-powered transitions:

| Type | Recommended Model | Duration | Est. Cost |
|------|-------------------|----------|-----------|
| Morph | Kling O1 | 1.0s | $0.11 |
| Camera Move | Veo 3.1 Fast | 1.0s | $0.10 |
| Time Warp | Luma Ray 3 | 1.0s | $0.07 |
| Match Cut | Kling O1 | 0.5s | $0.06 |
| Custom | Veo 3.1 Fast (audio) | 1.0s | $0.15 |

**Kling O1 advantage**: First/last frame control perfect for transitions where you know both endpoints.

---

## Cost Calculation Formulas

### Image Generation (Flux 2 Pro)

```
megapixels = (width × height) / 1,000,000
base_cost = $0.03 × megapixels
platform_fee = base_cost × 0.05
total = base_cost + platform_fee
```

### Video Generation (Veo 3.1 Fast)

```
base_cost = $0.10 × duration_seconds  (no audio)
base_cost = $0.15 × duration_seconds  (with audio)
platform_fee = base_cost × 0.05
total = base_cost + platform_fee
```

### Audio Generation (ElevenLabs 3)

```
dialogue_minutes = character_count / 150
dialogue_cost = dialogue_minutes × $0.06  (Scale tier)
sfx_cost = sfx_duration_seconds × $0.01
total_audio = dialogue_cost + sfx_cost
```

### Analysis Pipeline (Grok + Isaac)

```
grok_cost = frame_count × $0.002
isaac_cost = frame_count × $0.001
total_analysis = grok_cost + isaac_cost
```

### Full Scene Generation

```
scene_cost = image_cost + video_cost + audio_cost + transition_cost + analysis_cost
project_cost = Σ(all scene costs)
platform_fee = project_cost × 0.05
final_total = project_cost + platform_fee
```

---

## User-Facing Cost Estimate Template

```
┌─────────────────────────────────────────────────────────────┐
│  GENERATION COST ESTIMATE                                   │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  PROJECT: "Dawn Watching" (12 scenes, 47 frames)           │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐ │
│  │ IMAGES                                                 │ │
│  │ Model: Flux 2 Pro @ 2K (2.07 MP)                      │ │
│  │ 47 frames × $0.062 = $2.91                            │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐ │
│  │ VIDEO CLIPS                                            │ │
│  │ Model: Veo 3.1 Fast (with audio)                      │ │
│  │ 47 clips × 5s × $0.15/s = $35.25                      │ │
│  │ Extensions: 8 clips × 3s × $0.15/s = $3.60            │ │
│  │ Subtotal: $38.85                                       │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐ │
│  │ TRANSITIONS                                            │ │
│  │ Model: Kling O1 (keyframe interpolation)              │ │
│  │ 11 transitions × 1s × $0.112/s = $1.23                │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐ │
│  │ AUDIO                                                  │ │
│  │ Model: ElevenLabs 3                                   │ │
│  │ Dialogue: 23 lines (~1,150 chars) = $0.46             │ │
│  │ SFX: 18 effects × 2s avg (ElevenLabs SFX) = $0.36     │ │
│  │ Ambient: 4 beds × 30s avg = $1.20                     │ │
│  │ Subtotal: $2.02                                        │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                             │
│  ┌───────────────────────────────────────────────────────┐ │
│  │ ANALYSIS                                               │ │
│  │ Grok 4.1 Fast: 47 frames × $0.002 = $0.09             │ │
│  │ Isaac 0.1: 47 frames × $0.001 = $0.05                 │ │
│  │ Subtotal: $0.14                                        │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                             │
│  ─────────────────────────────────────────────────────────  │
│                                                             │
│  Generation Subtotal:          $45.15                       │
│  Platform Fee (5%):            $2.26                        │
│  ─────────────────────────────────────────────────────────  │
│  ESTIMATED TOTAL:              $47.41                       │
│                                                             │
│  Est. Generation Time: ~35 minutes                          │
│                                                             │
│  ⚠️ Actual costs may vary based on API pricing at runtime  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## Cost Tier Recommendations

### Budget Tier (~$0.20/frame total)
- **Images**: SeedDream 4.5 @ 1K ($0.02)
- **Video**: Veo 3.1 Fast no-audio ($0.50/5s)
- **Audio**: ElevenLabs Pro tier
- **Analysis**: Isaac only ($0.001/frame)
- **Best for**: Drafts, storyboards, previews

### Production Tier (~$0.80/frame total)
- **Images**: Flux 2 Pro @ 2K ($0.06)
- **Video**: Veo 3.1 Fast with audio ($0.75/5s)
- **Audio**: ElevenLabs Scale tier
- **Analysis**: Grok + Isaac ($0.003/frame)
- **Best for**: Client presentations, test renders

### Premium Tier (~$2.00/frame total)
- **Images**: Flux 2 Pro @ 4K ($0.12)
- **Video**: Kling O1 for transitions + Veo 3.1 for clips
- **Audio**: ElevenLabs Business tier
- **Analysis**: Full Grok analysis
- **Best for**: Final delivery, high-end production

---

## API Endpoint Reference

### Environment Variables

```env
# Image Generation
BFL_API_KEY=your-black-forest-labs-key
BYTEDANCE_API_KEY=your-bytedance-key
GOOGLE_API_KEY=your-google-api-key

# Video Generation
GOOGLE_API_KEY=your-google-api-key  # Veo 3.1
KLING_API_KEY=your-kling-api-key
LUMA_API_KEY=your-luma-api-key

# Audio Generation
ELEVENLABS_API_KEY=your-elevenlabs-api-key

# Analysis
XAI_API_KEY=your-xai-api-key
```

### Base URLs

| Provider | Base URL | Models |
|----------|----------|--------|
| Black Forest Labs | `https://api.bfl.ai/v1` | Flux 2 Pro |
| ByteDance/BytePlus | `https://api.byteplus.com/v1` | SeedDream 4.5 |
| Google Gemini | `https://generativelanguage.googleapis.com/v1` | Nano Banana Pro, Veo 3.1 |
| Kuaishou/Kling | `https://api.klingai.com/v1` | Kling O1 |
| Luma Labs | `https://api.lumalabs.ai/v1` | Ray 3 |
| ElevenLabs | `https://api.elevenlabs.io/v1` | ElevenLabs 3, SFX |
| xAI | `https://api.x.ai/v1` | Grok 4.1 Fast |

---

## Model Selection Guide

| Need | Recommended Model | Why |
|------|-------------------|-----|
| Fast image drafts | SeedDream 4.5 | Sub-2s, good quality |
| Production images | Flux 2 Pro | Best quality, text rendering |
| Photorealistic images | Nano Banana Pro | Excellent realism |
| Quick video clips | Veo 3.1 Fast (no audio) | Cheapest per-second |
| Video with sound | Veo 3.1 Fast (with audio) | Native audio sync |
| Scene transitions | Kling O1 | Keyframe control |
| Dreamlike motion | Luma Ray 3 | Reasoning mode |
| Dialogue | ElevenLabs 3 | Best emotional TTS |
| Sound effects | ElevenLabs SFX | Text-to-sound |
| Frame analysis | Grok 4.1 Fast | Vision understanding |
| Blur detection | Isaac 0.1 | Fast, cheap, specialized |

---

## Version History

| Date | Change |
|------|--------|
| 2024-12-31 | Initial cost matrix with Lucidboard-specific models |
| — | Added Flux 2 Pro megapixel pricing |
| — | Added Veo 3.1 Fast with/without audio |
| — | Added Kling O1 keyframe interpolation |
| — | Added Luma Ray 3 with reasoning |
| — | Added ElevenLabs 3 and SFX |
| — | Added Grok 4.1 Fast and Isaac 0.1 analysis |
