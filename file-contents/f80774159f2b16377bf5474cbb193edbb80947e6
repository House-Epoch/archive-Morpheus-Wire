// Cast "Looks" for the detail panel: built from a cast node's props.identities (Story Atom castIdentities).
// Plain words only: names, ages, differences, time point numbers and identity sheet/icon thumbnails. No ids.
import { esc, type NodeMedia } from './types.ts';

export interface CastLook { differences?: string | null; time_points?: string[]; confirmed?: boolean }
export interface CastIdentity {
  name?: string | null; age?: string | number | null; is_base?: boolean;
  sheet_media_id?: string | null; icon_media_id?: string | null; states?: CastLook[];
}

export function castLooksHtml(identities: unknown, media: NodeMedia[] = [], tpNumber: (id: string) => number | null = () => null): string {
  if (!Array.isArray(identities) || !identities.length) return '';
  const thumb = (mediaId: string | null | undefined, label: string) => {
    const m = mediaId && media.find(x => x.media_id === mediaId && x.thumbnail_url);
    return m ? `<figure class="min-w-0 rounded-lg border border-ink-700 bg-ink-900/60 p-1"><img src="${esc(m.thumbnail_url)}" alt="${esc(label)}" loading="lazy" class="h-20 w-full rounded-md object-contain"><figcaption class="mt-1 truncate px-1 text-[10px] text-ink-300">${esc(label)}</figcaption></figure>` : '';
  };
  const rows = (identities as CastIdentity[]).map(idn => {
    const states = Array.isArray(idn.states) ? idn.states : [];
    const age = idn.age == null || idn.age === '' ? '' : ` <span class="text-ink-400">· age ${esc(idn.age)}</span>`;
    const base = idn.is_base ? ' <span class="rounded bg-ink-800 px-1 text-[9px] uppercase tracking-wider text-ink-300">base</span>' : '';
    const lines = states.length ? states.map(s => {
      const pts = (Array.isArray(s.time_points) ? s.time_points : []).map(tpNumber).filter((n): n is number => n != null).sort((a, b) => a - b);
      return `<div class="flex gap-2 pl-2 text-[11px]"><span class="min-w-0 flex-1 break-words">${esc(s.differences || 'Look')}</span><span class="shrink-0 tabular-nums text-ink-400">${pts.length ? 'time point ' + pts.join(', ') : 'no time point'}</span><span class="shrink-0 ${s.confirmed ? 'text-focus' : 'text-ink-500'}">${s.confirmed ? 'confirmed' : 'suggested'}</span></div>`;
    }).join('') : '<div class="pl-2 text-[11px] text-ink-500">No looks yet</div>';
    const pics = thumb(idn.sheet_media_id, 'Sheet') + thumb(idn.icon_media_id, 'Icon');
    return `<div class="rounded-lg bg-ink-900 p-2"><div class="font-medium">${esc(idn.name || 'Unnamed')}${base}${age}</div>${pics ? `<div class="mt-2 grid grid-cols-2 gap-2">${pics}</div>` : ''}<div class="mt-2 space-y-1">${lines}</div></div>`;
  }).join('');
  return `<section class="mt-4 mb-4" aria-label="Looks"><div class="mb-2 text-[10px] font-bold uppercase tracking-[.18em] text-ink-300">Looks · ${identities.length}</div><div class="space-y-2">${rows}</div></section>`;
}

// The generic props list never prints identities, board media or ids.
export function hiddenProp(key: string, value: unknown): boolean {
  return key === 'identities' || /(^|_)(media|ids?)($|_)/i.test(key) || JSON.stringify(value ?? null).includes('media_id');
}
