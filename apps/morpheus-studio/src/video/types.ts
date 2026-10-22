export type Track = { id: string; kind: 'video' | 'audio'; name: string; muted: boolean };
export type Clip = { id: string; trackId: string; kind: 'image' | 'video' | 'audio'; path: string; name: string; start: number; trim: number; duration: number; volume: number; src?: string };
export type Timeline = { version: number; revision: number; fps: number; width: number; height: number; tracks: Track[]; clips: Clip[] };
export const durationOf = (timeline: Timeline) => Math.max(1, ...timeline.clips.map(c => c.start + c.duration));
