// The studio's data: a local project on the shelf, and what its showcase shows.
// Built by the engine from the project's files (pipeline/studio_view.py).

export type ProjectScope = 'film' | 'short_story' | 'comic' | 'trailer' | 'music_video' | 'agnostic';

export type MediaStyle =
  | 'new_digital_anime' | 'live_retro_grain' | 'chiaroscuro_live' | 'chiaroscuro_3d' | 'chiaroscuro_anime'
  | 'black_ink_anime' | 'live_soft_light' | 'live_clear' | 'claymation' | '2d_animation' | 'western_comic';

/** The looks a project can have; each has style art the shelf falls back to without a cover. */
export const MEDIA_STYLES: { id: MediaStyle; name: string; thumbnailUrl: string }[] = [
  { id: 'new_digital_anime', name: 'New Digital Anime', thumbnailUrl: '/media-styles/new_digital_anime.jpg' },
  { id: 'live_retro_grain', name: 'Live Retro Grain', thumbnailUrl: '/media-styles/live_retro_grain.jpg' },
  { id: 'chiaroscuro_live', name: 'Chiaroscuro Live', thumbnailUrl: '/media-styles/chiaroscuro_live.jpg' },
  { id: 'chiaroscuro_3d', name: 'Chiaroscuro 3D', thumbnailUrl: '/media-styles/chiaroscuro_3d.jpg' },
  { id: 'chiaroscuro_anime', name: 'Chiaroscuro Anime', thumbnailUrl: '/media-styles/chiaroscuro_anime.jpg' },
  { id: 'black_ink_anime', name: 'Black Ink Anime', thumbnailUrl: '/media-styles/black_ink_anime.jpg' },
  { id: 'live_soft_light', name: 'Live Soft Light', thumbnailUrl: '/media-styles/live_soft_light.jpg' },
  { id: 'live_clear', name: 'Live Clear', thumbnailUrl: '/media-styles/live_clear.jpg' },
  { id: 'claymation', name: 'Claymation', thumbnailUrl: '/media-styles/claymation.jpg' },
  { id: '2d_animation', name: '2D Animation', thumbnailUrl: '/media-styles/2d_animation.jpg' },
  { id: 'western_comic', name: 'Western Comic', thumbnailUrl: '/media-styles/western_comic.jpg' },
];

/** In production until the final cut exists. */
export type ProjectStatus = 'in_production' | 'complete';

export interface Project {
  id: string;
  name: string;
  description: string;
  status: ProjectStatus;
  /** 0–100: story, references, frames, clips, final cut. */
  progress: number;
  createdAt: Date;
  updatedAt: Date;
  lastOpenedAt?: Date | null;
  coverImageUrl?: string | null;
  mediaStyle?: MediaStyle | string | null;
  projectScope?: ProjectScope | string | null;
  /** The project's folder on this computer. */
  localPath?: string;
}

export interface StudioEntity {
  id: string; name: string; description: string; imageUrl: string | null; source: string | null; moments: number[]; tourUrl?: string | null;
  /** Ages and wardrobe states, prop modes, places inside a place. */
  variants?: { id: string; name: string; imageUrl: string | null }[];
}

/** One Director Board: a clip's full production spec, its six storyboard cells, and the clip it led. */
export interface StudioBoard {
  id: string; index: number; place: string; durationSec: number; moments: string[];
  imageUrl: string | null; clipUrl: string | null; clipSec: number | null;
  cells: { shot: string; moment: string; start: number; end: number; action: string; url: string | null }[];
}

export interface StudioMoment {
  id: string; seq: number; line: string; inCut: boolean; locationIds: string[]; castIds: string[];
  frameUrl: string | null; clipUrl: string | null; clipSec: number | null; dialogue: { speaker: string; text: string }[];
  /** The board this moment is on, and where it starts inside that board's clip. */
  boardId?: string | null; clipStart?: number;
}

/** One authored Story Atom graph node from waves 1 through 3.5 or live director chat. */
export interface StudioGraphNode {
  id: string; wave: string; type: string; title: string; authoredBy: string; scope: string | null;
  fields: Record<string, unknown>; body: string; imageUrl?: string | null;
}

export interface StudioGraphEdge {
  source: string;
  target: string;
  type: string;
}

export interface StoryProgress {
  running: boolean; status: string; error: string;
  waves: { wave: string; agents: { id: string; label: string; done: boolean }[] }[];
}

/** The project's cover art (pipeline/media/cover_art.py). No path: the shelf shows the stand-in. */
export interface StudioCover {
  path: string | null; url: string | null;
  source: 'upload' | 'chosen' | 'prompted' | 'director' | 'auto' | 'legacy' | null;
  model: string | null; route: 'base' | 'edit' | null; prompt: string; ingredients: string[]; createdAt: string | null;
  /** The earlier cover (under covers/) the current one is a copy of. */
  file: string | null;
  /** Earlier renders and uploads, newest first; any can be picked again. */
  history: { path: string; url: string | null }[];
  /** The plates a render from the story would use, and whether the style reference is ready. */
  available: { id: string; kind: string; name: string }[];
  styleReference: boolean;
}

export interface StudioView {
  brief: { name: string; scope: string | null; style: string | null; aspect: string | null; premise: string; synopsis?: string; notes?: string; logline: string; look: string; durationSec: number | null; coverUrl: string | null; moodboardUrl?: string | null; cover?: StudioCover | null };
  cast: StudioEntity[]; locations: StudioEntity[]; props: StudioEntity[];
  moments: StudioMoment[];
  authoredGraph?: StudioGraphNode[];
  authoredEdges?: StudioGraphEdge[];
  /** Story Atom's current run: each wave's agents as they finish. Null when there is no run. */
  storyProgress?: StoryProgress | null;
  boards?: StudioBoard[];
  audio: { id: string; kind?: string; name: string; url: string | null; durationSec?: number | null; offsetSec?: number }[];
  finalCut: { url: string | null; durationSec: number | null; name: string } | null;
  activity: { text: string; at: string; tone: 'good' | 'bad' }[];
  references: { file: string; kind: string; url: string }[];
  comicPages: { id: string; number: number; imageUrl: string }[];
}

/** What `cli workspace` returns for one project. */
export interface WorkspaceSnapshot {
  project: Omit<Project, 'createdAt' | 'updatedAt' | 'lastOpenedAt'> & { createdAt: string; updatedAt: string; lastOpenedAt?: string | null };
  studio: StudioView;
}

/** Media the creator shift-clicked to point the director at. */
export interface SelectedItem {
  type: 'cast' | 'location' | 'prop' | 'storyboard' | 'frame';
  id: string;
  name: string;
}
