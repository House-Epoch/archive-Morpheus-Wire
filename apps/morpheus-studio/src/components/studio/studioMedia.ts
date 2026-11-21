import type { SelectedItem, StudioMoment, StudioView } from '../../types';

/** One piece of media the creator can point the director at. */
export interface PointableMedia { item: SelectedItem; thumb: string | null; url: string | null }

/** Every pointable item in a project's studio view, by selection id. */
export function studioMedia(studio: StudioView | null | undefined): Map<string, PointableMedia> {
  const out = new Map<string, PointableMedia>();
  if (!studio) return out;
  const add = (item: SelectedItem, thumb: string | null, url: string | null = thumb) => out.set(item.id, { item, thumb, url });
  studio.cast.forEach((e) => add({ type: 'cast', id: e.id, name: e.name }, e.imageUrl));
  studio.locations.forEach((e) => add({ type: 'location', id: e.id, name: e.name }, e.imageUrl, e.tourUrl || e.imageUrl));
  studio.props.forEach((e) => add({ type: 'prop', id: e.id, name: e.name }, e.imageUrl));
  studio.boards?.forEach((b) => add({ type: 'storyboard', id: `board:${b.id}`, name: `Board ${b.index}` }, b.imageUrl));
  studio.moments.forEach((m) => {
    if (m.frameUrl) add({ type: 'storyboard', id: `frame:${m.id}`, name: `Frame ${m.seq}` }, m.frameUrl);
    if (m.clipUrl) add({ type: 'frame', id: `clip:${m.id}`, name: `Clip ${m.seq}` }, m.frameUrl, m.clipUrl);
  });
  return out;
}

/** The moments that make the film: the director's cut, or every moment when there is none. */
export function timelineMoments(studio: StudioView): StudioMoment[] {
  const cut = studio.moments.filter((m) => m.inCut);
  return cut.length ? cut : studio.moments;
}

/** Seconds each moment occupies: its clip's length, else its share of the agreed running time. */
export function momentSeconds(studio: StudioView, moments: StudioMoment[]): number[] {
  const fallback = studio.brief.durationSec && moments.length ? studio.brief.durationSec / moments.length : 5;
  return moments.map((m) => m.clipSec ?? fallback);
}

export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** Which finished stage a chat activity line reports, if it made media worth showing. */
export type ResultKind = 'style' | 'world' | 'frames' | 'clips' | 'film';

export function resultKind(content: string): ResultKind | null {
  if (content.startsWith('Style moodboard finished')) return 'style';
  if (content.startsWith('Reference plates finished') || content.startsWith('Cast & location images finished')) return 'world';
  if (content.startsWith('Director Boards finished') || content.startsWith('Storyboard frames finished')) return 'frames';
  if (content.startsWith('Video finished')) return 'clips';
  if (content.startsWith('Final cut finished')) return 'film';
  return null;
}
