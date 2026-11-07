// The details panel the navigator draws (the slide-out), from the owner's redesign (Nik 2026-10-28; Cloud Studio 7f57986 and
// design pass 1, 5a5f4ba). Top to bottom: picture (the identity reference leads), identity (name, other names, connections, time
// points), media by priority, time points (their picture, else their label; each opens that time point), dialogue per time point as
// script blocks; then where each name appears with its script text, areas, disguises, looks, details and links that open another
// node. Client words only: no ids, no build notes. Identity groups and script text come from the host (identityOf, sourceLines);
// without them the panel still shows everything the graph itself holds.
// Pure markup: the navigator owns the state, the host calls and the clicks (data-node, data-mwp-act, data-rename-*, data-merge-act,
// data-unmerge-act).
import { esc, typeHue, type NodeMedia } from './types.ts';
import { castLooksHtml, hiddenProp, type CastIdentity } from './looks.ts';
import { isCast, type PanelIdentity } from './identities.ts';

const TP = 'TIME_POINT';
const KINDS: Record<string, string> = { CAST: 'Character', CHARACTER: 'Character', LOCATION: 'Location', PROP: 'Prop', TIME_OF_DAY: 'Time of day', DIALOGUE: 'Dialogue', ACTION: 'Action', WARDROBE: 'Wardrobe', INFORMATION: 'Information' };
const PLURAL: Record<string, string> = { Character: 'Characters', Location: 'Locations', Prop: 'Props', Action: 'Actions', Event: 'Events', Arc: 'Arcs', Motif: 'Motifs', Goal: 'Goals' };
/** How many of each list show before "Show all". */
export const LIMITS = { tiles: 6, scripts: 3, links: 12, chips: 16, source: 3, media: 6 } as const;
// Props that are build notes, ids, media or links already shown elsewhere.
const QUIET = /^(notes?|unresolved|source_span|confidence|binding.*|evidence|provenance|version|stale|cast|props|location|action|dialogue|time_of_day|also known as|identities|parent)$/i;
const ID_LIKE = /^[a-z][a-z0-9]*(_[a-z0-9]+)+$/;
const LEGEND = '<span class="mwp-legend"><i></i>In view</span>';

/** The slice of a navigator node the panel reads. */
export interface PanelNode {
  id: string; type: string; label: string; props?: Record<string, unknown>;
  timeIndex?: number; thumbnail_url?: string; media?: NodeMedia[]; sdeg?: number;
}
/** One link of a node, seen from that node: the other end, the link's kind, and whether it points away from the node. */
export interface PanelLink { id: string; kind: string; out: boolean }
/** The host's script text per time point (NavigatorOptions.sourceLines), as the navigator has fetched it so far. */
export interface ScriptSource {
  /** The time point's text ('' when the host has none), or undefined until it is fetched. */
  text(tp: string): string | undefined;
  waiting(tp: string): boolean;
  /** The fetch for this time point failed (it is not asked again until its script is hidden and shown again). */
  failed(tp: string): boolean;
  /** Ask the host for these time points; the answer re-renders the panel. */
  want(tps: string[]): void;
}
/** What the panel can see of the navigator. */
export interface PanelView {
  node(id: string): PanelNode | undefined;
  /** Every node linked to this one. */
  neighbours(id: string): string[];
  /** The linked nodes in the current time scope. */
  scoped(id: string): string[];
  links(id: string): PanelLink[];
  inView(tp: PanelNode): boolean;
  identity: PanelIdentity | null;
  /** The "Show all" and "Show script" toggles open on this node. */
  open: ReadonlySet<string>;
  /** Null when the host gives no script text. */
  script: ScriptSource | null;
}
/** The rename pencil (null: no rename here) and its form. */
export interface RenameState { editing: boolean; busy: boolean; error: string }
/** The interactive pieces the navigator renders into the panel. */
export interface PanelParts {
  rename: RenameState | null;
  /** The merge confirm (identities.ts mergeConfirmHtml), or ''. */
  confirm: string;
  /** The Identities list with Unlink (identities.ts identitiesHtml), or ''. */
  identities: string;
  /** A save is in flight: the close button waits, like Escape. */
  locked: boolean;
}

export const isNote = (n: PanelNode | undefined) => /(^|\.)(note|notes|tp_?note|time_?point_?note|explore_note)$/i.test(n?.type || '') || /^time_?point_?\d+\s+notes?$/i.test(String(n?.label ?? '').trim());
const isDialogue = (t: string) => /(^|\.)dialogue$/i.test(t || '');
const isPlace = (t: string) => /(^|\.)(location|place|setting)$/i.test(t || '');

export function kindOf(type: string) {
  if (type === TP) return 'Time point';
  const t = String(type || '').replace(/^L[1-6]\./, '');
  const k = KINDS[t.toUpperCase()];
  if (k) return k;
  const w = (t.split('.').pop() || t).replace(/_/g, ' ').toLowerCase();
  return w.charAt(0).toUpperCase() + w.slice(1);
}
const plural = (kind: string, n: number) => (n === 1 ? kind : PLURAL[kind] ?? kind);
export const initials = (label: string) => String(label || '?').replace(/\([^)]*\)/g, ' ').split(/[\s/-]+/).filter(w => /[\p{L}\p{N}]/u.test(w)).slice(0, 2)
  .map(w => w.match(/[\p{L}\p{N}]/u)![0].toUpperCase()).join('') || '?';
const thumbOf = (n: PanelNode) => n.thumbnail_url || n.media?.find(m => m.thumbnail_url)?.thumbnail_url || '';
const tpNo = (n: PanelNode | undefined) => (n?.timeIndex ?? 0) + 1;
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
/** A label that is only an id ("time_point_0041") is never shown: empty for a time point, the kind otherwise. */
export const nameOf = (n: PanelNode | undefined) => {
  const l = String(n?.label ?? '').trim();
  return !l || l === n?.id || ID_LIKE.test(l) ? (n?.type === TP ? '' : kindOf(n?.type ?? '')) : l;
};
const byTime = (a: PanelNode, b: PanelNode) => (a.timeIndex ?? 0) - (b.timeIndex ?? 0);
const timepointsOf = (v: PanelView, ids: string[]) => ids.map(id => v.node(id)).filter((n): n is PanelNode => !!n && n.type === TP).sort(byTime);

/** Other names worth reading: never a fragment of the main name, never the same name twice, at most three (then "+N more"). */
export function cleanAliases(main: string, names: unknown[]): string[] {
  const words = (x: unknown) => ' ' + String(x ?? '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim() + ' ';
  const own = words(main), seen = new Set<string>();
  const clean = names.map(a => String(a).trim()).filter(a => { const k = words(a); if (!k.trim() || own.includes(k) || seen.has(k)) return false; seen.add(k); return true; });
  return clean.slice(0, 3).concat(clean.length > 3 ? [`+${clean.length - 3} more`] : []);
}

/** Media in priority order: identity references (base look first), profile references, then the rest. */
export function rankMedia(e: PanelNode): (NodeMedia & { reference: boolean })[] {
  const media = (e.media ?? []).filter(m => m && m.thumbnail_url);
  const ids = (Array.isArray(e.props?.identities) ? e.props!.identities : []) as CastIdentity[];
  const refs = [...ids.filter(i => i?.is_base), ...ids.filter(i => !i?.is_base)].flatMap(i => [i?.sheet_media_id, i?.icon_media_id]).filter((x): x is string => !!x);
  const rank = (m: NodeMedia) => { const r = refs.indexOf(m.media_id); return r >= 0 ? r : m.section === 'profile' ? refs.length : refs.length + 1; };
  return media.map((m, i) => [m, rank(m), i] as const).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(([m, r]) => ({ ...m, reference: r <= refs.length }));
}

function section(title: string, n: number | null, body: string, label = title, extra = '') {
  return `<section class="mwp-sec" aria-label="${esc(label)}"><h4 class="mwp-h">${esc(title)}${n == null ? '' : `<span class="mwp-n">${n}</span>`}${extra}</h4>${body}</section>`;
}
/** "Show all N" while the list is cut; "Show less" once it is open. `limit` is the cut size. */
const more = (key: string, open: boolean, total: number, limit: number, word = 'Show all') =>
  total > limit ? `<button type="button" class="mwp-more" data-mwp-act="toggle" data-key="${esc(key)}">${open ? 'Show less' : `${word} ${total}`}</button>` : '';

// ── dialogue ────────────────────────────────────────────────────────────────────────────────────────────────────────

export interface ScriptLine { n: number; who: string; text: string; mine?: boolean }
/** "55. EVAN (V.O.) I'd never seen…" → { n: 55, who: "EVAN (V.O.)", text }. The time point's own lines settle the cut. */
export function splitLine(label: string, known: string[]): ScriptLine {
  const m = String(label || '').match(/^(\d+)\.\s*(.*)$/s), n = m ? Number(m[1]) : Infinity, rest = (m ? m[2] : String(label || '')).trim();
  for (const t of known) {
    const head = t.trim().slice(0, 24), at = head ? rest.indexOf(head) : -1;
    if (at > 0) return { n, who: rest.slice(0, at).trim(), text: t.trim() };
  }
  const w = rest.match(/^((?:[A-Z][A-Z0-9'’.\-]*|\([^)]*\))(?:\s+(?:[A-Z][A-Z0-9'’.\-]+|\([^)]*\)))*)\s+(\S.*)$/s);
  return w ? { n, who: w[1], text: w[2] } : { n, who: '', text: rest };
}
/** The lines of one time point, in script order, each with its speaker and whether the open node (`self`) said it. */
export function linesOf(v: PanelView, tp: PanelNode, self: string | null = null): ScriptLine[] {
  const raw = tp.props?.dialogue;
  const known = (Array.isArray(raw) ? raw : typeof raw === 'string' && raw ? [raw] : [])
    .map(x => (x && typeof x === 'object' ? String((x as { text?: unknown; line?: unknown }).text ?? (x as { line?: unknown }).line ?? '') : String(x ?? '')));
  const nodes = v.links(tp.id).filter(l => l.kind === 'time_point').map(l => v.node(l.id)).filter((d): d is PanelNode => !!d && isDialogue(d.type));
  if (nodes.length) {
    return nodes.map(d => {
      const line = splitLine(d.label, known), by = v.links(d.id).filter(l => l.kind === 'spoken_by' && l.out).map(l => l.id);
      return { ...line, who: line.who || nameOf(v.node(by[0])).toUpperCase(), mine: !!self && by.includes(self) };
    }).filter(l => l.text).sort((a, b) => (a.n - b.n) || 0);
  }
  return known.filter(t => t.trim()).map(text => ({ n: Infinity, who: '', text, mine: false }));
}
function scriptBlock(v: PanelView, tp: PanelNode, self: string | null) {
  const lines = linesOf(v, tp, self);
  if (!lines.length) return '';
  return `<article class="mwp-script">
    <button type="button" class="mwp-script-tp${v.inView(tp) ? ' is-inview' : ''}" data-node="${esc(tp.id)}">Time point ${tpNo(tp)}</button>
    ${lines.map(l => `<div class="mwp-line${l.mine ? ' is-self' : ''}">${l.who ? `<span class="mwp-who">${esc(l.who)}</span>` : ''}<p>${esc(l.text)}</p></div>`).join('')}
  </article>`;
}
/** The time points whose dialogue belongs on this node's panel: what a character says, else every spoken time point it touches. */
function spokenTps(v: PanelView, e: PanelNode, tps: PanelNode[]) {
  if (e.type === TP) return linesOf(v, e).length ? [e] : [];
  if (isCast(e.type)) {
    const out = new Map<string, PanelNode>();
    for (const l of v.links(e.id)) {
      if (l.kind !== 'spoken_by' || l.out) continue;
      for (const t of v.links(l.id)) {
        const n = t.kind === 'time_point' ? v.node(t.id) : undefined;
        if (n && n.type === TP) out.set(n.id, n);
      }
    }
    if (out.size) return [...out.values()].sort(byTime);
  }
  return tps.filter(t => linesOf(v, t).length);
}

// ── script text, names, areas, disguises ───────────────────────────────────────────────────────────────────────────────

function chips(v: PanelView, ids: string[], key: string) {
  const tps = timepointsOf(v, ids), open = v.open.has(key), list = open ? tps : tps.slice(0, LIMITS.chips);
  return `<div class="mwp-chips">${list.map(t => `<button type="button" class="mwp-chip${v.inView(t) ? ' is-inview' : ''}" data-node="${esc(t.id)}" aria-label="Time point ${tpNo(t)}">${tpNo(t)}</button>`).join('')}${more(key, open, tps.length, LIMITS.chips, 'All')}</div>`;
}
/** Slices are cut at a fixed word count: an ellipsis marks a cut start or end. */
export function passage(parts: string[]) {
  const t = parts.map(x => x.trim()).filter(Boolean).join(' ');
  return (/^[A-Z"'“‘(\d]/.test(t) ? '' : '…') + t + (/[.!?"'”’):]$/.test(t) ? '' : '…');
}
/** The verbatim source behind one name: consecutive time points read as one passage. */
function sourceText(v: PanelView, key: string, ids: string[]) {
  const tps = timepointsOf(v, ids), src = v.script;
  if (!tps.length || !src) return '';
  const sk = 'src:' + key, ak = 'srcall:' + key, open = v.open.has(sk);
  const toggle = `<button type="button" class="mwp-src-toggle" data-mwp-act="toggle" data-key="${esc(sk)}" aria-expanded="${open}">${open ? 'Hide script' : 'Show script'}</button>`;
  if (!open) return toggle;
  const list = v.open.has(ak) ? tps : tps.slice(0, LIMITS.source);
  src.want(list.map(t => t.id).filter(id => src.text(id) === undefined && !src.waiting(id) && !src.failed(id)));
  const groups: PanelNode[][] = [];
  for (const t of list.filter(t => src.text(t.id))) {
    const last = groups[groups.length - 1];
    if (last && t.timeIndex === (last[last.length - 1].timeIndex ?? 0) + 1) last.push(t); else groups.push([t]);
  }
  const waiting = list.some(t => src.waiting(t.id) || (src.text(t.id) === undefined && !src.failed(t.id)));
  const body = groups.length
    ? `<ul class="mwp-src">${groups.map(g => `<li><button type="button" class="mwp-src-tp" data-node="${esc(g[0].id)}">${g.length > 1 ? `${tpNo(g[0])}–${tpNo(g[g.length - 1])}` : tpNo(g[0])}</button>${esc(passage(g.map(t => src.text(t.id) ?? '')))}</li>`).join('')}</ul>`
    : waiting ? '<p class="mwp-quiet" role="status">Loading…</p>' : list.some(t => src.failed(t.id)) ? '<p class="mwp-quiet" role="alert">The script could not be loaded.</p>' : '<p class="mwp-quiet">No script text.</p>';
  return toggle + body + more(ak, v.open.has(ak), tps.length, LIMITS.source);
}
function nameRow(v: PanelView, key: string, label: string, ids: string[], showLabel: boolean) {
  return `<div class="mwp-name">${showLabel ? `<div class="mwp-name-head"><strong>${esc(label)}</strong></div>` : ''}<p class="mwp-cap">Appears in</p>${chips(v, ids, 'chips:' + key)}${sourceText(v, key, ids)}</div>`;
}
const nodeButton = (v: PanelView, id: string) => {
  const n = v.node(id);
  return n ? `<button type="button" class="mwp-link" data-node="${esc(n.id)}">${esc(nameOf(n))}</button>` : '';
};

/** Short plain props (never notes, ids, media or links shown elsewhere). */
function details(e: PanelNode) {
  const out: string[] = [];
  for (const [k, val] of Object.entries(e.props ?? {})) {
    if (val == null || val === '' || k.startsWith('_') || QUIET.test(k) || hiddenProp(k, val)) continue;
    const vals = (Array.isArray(val) ? val : [val]).filter(x => ['string', 'number', 'boolean'].includes(typeof x)).map(String).filter(x => x && !ID_LIKE.test(x));
    const text = vals.join(', ');
    if (!text || text.length > 240) continue;
    out.push(`<div class="mwp-kv"><dt>${esc(k.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase()))}</dt><dd>${esc(text)}</dd></div>`);
  }
  return out.length ? section('Details', null, `<dl class="mwp-dl">${out.join('')}</dl>`) : '';
}

// ── a person's folded sections: Inner life, Narrator, Perspective (fields on the character node) ───────────────────────────

/** "Time points 3–9 (5)" from the entry's time point ids; '' when none of them is in the graph. */
function spanOf(v: PanelView, raw: unknown): string {
  const nos = (Array.isArray(raw) ? raw : []).map(id => v.node(String(id))).filter((n): n is PanelNode => !!n && n.type === TP).map(tpNo).sort((a, b) => a - b);
  if (!nos.length) return '';
  return `Time point${nos.length === 1 ? ' ' + nos[0] : 's ' + nos[0] + '–' + nos[nos.length - 1] + ' (' + nos.length + ')'}`;
}
const entriesOf = (val: unknown): Record<string, unknown>[] => (Array.isArray(val) ? val : []).filter((x): x is Record<string, unknown> => !!x && typeof x === 'object');
const textOf = (x: unknown) => (typeof x === 'string' ? x.trim() : '');
function foldedHtml(v: PanelView, e: PanelNode): string {
  const block = (rows: [string, string][], span: string) => {
    const kv = rows.filter(([, t]) => t).map(([k, t]) => `<div class="mwp-kv"><dt>${esc(k)}</dt><dd>${esc(t)}</dd></div>`).join('');
    return kv || span ? `<dl class="mwp-dl">${kv}</dl>${span ? `<p class="mwp-quiet">${esc(span)}</p>` : ''}` : '';
  };
  const one = (title: string, key: string, rows: (x: Record<string, unknown>) => [string, string][]) => {
    const list = entriesOf(e.props?.[key]).map(x => block(rows(x), spanOf(v, x.time_points))).filter(Boolean);
    return list.length ? section(title, list.length > 1 ? list.length : null, list.join('')) : '';
  };
  return one('Inner life', 'interior', x => [['Backstory', textOf(x.backstory)], ['Hides', textOf(x.hides)], ['Believes', textOf(x.believes)], ['Fears', textOf(x.fears)]])
    + one('Narrator', 'narrator', x => [['Mode', textOf(x.mode)]])
    + one('Perspective', 'perspective', x => [['How', textOf(x.how)]]);
}

// ── the name, with the rename pencil ────────────────────────────────────────────────────────────────────────────────────

function titleHtml(e: PanelNode, name: string, rename: RenameState | null) {
  const title = name ? `<h3 class="mwp-title${name.length > 64 ? ' is-long' : ''}">${esc(name)}</h3>` : '';
  if (!rename) return title;
  if (!rename.editing) {
    return `<div class="mwp-title-row">${title || '<span></span>'}<button type="button" data-rename-act="edit" aria-label="Rename ${esc(e.label)}" title="Rename" class="mwp-icon-btn"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg></button></div>`;
  }
  const off = rename.busy ? ' disabled' : '';
  return `<form data-rename-form class="mwp-rename" novalidate>
      <input data-rename-input aria-label="New name" maxlength="120" value="${esc(e.label)}"${rename.busy ? ' readonly' : ''} class="mwp-input">
      <div class="mwp-actions">
        <button type="submit" data-rename-act="save"${off} class="mwp-btn is-primary">${rename.busy ? 'Saving…' : 'Save'}</button>
        <button type="button" data-rename-act="cancel"${off} class="mwp-btn">Cancel</button>
      </div>
      ${rename.error ? `<p role="alert" class="mwp-error">${esc(rename.error)}</p>` : ''}
    </form>`;
}

/** The provenance badge next to the kind: evidence (stated in the source) or inferred (a reading the model made). Empty when the node has none. */
const provenanceTag = (e: PanelNode): string => {
  const p = e.props?.provenance;
  return p === 'evidence' || p === 'inferred' ? ` <span class="mwp-tag" data-provenance="${p}">${p === 'evidence' ? 'Evidence' : 'Inferred'}</span>` : '';
};

/** The panel for one node. */
export function detailHtml(v: PanelView, e: PanelNode, parts: PanelParts): string {
  const isTp = e.type === TP, kind = kindOf(e.type), hue = isTp ? 200 : typeHue(e.type), name = nameOf(e);
  const around = v.neighbours(e.id).map(id => v.node(id)).filter((n): n is PanelNode => !!n && !isNote(n));
  const tps = around.filter(n => n.type === TP).sort(byTime);
  const connections = around.filter(n => n.type !== TP).length;
  const idn = v.identity, propAka = e.props?.['Also known as'];
  const akaAll: unknown[] = (idn?.names?.length ?? 0) > 1 ? idn!.names.filter(n => n.id !== e.id).map(n => n.label) : Array.isArray(propAka) ? propAka : propAka ? [String(propAka)] : [];
  const aka = cleanAliases(e.label, akaAll);

  // (1) picture: the identity reference leads; a monogram (or the time point's number) when there is none.
  const media = rankMedia(e), hero = media[0]?.thumbnail_url || e.thumbnail_url || '';
  const shape = isCast(e.type) ? ' is-cast' : isPlace(e.type) ? ' is-place' : '';
  const picture = hero
    ? `<figure class="mwp-hero${shape}"><img data-preview src="${esc(hero)}" alt="${esc(name || kind)} preview"></figure>`
    : `<div class="mwp-hero is-empty${isCast(e.type) ? ' is-cast' : ''}" aria-hidden="true"><span class="mwp-mono">${isTp ? tpNo(e) : esc(initials(e.label))}</span></div>`;
  // (2) identity: kind, name (with the rename pencil), other names, connections and time points
  const stat = (n: number, one: string, many: string) => `<div class="mwp-stat"><b>${n}</b><span>${n === 1 ? one : many}</span></div>`;
  const identity = `<header class="mwp-id">
      <p class="mwp-kind">${isTp ? 'Time point ' + tpNo(e) : esc(kind)}${provenanceTag(e)}</p>
      ${titleHtml(e, name, parts.rename)}
      ${aka.length ? `<p class="mwp-aka">Also known as ${esc(aka.join(' · '))}</p>` : ''}
      <div class="mwp-stats">${stat(connections, 'connection', 'connections')}${isTp ? '' : stat(tps.length, 'time point', 'time points')}</div>
    </header>`;
  // (3) media by priority (the picture above is not repeated). A person's outfits (pictures of another node, marked appearance)
  // get their own Outfits section (apart from Looks, the person's identities): one card per outfit, its first picture (the outfit icon), named, the whole card opening it.
  const rest = media.filter(m => m.thumbnail_url !== hero);
  const worn = isTp ? [] : rest.filter(m => m.section === 'appearance' && m.source_node && m.source_node !== e.id);
  const outfits = worn.filter((m, i) => worn.findIndex(o => o.source_node === m.source_node) === i);
  const lOpen = v.open.has('looks-worn'), lList = lOpen ? outfits : outfits.slice(0, LIMITS.media);
  const looksWorn = outfits.length ? section('Outfits', outfits.length, `<div class="mwp-media">${lList.map(m => { const name = m.label || 'Outfit'; return `<button type="button" class="mwp-look" data-node="${esc(m.source_node!)}" aria-label="Open ${esc(name)}">
      <img src="${esc(m.thumbnail_url)}" alt="" loading="lazy" data-media-id="${esc(m.media_id)}"><span><span class="mwp-look-name">${esc(name)}</span><span class="mwp-go" aria-hidden="true">›</span></span></button>`; }).join('')}</div>${more('looks-worn', lOpen, outfits.length, LIMITS.media)}`) : '';
  const gallery = (title: string, key: string, list: typeof rest) => {
    const open = v.open.has(key), shown = open ? list : list.slice(0, LIMITS.media);
    return list.length ? section(title, list.length, `<div class="mwp-media" data-media-gallery>${shown.map(m => `<figure>
      <img src="${esc(m.thumbnail_url)}" alt="${esc(m.label || m.role || '')}" loading="lazy" data-media-id="${esc(m.media_id)}">
      <figcaption>${m.reference ? '<span class="mwp-tag">Reference</span>' : ''}<span>${esc(m.label || m.role || '')}</span></figcaption>
      ${m.time_point && v.node(m.time_point) ? `<button type="button" class="mwp-link" data-node="${esc(m.time_point)}">Time point ${tpNo(v.node(m.time_point))}</button>` : ''}
    </figure>`).join('')}</div>${more(key, open, list.length, LIMITS.media)}`) : '';
  };
  const mediaHtml = gallery('Media', 'media', rest.filter(m => !worn.includes(m))) + looksWorn;
  // (4) time points: their picture, else their label; each opens that time point (the ones in view come first)
  const tOpen = v.open.has('tps'), tFrom = Math.max(0, Math.min(tps.length - LIMITS.tiles, tps.findIndex(t => v.inView(t))));
  const tList = tOpen ? tps : tps.slice(tFrom, tFrom + LIMITS.tiles);
  const tpHtml = !isTp && tps.length ? section('Time points', tps.length, `<div class="mwp-tiles">${tList.map(t => {
      const img = thumbOf(t), label = nameOf(t);
      return `<button type="button" class="mwp-tile${v.inView(t) ? ' is-inview' : ''}" data-node="${esc(t.id)}" aria-label="Time point ${tpNo(t)}">
        ${img ? `<img src="${esc(img)}" alt="" loading="lazy">` : `<span class="mwp-tile-n">${tpNo(t)}</span>`}<span class="mwp-tile-l${label ? '' : ' is-quiet'}">${img ? `<b>${tpNo(t)}</b> ` : ''}${esc(cap(label) || 'Time point ' + tpNo(t))}</span><span class="mwp-go" aria-hidden="true">›</span></button>`;
    }).join('')}</div>${more('tps', tOpen, tps.length, LIMITS.tiles)}`, 'Time points', tps.some(t => v.inView(t)) ? LEGEND : '') : '';
  // (5) dialogue per time point, starting at the first one in view
  let dlgHtml = '';
  const spoken = spokenTps(v, e, tps);
  if (spoken.length) {
    const dOpen = v.open.has('dlg'), from = Math.max(0, spoken.findIndex(t => v.inView(t)));
    const list = dOpen ? spoken : spoken.slice(from, from + LIMITS.scripts);
    dlgHtml = section('Dialogue', isTp ? null : spoken.length, list.map(t => scriptBlock(v, t, isCast(e.type) ? e.id : null)).join('') + more('dlg', dOpen, spoken.length, LIMITS.scripts));
  }
  const action = e.props?.action;
  const actionHtml = isTp && typeof action === 'string' && action && action !== name ? `<p class="mwp-action">${esc(action)}</p>` : '';
  // Where each name appears, with the script behind it.
  const nameList = idn?.names?.length ? idn.names : !isTp && tps.length ? [{ id: e.id, label: e.label, timepoints: tps.map(t => t.id) }] : [];
  const shown = nameList.filter(n => n.timepoints?.length);
  const namesHtml = shown.length ? section(shown.length > 1 ? 'Script by name' : 'Script', null, shown.map(n => nameRow(v, n.id, n.label, n.timepoints, shown.length > 1)).join(''), shown.length > 1 ? 'Where each name appears' : 'Script') : '';
  const areas = (idn?.areas ?? []).filter(a => a.timepoints?.length || a.members?.length || a.present?.length);
  const areasHtml = areas.length ? section('Areas', areas.length, areas.map(a => `<div class="mwp-area">
      ${nameRow(v, a.id, a.label, a.timepoints ?? [], true)}
      ${(a.members ?? []).filter(m => m.timepoints?.length).map(m => nameRow(v, m.id, m.label, m.timepoints, true)).join('')}
      ${(a.present ?? []).map(p => `<div class="mwp-name"><div class="mwp-name-head">${nodeButton(v, p.node)}</div>${chips(v, p.timepoints ?? [], 'here:' + a.id + p.node)}</div>`).join('')}
    </div>`).join('')) : '';
  const dis = idn?.disguises ?? [];
  const disHtml = dis.length ? section('Disguises', null, dis.map((d, i) => `<div class="mwp-name"><div class="mwp-name-head">${d.node === e.id ? `Disguise of ${nodeButton(v, d.of)}` : `In disguise as ${nodeButton(v, d.node)}`}</div>${chips(v, d.timepoints ?? [], 'dis:' + i)}</div>`).join('')) : '';
  const looks = castLooksHtml(e.props?.identities, e.media, id => { const t = v.node(id)?.timeIndex; return t == null ? null : t + 1; });
  // Links in view, by kind: each opens that node (dialogue already has its own section).
  const links = v.scoped(e.id).map(id => v.node(id)).filter((n): n is PanelNode => !!n && n.type !== TP && !isNote(n) && !isDialogue(n.type));
  const byKind = new Map<string, PanelNode[]>();
  for (const n of links.sort((a, b) => (b.sdeg ?? 0) - (a.sdeg ?? 0) || String(a.label).localeCompare(String(b.label)))) {
    const k = kindOf(n.type), list = byKind.get(k);
    if (list) list.push(n); else byKind.set(k, [n]);
  }
  const linksHtml = byKind.size ? section(isTp ? 'In this time point' : 'Connections in view', null, [...byKind].map(([k, list]) => {
    const key = 'lk:' + k, open = v.open.has(key), shownL = open ? list : list.slice(0, LIMITS.links);
    return `<div class="mwp-group"><p class="mwp-group-h" style="--mwp-dot:${typeHue(list[0].type)}">${esc(plural(k, list.length))}<span class="mwp-n">${list.length}</span></p>
      <div class="mwp-links">${shownL.map(n => `<button type="button" class="mwp-pill" data-node="${esc(n.id)}" title="${esc(nameOf(n))}">${esc(nameOf(n))}</button>`).join('')}${more(key, open, list.length, LIMITS.links)}</div></div>`;
  }).join(''), 'Links') : '';

  return `<div class="mwp" style="--mwp-hue:${hue}">
    <button type="button" class="mwp-close" data-mwp-act="close"${parts.locked ? ' disabled' : ''} aria-label="Close details" title="Close (Esc)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
    ${picture}${identity}${parts.confirm}${parts.identities}${actionHtml}${mediaHtml}${tpHtml}${dlgHtml}${namesHtml}${areasHtml}${disHtml}${looks}${isCast(e.type) ? foldedHtml(v, e) : ''}${details(e)}${linksHtml}
  </div>`;
}
