/**
 * Lucidboard API Pricing Constants
 * 
 * All costs in USD. Updated December 2024.
 * Used for cost estimation and transparent user reporting.
 * 
 * LUCIDBOARD MODELS:
 * - Image: Flux 2 Pro, SeedDream 4.5, Nano Banana Pro (Gemini 3)
 * - Video: Veo 3.1 Fast, Kling O1, Luma Ray 3 (Reasoning)
 * - Audio: ElevenLabs 3, ElevenLabs SFX
 * - Analysis: Grok 4.1 Fast, Isaac 0.1
 */

// =============================================================================
// IMAGE GENERATION MODELS
// =============================================================================

export const IMAGE_MODELS = {
  // Black Forest Labs - Flux 2 Pro
  FLUX_2_PRO: {
    id: 'flux-2-pro',
    provider: 'bfl',
    model_id: 'flux-2-pro',
    display_name: 'Flux 2 Pro',
    pricing_type: 'megapixel', // Cost scales with resolution
    cost_per_megapixel: 0.03,
    cost_1024: 0.03, // 1 MP
    cost_2k: 0.062,  // 2.07 MP
    cost_4k: 0.249,  // 8.3 MP
    max_resolution: 4096,
    avg_generation_time_seconds: 2.5,
    quality_rating: 5,
    description: 'State-of-the-art quality, multi-reference conditioning, best text rendering',
  },

  // ByteDance - SeedDream 4.5
  SEEDDREAM_4_5: {
    id: 'seeddream-4.5',
    provider: 'bytedance',
    model_id: 'seedream-4.5',
    display_name: 'SeedDream 4.5',
    pricing_type: 'flat',
    cost_per_image: 0.025,
    cost_2k: 0.03,
    max_resolution: 2048,
    avg_generation_time_seconds: 1.8,
    quality_rating: 4,
    description: 'Ultra-fast 2K in <2s, natural-language editing, up to 6 reference images',
  },

  // Google - Nano Banana Pro (Gemini 3 Image)
  NANO_BANANA_PRO: {
    id: 'nano-banana-pro',
    provider: 'google',
    model_id: 'gemini-3.0-pro-image',
    display_name: 'Nano Banana Pro (Gemini 3)',
    pricing_type: 'token',
    tokens_per_image: 1290, // 1024×1024
    cost_per_million_tokens: 30,
    cost_per_image: 0.039, // 1290 × $30/1M
    max_resolution: 1024,
    avg_generation_time_seconds: 2.5,
    quality_rating: 5,
    description: 'Multimodal native generation, excellent photorealism, strong text rendering',
  },

  // Google - Gemini 3 Flash Image (budget option)
  GEMINI_3_FLASH_IMAGE: {
    id: 'gemini-3-flash-image',
    provider: 'google',
    model_id: 'gemini-3.0-flash-image',
    display_name: 'Gemini 3 Flash Image',
    pricing_type: 'flat',
    cost_per_image: 0.025,
    max_resolution: 1024,
    avg_generation_time_seconds: 1.5,
    quality_rating: 4,
    description: 'Faster budget option for drafts',
  },
} as const;

// =============================================================================
// VIDEO GENERATION MODELS
// =============================================================================

export const VIDEO_MODELS = {
  // Google - Veo 3.1 Fast (No Audio)
  VEO_3_1_FAST_SILENT: {
    id: 'veo-3.1-fast-silent',
    provider: 'google',
    model_id: 'veo-3.1-fast-generate-preview',
    display_name: 'Veo 3.1 Fast (No Audio)',
    cost_per_second: 0.10,
    cost_8s: 0.80,
    max_duration_seconds: 60, // With extensions
    base_duration_seconds: 8,
    extension_duration_seconds: 7,
    max_extensions: 20,
    avg_generation_time_seconds: 35,
    quality_rating: 4,
    has_audio: false,
    description: 'Fastest video generation, no audio',
  },

  // Google - Veo 3.1 Fast (With Audio)
  VEO_3_1_FAST_AUDIO: {
    id: 'veo-3.1-fast-audio',
    provider: 'google',
    model_id: 'veo-3.1-fast-generate-preview',
    display_name: 'Veo 3.1 Fast (With Audio)',
    cost_per_second: 0.15,
    cost_8s: 1.20,
    max_duration_seconds: 60,
    base_duration_seconds: 8,
    extension_duration_seconds: 7,
    max_extensions: 20,
    avg_generation_time_seconds: 45,
    quality_rating: 4,
    has_audio: true,
    description: 'Fast generation with native audio sync',
  },

  // Kuaishou - Kling O1 (First/Last Frame Interpolation)
  KLING_O1: {
    id: 'kling-o1',
    provider: 'kling',
    model_id: 'kling-o1',
    display_name: 'Kling O1',
    cost_per_second: 0.112,
    cost_5s: 0.56,
    cost_10s: 1.12,
    max_duration_seconds: 10,
    avg_generation_time_seconds: 60,
    quality_rating: 5,
    description: 'Keyframe interpolation - perfect for transitions with defined start/end',
    features: ['first_frame', 'last_frame', 'text_guided_style'],
  },

  // Luma - Ray 3 with Reasoning
  LUMA_RAY_3_REASONING: {
    id: 'luma-ray-3-reasoning',
    provider: 'luma',
    model_id: 'ray3-1080p-sdr',
    display_name: 'Luma Ray 3 (Reasoning)',
    credits_per_5s: 330,
    cost_per_second: 0.066,
    cost_5s: 0.66,
    cost_10s: 1.32,
    cost_20s: 2.64,
    max_duration_seconds: 20,
    avg_generation_time_seconds: 50,
    quality_rating: 4,
    has_reasoning: true,
    description: 'Enhanced prompt understanding, physics simulation, narrative coherence',
    features: ['reasoning_mode', 'camera_motion_concepts', 'dreamlike_motion'],
  },

  // Alternative Luma options
  LUMA_RAY_3_720P: {
    id: 'luma-ray-3-720p',
    provider: 'luma',
    model_id: 'ray3-720p-sdr',
    display_name: 'Luma Ray 3 720p',
    credits_per_5s: 320,
    cost_per_second: 0.064,
    cost_5s: 0.64,
    max_duration_seconds: 20,
    avg_generation_time_seconds: 40,
    quality_rating: 4,
    description: 'Budget 720p option',
  },
} as const;

// =============================================================================
// AUDIO GENERATION MODELS
// =============================================================================

export const AUDIO_MODELS = {
  // ElevenLabs 3 (Latest TTS)
  ELEVENLABS_3: {
    id: 'elevenlabs-3',
    provider: 'elevenlabs',
    model_id: 'eleven_multilingual_v3',
    display_name: 'ElevenLabs 3',
    chars_per_minute: 150,
    // Pricing by tier (per minute overage)
    pricing_tiers: {
      creator: { cost_per_minute: 0.15, cost_per_char: 0.001 },
      pro: { cost_per_minute: 0.12, cost_per_char: 0.0008 },
      scale: { cost_per_minute: 0.09, cost_per_char: 0.0006 },
      business: { cost_per_minute: 0.06, cost_per_char: 0.0004 },
    },
    default_tier: 'scale',
    cost_per_minute: 0.06, // Scale tier default
    cost_per_character: 0.0006,
    latency_ms: 150,
    languages: 32,
    quality_rating: 5,
    description: 'Latest TTS with enhanced emotional awareness',
  },

  // ElevenLabs 3 Flash (Low Latency)
  ELEVENLABS_3_FLASH: {
    id: 'elevenlabs-3-flash',
    provider: 'elevenlabs',
    model_id: 'eleven_flash_v3',
    display_name: 'ElevenLabs 3 Flash',
    chars_per_minute: 150,
    cost_per_minute: 0.04, // Lower cost
    cost_per_character: 0.0003,
    latency_ms: 75,
    quality_rating: 4,
    description: 'Ultra-low latency for real-time applications',
  },

  // ElevenLabs SFX (Sound Effects)
  ELEVENLABS_SFX: {
    id: 'elevenlabs-sfx',
    provider: 'elevenlabs',
    model_id: 'eleven_text_to_sound_v2',
    display_name: 'ElevenLabs SFX',
    cost_per_second: 0.01,
    cost_per_generation: 0.02, // When duration not specified
    quality_rating: 4,
    description: 'Text-to-sound effects generation',
  },
} as const;

// =============================================================================
// ANALYSIS/TWEEN MODELS
// =============================================================================

export const ANALYSIS_MODELS = {
  // xAI - Grok 4.1 Fast
  GROK_4_1_FAST: {
    id: 'grok-4.1-fast',
    provider: 'xai',
    model_id: 'grok-4-1-fast',
    display_name: 'Grok 4.1 Fast',
    cost_per_frame: 0.002,
    cost_batch_10: 0.018, // Slight discount for batches
    avg_response_time_ms: 200,
    description: 'Frame quality analysis, motion stability, composition scoring',
    capabilities: [
      'blur_detection',
      'stability_scoring', 
      'composition_analysis',
      'anchor_frame_selection',
      'continuity_checking',
    ],
  },

  // Internal - Isaac 0.1
  ISAAC_0_1: {
    id: 'isaac-0.1',
    provider: 'internal',
    model_id: 'isaac-0.1-blur-detect',
    display_name: 'Isaac 0.1',
    cost_per_frame: 0.001,
    avg_response_time_ms: 50,
    description: 'Specialized blur detection and stability scoring',
    capabilities: ['blur_detection', 'stability_scoring'],
    thresholds: {
      blur_acceptable: 0.3,
      stability_good: 0.7,
      combined_excellent: 0.8,
    },
  },
} as const;

// =============================================================================
// MEGAPIXEL CALCULATION FOR FLUX 2 PRO
// =============================================================================

export function calculateMegapixels(width: number, height: number): number {
  return (width * height) / 1_000_000;
}

export function calculateFlux2ProCost(width: number, height: number): number {
  const megapixels = calculateMegapixels(width, height);
  return megapixels * IMAGE_MODELS.FLUX_2_PRO.cost_per_megapixel;
}

// =============================================================================
// DIMENSION MATRIX (for UI resolution selector)
// =============================================================================

export const DIMENSION_MATRIX: Record<string, Record<string, { dims: [number, number]; mp: number; flux2Cost: number }>> = {
  '16:9': { 
    '1k': { dims: [1024, 576], mp: 0.59, flux2Cost: 0.018 },
    '2k': { dims: [1920, 1080], mp: 2.07, flux2Cost: 0.062 },
    '4k': { dims: [3840, 2160], mp: 8.29, flux2Cost: 0.249 },
  },
  '2.39:1': { 
    '1k': { dims: [1024, 428], mp: 0.44, flux2Cost: 0.013 },
    '2k': { dims: [2048, 858], mp: 1.76, flux2Cost: 0.053 },
    '4k': { dims: [4096, 1716], mp: 7.03, flux2Cost: 0.211 },
  },
  '1.85:1': { 
    '1k': { dims: [1024, 554], mp: 0.57, flux2Cost: 0.017 },
    '2k': { dims: [1998, 1080], mp: 2.16, flux2Cost: 0.065 },
    '4k': { dims: [3996, 2160], mp: 8.63, flux2Cost: 0.259 },
  },
  '4:3': { 
    '1k': { dims: [1024, 768], mp: 0.79, flux2Cost: 0.024 },
    '2k': { dims: [1440, 1080], mp: 1.56, flux2Cost: 0.047 },
    '4k': { dims: [2880, 2160], mp: 6.22, flux2Cost: 0.187 },
  },
  '1:1': { 
    '1k': { dims: [1024, 1024], mp: 1.05, flux2Cost: 0.031 },
    '2k': { dims: [2048, 2048], mp: 4.19, flux2Cost: 0.126 },
    '4k': { dims: [4096, 4096], mp: 16.78, flux2Cost: 0.503 },
  },
  '9:16': { 
    '1k': { dims: [576, 1024], mp: 0.59, flux2Cost: 0.018 },
    '2k': { dims: [1080, 1920], mp: 2.07, flux2Cost: 0.062 },
    '4k': { dims: [2160, 3840], mp: 8.29, flux2Cost: 0.249 },
  },
};

// =============================================================================
// PLATFORM FEE
// =============================================================================

export const PLATFORM_FEE_PERCENT = 0.05; // 5%

// =============================================================================
// COST CALCULATION HELPERS
// =============================================================================

export function calculateImageCost(
  modelId: string,
  width: number,
  height: number,
  frameCount: number = 1
): { subtotal: number; platformFee: number; total: number } {
  let costPerImage: number;

  if (modelId === 'flux-2-pro') {
    costPerImage = calculateFlux2ProCost(width, height);
  } else {
    const model = Object.values(IMAGE_MODELS).find(m => m.id === modelId);
    if (!model) throw new Error(`Unknown image model: ${modelId}`);
    costPerImage = model.cost_per_image ?? model.cost_1024 ?? 0.03;
  }

  const subtotal = costPerImage * frameCount;
  const platformFee = subtotal * PLATFORM_FEE_PERCENT;

  return {
    subtotal: Math.round(subtotal * 10000) / 10000,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round((subtotal + platformFee) * 100) / 100,
  };
}

export function calculateVideoCost(
  modelId: string,
  durationSeconds: number,
  withAudio: boolean = false
): { subtotal: number; platformFee: number; total: number } {
  let costPerSecond: number;

  // Handle Veo audio toggle
  if (modelId === 'veo-3.1-fast-silent' || modelId === 'veo-3.1-fast-audio') {
    costPerSecond = withAudio ? 0.15 : 0.10;
  } else {
    const model = Object.values(VIDEO_MODELS).find(m => m.id === modelId);
    if (!model) throw new Error(`Unknown video model: ${modelId}`);
    costPerSecond = model.cost_per_second;
  }

  const subtotal = costPerSecond * durationSeconds;
  const platformFee = subtotal * PLATFORM_FEE_PERCENT;

  return {
    subtotal: Math.round(subtotal * 10000) / 10000,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round((subtotal + platformFee) * 100) / 100,
  };
}

export function calculateDialogueCost(
  characterCount: number,
  tier: 'creator' | 'pro' | 'scale' | 'business' = 'scale'
): { subtotal: number; platformFee: number; total: number } {
  const pricing = AUDIO_MODELS.ELEVENLABS_3.pricing_tiers[tier];
  const subtotal = characterCount * pricing.cost_per_char;
  const platformFee = subtotal * PLATFORM_FEE_PERCENT;

  return {
    subtotal: Math.round(subtotal * 10000) / 10000,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round((subtotal + platformFee) * 100) / 100,
  };
}

export function calculateSfxCost(
  durationSeconds: number
): { subtotal: number; platformFee: number; total: number } {
  const subtotal = durationSeconds * AUDIO_MODELS.ELEVENLABS_SFX.cost_per_second;
  const platformFee = subtotal * PLATFORM_FEE_PERCENT;

  return {
    subtotal: Math.round(subtotal * 10000) / 10000,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round((subtotal + platformFee) * 100) / 100,
  };
}

export function calculateAnalysisCost(
  frameCount: number,
  useGrok: boolean = true,
  useIsaac: boolean = true
): { subtotal: number; platformFee: number; total: number } {
  let subtotal = 0;
  
  if (useGrok) {
    subtotal += frameCount * ANALYSIS_MODELS.GROK_4_1_FAST.cost_per_frame;
  }
  if (useIsaac) {
    subtotal += frameCount * ANALYSIS_MODELS.ISAAC_0_1.cost_per_frame;
  }

  const platformFee = subtotal * PLATFORM_FEE_PERCENT;

  return {
    subtotal: Math.round(subtotal * 10000) / 10000,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round((subtotal + platformFee) * 100) / 100,
  };
}

export function calculateTransitionCost(
  durationSeconds: number,
  modelId: string = 'kling-o1'
): { subtotal: number; platformFee: number; total: number } {
  // Kling O1 is recommended for transitions due to keyframe control
  return calculateVideoCost(modelId, durationSeconds);
}

// =============================================================================
// FULL PROJECT COST ESTIMATE
// =============================================================================

export interface ProjectCostEstimate {
  images: { count: number; width: number; height: number; cost: number };
  videos: { count: number; totalSeconds: number; withAudio: boolean; cost: number };
  transitions: { count: number; totalSeconds: number; cost: number };
  dialogue: { lineCount: number; totalChars: number; cost: number };
  sfx: { count: number; totalSeconds: number; cost: number };
  ambient: { count: number; totalSeconds: number; cost: number };
  analysis: { frameCount: number; cost: number };
  subtotal: number;
  platformFee: number;
  total: number;
  estimatedTimeMinutes: number;
}

export function estimateProjectCost(params: {
  imageModel: string;
  imageWidth: number;
  imageHeight: number;
  imageCount: number;
  videoModel: string;
  videoClips: { durationSeconds: number }[];
  withAudio: boolean;
  transitionModel: string;
  transitions: { durationSeconds: number }[];
  dialogueLines: { characterCount: number }[];
  dialogueTier?: 'creator' | 'pro' | 'scale' | 'business';
  sfxClips: { durationSeconds: number }[];
  ambientClips: { durationSeconds: number }[];
  analyzeFrames: boolean;
}): ProjectCostEstimate {
  // Images
  const imageCost = calculateImageCost(
    params.imageModel,
    params.imageWidth,
    params.imageHeight,
    params.imageCount
  );

  // Videos
  const totalVideoSeconds = params.videoClips.reduce((sum, c) => sum + c.durationSeconds, 0);
  const videoCost = calculateVideoCost(params.videoModel, totalVideoSeconds, params.withAudio);

  // Transitions
  const totalTransitionSeconds = params.transitions.reduce((sum, t) => sum + t.durationSeconds, 0);
  const transitionCost = calculateTransitionCost(totalTransitionSeconds, params.transitionModel);

  // Dialogue
  const totalDialogueChars = params.dialogueLines.reduce((sum, l) => sum + l.characterCount, 0);
  const dialogueCost = calculateDialogueCost(totalDialogueChars, params.dialogueTier || 'scale');

  // SFX
  const totalSfxSeconds = params.sfxClips.reduce((sum, s) => sum + s.durationSeconds, 0);
  const sfxCost = calculateSfxCost(totalSfxSeconds);

  // Ambient
  const totalAmbientSeconds = params.ambientClips.reduce((sum, a) => sum + a.durationSeconds, 0);
  const ambientCost = calculateSfxCost(totalAmbientSeconds); // Same pricing

  // Analysis
  const analysisCost = params.analyzeFrames 
    ? calculateAnalysisCost(params.imageCount, true, true)
    : { subtotal: 0, platformFee: 0, total: 0 };

  // Totals
  const subtotal = 
    imageCost.subtotal + 
    videoCost.subtotal + 
    transitionCost.subtotal + 
    dialogueCost.subtotal + 
    sfxCost.subtotal + 
    ambientCost.subtotal +
    analysisCost.subtotal;

  const platformFee = subtotal * PLATFORM_FEE_PERCENT;
  const total = subtotal + platformFee;

  // Estimate generation time
  const imageModel = Object.values(IMAGE_MODELS).find(m => m.id === params.imageModel);
  const videoModel = Object.values(VIDEO_MODELS).find(m => m.id === params.videoModel);
  
  const imageTime = params.imageCount * (imageModel?.avg_generation_time_seconds || 3);
  const videoTime = params.videoClips.length * (videoModel?.avg_generation_time_seconds || 45);
  const transitionTime = params.transitions.length * 60; // Kling O1 takes ~60s
  const audioTime = (params.dialogueLines.length + params.sfxClips.length) * 3;
  const analysisTime = params.analyzeFrames ? params.imageCount * 0.3 : 0;
  
  const estimatedTimeMinutes = Math.ceil(
    (imageTime + videoTime + transitionTime + audioTime + analysisTime) / 60
  );

  return {
    images: { 
      count: params.imageCount, 
      width: params.imageWidth,
      height: params.imageHeight,
      cost: imageCost.subtotal 
    },
    videos: { 
      count: params.videoClips.length, 
      totalSeconds: totalVideoSeconds, 
      withAudio: params.withAudio,
      cost: videoCost.subtotal 
    },
    transitions: { 
      count: params.transitions.length, 
      totalSeconds: totalTransitionSeconds, 
      cost: transitionCost.subtotal 
    },
    dialogue: { 
      lineCount: params.dialogueLines.length, 
      totalChars: totalDialogueChars, 
      cost: dialogueCost.subtotal 
    },
    sfx: { 
      count: params.sfxClips.length, 
      totalSeconds: totalSfxSeconds, 
      cost: sfxCost.subtotal 
    },
    ambient: { 
      count: params.ambientClips.length, 
      totalSeconds: totalAmbientSeconds, 
      cost: ambientCost.subtotal 
    },
    analysis: {
      frameCount: params.analyzeFrames ? params.imageCount : 0,
      cost: analysisCost.subtotal,
    },
    subtotal: Math.round(subtotal * 100) / 100,
    platformFee: Math.round(platformFee * 100) / 100,
    total: Math.round(total * 100) / 100,
    estimatedTimeMinutes,
  };
}

// =============================================================================
// TYPES
// =============================================================================

export type ImageModelId = keyof typeof IMAGE_MODELS;
export type VideoModelId = keyof typeof VIDEO_MODELS;
export type AudioModelId = keyof typeof AUDIO_MODELS;
export type AnalysisModelId = keyof typeof ANALYSIS_MODELS;
export type AspectRatio = keyof typeof DIMENSION_MATRIX;
export type ResolutionTier = '1k' | '2k' | '4k';
export type ElevenLabsTier = 'creator' | 'pro' | 'scale' | 'business';

// =============================================================================
// MODEL SELECTION HELPERS
// =============================================================================

export const MODEL_RECOMMENDATIONS = {
  fastImageDrafts: 'seeddream-4.5',
  productionImages: 'flux-2-pro',
  photorealisticImages: 'nano-banana-pro',
  quickVideoClips: 'veo-3.1-fast-silent',
  videoWithSound: 'veo-3.1-fast-audio',
  sceneTransitions: 'kling-o1',
  dreamlikeMotion: 'luma-ray-3-reasoning',
  dialogue: 'elevenlabs-3',
  soundEffects: 'elevenlabs-sfx',
  frameAnalysis: 'grok-4.1-fast',
  blurDetection: 'isaac-0.1',
} as const;
