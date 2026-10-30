// Merging characters and their known identities, for the details panel (Nik 2026-10-30: drag one character onto another to
// make them one person; the details panel lists every name that person goes by, each with an Unlink).
// Pure helpers: which nodes may merge, which names to list, and the panel markup. The navigator owns the state and the calls.
import { esc } from './types.ts';

export const isCast = (t: string) => /(^|\.)(cast|character)$/i.test(t);

/** One name an identity goes by, and the time points it appears in under that name. */
export interface PanelName { id: string; label: string; timepoints: string[] }
/** A node's identity group, supplied by the host (NavigatorOptions.identityOf). */
export interface PanelIdentity {
  /** The node's own name first, then every other name it goes by. */
  names: PanelName[];
  areas: (PanelName & { members: PanelName[]; present: { node: string; timepoints: string[] }[] })[];
  disguises: { node: string; of: string; timepoints: string[] }[];
}

/** Only a character merges, and only into another character (never into itself). */
export const canMerge = (a: { id: string; type: string }, into: { id: string; type: string }) =>
  a.id !== into.id && isCast(a.type) && isCast(into.type);

/** The names to list under a node: every member of its identity other than the node shown, once each. Empty unless there are two or more. */
export function otherNames(identity: PanelIdentity | null | undefined, shownId: string): PanelName[] {
  const names = identity?.names ?? [];
  if (names.length < 2) return [];
  const seen = new Set([shownId]);
  return names.filter(n => !seen.has(n.id) && (seen.add(n.id), true));
}

const primary = 'rounded bg-ink-100 px-2.5 py-0.5 text-[12px] font-semibold text-ink-900 disabled:opacity-60';
const secondary = 'rounded border border-ink-700 px-2.5 py-0.5 text-[12px] text-ink-300 hover:border-ink-300 disabled:opacity-60';

/** The confirm shown in the details panel after a character is dropped on another one. */
export function mergeConfirmHtml(a: { label: string }, into: { label: string }, busy: boolean, error: string): string {
  const off = busy ? ' disabled' : '';
  return `<div data-merge-confirm role="group" aria-label="Merge characters" class="mb-3 rounded-lg border border-ink-500 bg-ink-900 p-3">
      <div class="text-[13px] leading-snug text-ink-100">Merge <span class="font-semibold">${esc(a.label)}</span> into <span class="font-semibold">${esc(into.label)}</span>? They become one person.</div>
      <div class="mt-2 flex items-center gap-1.5">
        <button type="button" data-merge-act="confirm"${off} class="${primary}">${busy ? 'Merging…' : 'Merge'}</button>
        <button type="button" data-merge-act="cancel"${off} class="${secondary}">Cancel</button>
      </div>
      ${error ? `<div role="alert" class="mt-1 text-[12px] text-red-300">${esc(error)}</div>` : ''}
    </div>`;
}

/** The "Identities" list: each other name, with an Unlink when the host can unlink (busy: the member being unlinked). */
export function identitiesHtml(names: PanelName[], canUnlink: boolean, busy: string | null, error: string): string {
  if (!names.length) return '';
  const off = busy ? ' disabled' : '';
  return `<section data-identities class="mt-4" aria-label="Identities">
      <div class="mb-1 text-[10px] uppercase tracking-[.18em] text-ink-300">Identities · ${names.length}</div>
      ${names.map(n => `<div class="flex items-center gap-2 rounded px-2 py-0.5 hover:bg-ink-800">
        <span class="min-w-0 flex-1 truncate">${esc(n.label)}</span>
        ${canUnlink ? `<button type="button" data-unmerge-act="${esc(n.id)}"${off} aria-label="Unlink ${esc(n.label)}" class="${secondary} shrink-0">${busy === n.id ? 'Unlinking…' : 'Unlink'}</button>` : ''}
      </div>`).join('')}
      ${error ? `<div role="alert" class="mt-1 px-2 text-[12px] text-red-300">${esc(error)}</div>` : ''}
    </section>`;
}
