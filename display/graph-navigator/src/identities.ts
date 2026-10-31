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

// The panel's own button classes (graph-navigator.css, .mwp .mwp-btn): the navigator's reset strips plain button styling.
/** The confirm shown in the details panel after a character is dropped on another one. */
export function mergeConfirmHtml(a: { label: string }, into: { label: string }, busy: boolean, error: string): string {
  const off = busy ? ' disabled' : '';
  return `<div data-merge-confirm role="group" aria-label="Merge characters" class="mwp-confirm">
      <p>Merge <strong>${esc(a.label)}</strong> into <strong>${esc(into.label)}</strong>? They become one person.</p>
      <div class="mwp-actions">
        <button type="button" data-merge-act="confirm"${off} class="mwp-btn is-primary">${busy ? 'Merging…' : 'Merge'}</button>
        <button type="button" data-merge-act="cancel"${off} class="mwp-btn">Cancel</button>
      </div>
      ${error ? `<p role="alert" class="mwp-error">${esc(error)}</p>` : ''}
    </div>`;
}

/** The "Identities" list: each other name, with an Unlink when the host can unlink (busy: the member being unlinked). */
export function identitiesHtml(names: PanelName[], canUnlink: boolean, busy: string | null, error: string): string {
  if (!names.length) return '';
  const off = busy ? ' disabled' : '';
  return `<section data-identities class="mwp-sec" aria-label="Identities">
      <h4 class="mwp-h">Identities<span class="mwp-n">${names.length}</span></h4>
      <div class="mwp-ids">${names.map(n => `<div class="mwp-idrow">
        <span>${esc(n.label)}</span>
        ${canUnlink ? `<button type="button" data-unmerge-act="${esc(n.id)}"${off} aria-label="Unlink ${esc(n.label)}" class="mwp-btn">${busy === n.id ? 'Unlinking…' : 'Unlink'}</button>` : ''}
      </div>`).join('')}</div>
      ${error ? `<p role="alert" class="mwp-error">${esc(error)}</p>` : ''}
    </section>`;
}
