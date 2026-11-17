import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  AUDIO_MASTER_TIMING_PROMPT,
  COMIC_PAGE_PRESET_PROMPT,
  CONTINUITY_CONTINUE_PROMPT,
  SEVEN_PART_SHOT_SECTIONS,
  STORYBOARD_FRAME_DECOUPLING_PROMPT,
  VIDEO_PERFORMANCE_DECOUPLING_PROMPT,
} from '../prompt-economy/compiler.mjs';

const DEFAULT_CATALOG_PATH = fileURLToPath(new URL('../../catalog/playbooks.json', import.meta.url));

const MEDIUM_ALIASES = Object.freeze({
  comic: 'comic_book',
  comic_book: 'comic_book',
  storyboard: 'storyboard',
  film_cut: 'film_cut',
  film: 'film_cut',
  trailer: 'trailer',
  music_video: 'music_video',
});

export const ENGINE_MADE_CARD_TEMPLATES = Object.freeze({
  style_sheet: Object.freeze({
    card: 'style_sheet',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions', 'source'],
    engineOwnedFacets: ['inputs', 'prompt', 'tag', 'approved', 'sheet_image'],
    template: {
      card: 'style_sheet',
      name: '<medium>_style_sheet',
      medium: 'film_cut',
      source: 'generated',
      notes: [],
      exclusions: [],
    },
  }),
  identity: Object.freeze({
    card: 'identity',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions', 'source'],
    engineOwnedFacets: ['inputs', 'prompt', 'tag', 'image', 'approved'],
    template: {
      card: 'identity',
      name: '<entity>_identity',
      owner: '@<entity>',
      source: 'generated',
      notes: [],
      exclusions: [],
    },
  }),
  character_sheet: Object.freeze({
    card: 'character_sheet',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions'],
    engineOwnedFacets: ['inputs', 'prompt', 'image', 'approved'],
    template: {
      card: 'character_sheet',
      name: '<entity>_sheet',
      owner: '@<entity>',
      identity: '@<entity>_identity',
      notes: [],
      exclusions: [],
    },
  }),
  prop_reference: Object.freeze({
    card: 'prop_reference',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions', 'source'],
    engineOwnedFacets: ['inputs', 'prompt', 'tag', 'image', 'approved'],
    template: {
      card: 'prop_reference',
      name: '<prop>_<state>_ref',
      owner: '@<prop>',
      state: '@<prop>_<state>',
      identity: '@<prop>_identity',
      source: 'generated',
      notes: [],
      exclusions: [],
    },
  }),
  state_reference: Object.freeze({
    card: 'state_reference',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions', 'source'],
    engineOwnedFacets: ['inputs', 'prompt', 'tag', 'image', 'approved'],
    template: {
      card: 'state_reference',
      name: '<entity>_<state>_ref',
      owner: '@<entity>',
      state: '@<entity>_<state>',
      character_sheet: '@<entity>_sheet',
      source: 'generated',
      notes: [],
      exclusions: [],
    },
  }),
  location_reference: Object.freeze({
    card: 'location_reference',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions'],
    engineOwnedFacets: ['inputs', 'prompt', 'tag', 'image', 'approved'],
    template: {
      card: 'location_reference',
      name: '<location>_ref',
      owner: '@<location>',
      identity: '@<location>_identity',
      shots: [],
      notes: [],
      exclusions: [],
    },
  }),
  virtual_set: Object.freeze({
    card: 'virtual_set',
    ownerLayer: 'engine',
    workerEditableFacets: [],
    engineOwnedFacets: ['world_snapshot', 'extent', 'anchor_grids', 'previs_videos', 'blocking_stills', 'check_report'],
    template: {
      card: 'virtual_set',
      name: '<scene>_virtual_set',
      scene: '@<scene>',
      pipeline_stages: ['world', 'places', 'dressing', 'stand_ins', 'motion', 'cameras', 'hydrate'],
    },
  }),
  clip: Object.freeze({
    card: 'clip',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions'],
    engineOwnedFacets: ['inputs', 'prompt', 'video', 'approved'],
    template: {
      card: 'clip',
      name: '<shot>_clip',
      shot: '@<shot>',
      model: 'seedance_2_5',
      notes: [],
      exclusions: [],
    },
  }),
  page: Object.freeze({
    card: 'page',
    ownerLayer: 'engine',
    workerEditableFacets: ['notes', 'exclusions'],
    engineOwnedFacets: ['inputs', 'prompt', 'image', 'approved'],
    template: {
      card: 'page',
      name: '<shot>_page',
      shot: '@<shot>',
      model: 'nano_banana_2_1',
      notes: [],
      exclusions: [],
    },
  }),
  shot_continuity: Object.freeze({
    card: 'shot_continuity',
    ownerLayer: 'engine',
    workerEditableFacets: ['continuity', 'continues_from'],
    engineOwnedFacets: ['previous_output_stamp'],
    template: {
      card: 'shot_continuity',
      continuity: 'standalone',
    },
  }),
  shot_vocals: Object.freeze({
    card: 'shot_vocals',
    ownerLayer: 'engine',
    workerEditableFacets: ['performer', 'lines', 'mode', 'facing'],
    engineOwnedFacets: ['aligned_intervals'],
    template: {
      card: 'shot_vocals',
      performer: '@<performer>',
      lines: [],
      mode: 'lip_sync',
      facing: 'to_camera',
    },
  }),
  generation_settings: Object.freeze({
    card: 'generation_settings',
    ownerLayer: 'engine',
    workerEditableFacets: ['video_quality'],
    engineOwnedFacets: ['image_model', 'video_model', 'tts_model', 'aspect_ratio', 'image_resolution'],
    template: {
      card: 'generation_settings',
      image_model: 'nano_banana_2_1',
      image_resolution: '4K',
      video_model: 'seedance_2_5',
      tts_model: 'text2speech_v2',
      video_quality: null,
    },
  }),
  edit_timeline: Object.freeze({
    card: 'edit_timeline',
    ownerLayer: 'engine',
    workerEditableFacets: [],
    engineOwnedFacets: ['spans', 'total_duration_seconds', 'revision'],
    template: {
      card: 'edit_timeline',
      spans: [],
      total_duration_seconds: 0,
    },
  }),
  correction: Object.freeze({
    card: 'correction',
    ownerLayer: 'engine',
    workerEditableFacets: ['suggested_correction'],
    engineOwnedFacets: ['status', 'blast_radius'],
    template: {
      card: 'correction',
      target: '@<target>',
      time_range: { start: '0', end: '0' },
      issue: '',
      effect: '',
      why: '',
      suggested_correction: '',
      status: 'open',
    },
  }),
});

export const MEDIUM_PLAYBOOKS = Object.freeze({
  film_cut: Object.freeze({
    medium: 'film_cut',
    skillId: 'storyhouse/film-direction',
    shotKind: 'clip',
    aspectRatio: '16:9',
    imageModel: 'nano_banana_2_1',
    imageResolution: '4K',
    videoModel: 'seedance_2_5',
    requiresPrevisVideo: true,
    requiresBlockingStill: false,
    requiresActorFreeLocationGrid: true,
    requiresHumanQualityGate: true,
    decouplingInstruction: VIDEO_PERFORMANCE_DECOUPLING_PROMPT,
    audioMasterInstruction: AUDIO_MASTER_TIMING_PROMPT,
    continuityInstruction: CONTINUITY_CONTINUE_PROMPT,
    sevenPartShotOrder: [...SEVEN_PART_SHOT_SECTIONS],
    emphasis: ['blocking', 'movement_and_camera', 'performance', 'dialogue_lip_sync', 'sound_and_ambience'],
    skipped: [],
    deliverables: ['stitched_film_mp4', 'ordered_clips_zip'],
  }),
  trailer: Object.freeze({
    medium: 'trailer',
    skillId: 'storyhouse/trailer-editing',
    shotKind: 'clip',
    aspectRatio: '16:9',
    imageModel: 'nano_banana_2_1',
    imageResolution: '4K',
    videoModel: 'seedance_2_5',
    defaultRuntimePresets: ['90_120s', '30s_teaser'],
    requiresPrevisVideo: true,
    requiresBlockingStill: false,
    requiresActorFreeLocationGrid: true,
    requiresHumanQualityGate: true,
    spoilerGuard: true,
    closedMouthVoSpans: true,
    decouplingInstruction: VIDEO_PERFORMANCE_DECOUPLING_PROMPT,
    audioMasterInstruction: AUDIO_MASTER_TIMING_PROMPT,
    continuityInstruction: CONTINUITY_CONTINUE_PROMPT,
    sevenPartShotOrder: [...SEVEN_PART_SHOT_SECTIONS],
    emphasis: ['theme_progression', 'genre_hook', 'non_linear_montage', 'closed_mouth_vo', 'title_ending'],
    skipped: ['spoilers_after_midpoint'],
    deliverables: ['stitched_trailer_mp4', 'ordered_clips_zip', 'title_poster_png'],
  }),
  music_video: Object.freeze({
    medium: 'music_video',
    skillId: 'storyhouse/music-video-performance',
    shotKind: 'clip',
    aspectRatio: '16:9',
    allowedAspectRatios: ['16:9', '9:16'],
    imageModel: 'nano_banana_2_1',
    imageResolution: '4K',
    videoModel: 'seedance_2_5',
    requiresPrevisVideo: true,
    requiresBlockingStill: false,
    requiresActorFreeLocationGrid: true,
    requiresHumanQualityGate: true,
    mutedClips: true,
    requiresVocalsDeclaration: true,
    decouplingInstruction: VIDEO_PERFORMANCE_DECOUPLING_PROMPT,
    audioMasterInstruction: AUDIO_MASTER_TIMING_PROMPT,
    continuityInstruction: CONTINUITY_CONTINUE_PROMPT,
    sevenPartShotOrder: [...SEVEN_PART_SHOT_SECTIONS],
    emphasis: ['theme_and_symbolism', 'musical_cuts', 'muted_clips_on_audio_master', 'vocals_mode_and_facing'],
    skipped: ['native_clip_speech_on_master'],
    deliverables: ['stitched_music_video_mp4', 'ordered_muted_clips_zip'],
  }),
  storyboard: Object.freeze({
    medium: 'storyboard',
    skillId: 'storyhouse/storyboard-composition',
    shotKind: 'frame',
    aspectRatio: '16:9',
    imageModel: 'nano_banana_2_1',
    imageResolution: '4K',
    videoModel: null,
    requiresPrevisVideo: false,
    requiresBlockingStill: true,
    requiresActorFreeLocationGrid: true,
    requiresHumanQualityGate: false,
    decouplingInstruction: STORYBOARD_FRAME_DECOUPLING_PROMPT,
    continuityInstruction: CONTINUITY_CONTINUE_PROMPT,
    sevenPartShotOrder: [...SEVEN_PART_SHOT_SECTIONS],
    emphasis: ['key_story_moments', 'exact_blocking_still_match', 'camera_framing', 'performance_in_still'],
    skipped: ['previs_video_deliverable', 'clips_and_native_audio', 'comic_panels_and_balloons'],
    deliverables: ['storyboard_pdf', 'ordered_frames_zip'],
  }),
  comic_book: Object.freeze({
    medium: 'comic_book',
    skillId: 'storyhouse/comic-composition',
    shotKind: 'page',
    aspectRatio: '2:3',
    imageModel: 'nano_banana_2_1',
    imageResolution: '4K',
    videoModel: null,
    requiresPrevisVideo: false,
    requiresBlockingStill: false,
    requiresActorFreeLocationGrid: true,
    requiresHumanQualityGate: false,
    decouplingInstruction: COMIC_PAGE_PRESET_PROMPT,
    continuityInstruction: CONTINUITY_CONTINUE_PROMPT,
    sevenPartShotOrder: [...SEVEN_PART_SHOT_SECTIONS],
    emphasis: ['verbatim_dialogue_balloons', 'narration_captions', 'sfx_lettering', 'performance', 'movement_blocking_text'],
    skipped: ['stand_ins', 'motion', 'previs_videos', 'blocking_stills', 'clips_and_native_audio'],
    deliverables: ['comic_book_pdf', 'ordered_pages_zip', 'animated_voiced_flipbook_mp4'],
  }),
});

export function normalizeMediumKey(medium) {
  const raw = String(medium ?? '').trim().toLowerCase();
  const mapped = MEDIUM_ALIASES[raw];
  if (!mapped || !MEDIUM_PLAYBOOKS[mapped]) {
    throw new Error(`Unsupported medium "${medium}"; expected film_cut | trailer | music_video | storyboard | comic_book`);
  }
  return mapped;
}

export function getMediumPlaybook(medium) {
  const key = normalizeMediumKey(medium);
  return MEDIUM_PLAYBOOKS[key];
}

export function listMediumPlaybooks() {
  return Object.values(MEDIUM_PLAYBOOKS);
}

export function getEngineMadeCardTemplates(catalogPath = DEFAULT_CATALOG_PATH) {
  let catalogTemplates = null;
  try {
    const raw = JSON.parse(fs.readFileSync(catalogPath, 'utf8'));
    if (raw && raw.engineMadeCardTemplates && typeof raw.engineMadeCardTemplates === 'object') {
      catalogTemplates = raw.engineMadeCardTemplates;
    }
  } catch {
    // Fall back cleanly to built-in templates when custom catalog path omits them
  }
  return catalogTemplates || ENGINE_MADE_CARD_TEMPLATES;
}

function toSlug(value, fallback = 'item') {
  const s = String(value ?? '').trim().toLowerCase().replace(/^@/, '').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return s || fallback;
}

/**
 * Synthesizes deterministic Engine-Made Starter Cards for a project and medium,
 * covering Style sheet, Generation settings, Identity, Character sheets, Prop references,
 * State reference outlines (baseline + progression intervals), Location references,
 * Virtual sets, and Clip/Page shots.
 *
 * @param {{
 *   projectId?: string,
 *   medium?: string,
 *   entities?: Array<{ name: string, kind?: 'character' | 'creature' | 'prop' | 'location' }>,
 *   locations?: Array<string | { name: string }>,
 *   props?: Array<string | { name: string }>,
 *   states?: Array<{ owner: string, name: string, beats?: string, entered_by?: string, wear?: string[] }>,
 *   scenes?: Array<string | { name: string }>,
 *   shots?: Array<{ name: string, scene?: string, continuity?: string, continues_from?: string }>,
 *   styleSheetName?: string,
 * }} [params]
 */
export function buildEngineMadeStarterCards(params = {}) {
  const medium = normalizeMediumKey(params.medium ?? 'film_cut');
  const playbook = MEDIUM_PLAYBOOKS[medium];
  const cards = [];

  const styleSheetName = toSlug(params.styleSheetName || `${medium}_style_sheet`);
  cards.push({
    card: 'style_sheet',
    name: styleSheetName,
    medium,
    source: 'generated',
    notes: [],
    exclusions: [],
  });

  cards.push({
    card: 'generation_settings',
    name: `${medium}_generation_settings`,
    medium,
    image_model: playbook.imageModel,
    image_resolution: playbook.imageResolution,
    video_model: playbook.videoModel,
    tts_model: 'text2speech_v2',
    aspect_ratio: playbook.aspectRatio,
    video_quality: null,
  });

  const entities = Array.isArray(params.entities) ? params.entities : [];
  const locations = [
    ...entities.filter((e) => e?.kind === 'location'),
    ...(Array.isArray(params.locations) ? params.locations.map((l) => (typeof l === 'string' ? { name: l, kind: 'location' } : { ...l, kind: 'location' })) : []),
  ];
  const props = [
    ...entities.filter((e) => e?.kind === 'prop'),
    ...(Array.isArray(params.props) ? params.props.map((p) => (typeof p === 'string' ? { name: p, kind: 'prop' } : { ...p, kind: 'prop' })) : []),
  ];
  const characters = entities.filter((e) => !e?.kind || e.kind === 'character' || e.kind === 'creature');

  for (const char of characters) {
    const slug = toSlug(char.name, 'character');
    cards.push({
      card: 'identity',
      name: `${slug}_identity`,
      owner: `@${slug}`,
      source: 'generated',
      notes: [],
      exclusions: [],
    });
    cards.push({
      card: 'character_sheet',
      name: `${slug}_sheet`,
      owner: `@${slug}`,
      identity: `@${slug}_identity`,
      notes: [],
      exclusions: [],
    });
    // Baseline state outline before any progression change
    cards.push({
      card: 'state_reference',
      name: `${slug}_baseline_ref`,
      owner: `@${slug}`,
      state: `@${slug}_baseline`,
      character_sheet: `@${slug}_sheet`,
      source: 'generated',
      notes: [],
      exclusions: [],
    });
  }

  for (const prop of props) {
    const slug = toSlug(prop.name, 'prop');
    cards.push({
      card: 'identity',
      name: `${slug}_identity`,
      owner: `@${slug}`,
      source: 'generated',
      notes: [],
      exclusions: [],
    });
    cards.push({
      card: 'prop_reference',
      name: `${slug}_baseline_ref`,
      owner: `@${slug}`,
      state: `@${slug}_baseline`,
      identity: `@${slug}_identity`,
      source: 'generated',
      notes: [],
      exclusions: [],
    });
  }

  const states = Array.isArray(params.states) ? params.states : [];
  for (const st of states) {
    const ownerSlug = toSlug(st.owner, 'entity');
    const stateSlug = toSlug(st.name, 'altered');
    const isProp = props.some((p) => toSlug(p.name) === ownerSlug);
    if (isProp) {
      cards.push({
        card: 'prop_reference',
        name: `${stateSlug}_ref`,
        owner: `@${ownerSlug}`,
        state: `@${stateSlug}`,
        identity: `@${ownerSlug}_identity`,
        source: 'generated',
        notes: [],
        exclusions: [],
      });
    } else {
      cards.push({
        card: 'state_reference',
        name: `${stateSlug}_ref`,
        owner: `@${ownerSlug}`,
        state: `@${stateSlug}`,
        character_sheet: `@${ownerSlug}_sheet`,
        source: 'generated',
        notes: [],
        exclusions: [],
      });
    }
  }

  const shots = Array.isArray(params.shots) ? params.shots : [];
  const shotLinks = shots.map((s) => `@${toSlug(s.name, 'shot')}`);

  for (const loc of locations) {
    const slug = toSlug(loc.name, 'location');
    cards.push({
      card: 'identity',
      name: `${slug}_identity`,
      owner: `@${slug}`,
      source: 'generated',
      notes: [],
      exclusions: [],
    });
    cards.push({
      card: 'location_reference',
      name: `${slug}_ref`,
      owner: `@${slug}`,
      identity: `@${slug}_identity`,
      shots: shotLinks,
      notes: [],
      exclusions: [],
    });
  }

  const scenes = Array.isArray(params.scenes) && params.scenes.length > 0
    ? params.scenes
    : [{ name: 'scene_01' }];
  for (const scn of scenes) {
    const slug = toSlug(typeof scn === 'string' ? scn : scn.name, 'scene');
    cards.push({
      card: 'virtual_set',
      name: `${slug}_virtual_set`,
      scene: `@${slug}`,
      pipeline_stages: ['world', 'places', 'dressing', 'stand_ins', 'motion', 'cameras', 'hydrate'],
    });
  }

  const mediaCardType = playbook.shotKind === 'clip' ? 'clip' : 'page';
  for (const shot of shots) {
    const slug = toSlug(shot.name, 'shot');
    cards.push({
      card: mediaCardType,
      name: `${slug}_${mediaCardType}`,
      shot: `@${slug}`,
      model: playbook.shotKind === 'clip' ? playbook.videoModel : playbook.imageModel,
      notes: [],
      exclusions: [],
    });
  }

  return {
    projectId: params.projectId ?? null,
    medium,
    playbook,
    cards,
  };
}
