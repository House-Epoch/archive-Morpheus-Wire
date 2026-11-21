// Where the Studio lands: the shelf, unless the person picked a project on this page.
const PROJECT = /^project_[a-z0-9_]{1,160}$/;
const picked = new Set<string>();

/** The project a Studio route (`studio/<id>`) names; only a well-formed id counts (it reaches the operator's instructions). */
export function routeProject(page: string): string | null {
  if (!page.startsWith('studio/')) return null;
  let id: string;
  try { id = decodeURIComponent(page.slice(7)); } catch { return null; }
  return PROJECT.test(id) ? id : null;
}

/** The person picked this project (a tape, a new project, an "Open it" link); its room may open on this page. */
export function pickProject(id: string) { picked.add(id); }

/**
 * The hash the page should show. A project route opens only for a project picked on this page; any other one (a fresh
 * load, a reload, a sign-in return, a stale or archived link) becomes the shelf, keeping its query.
 */
export function landingHash(hash: string, chosen: ReadonlySet<string> = picked): string {
  const [page, q] = hash.replace(/^#\/?/, '').split('?');
  if (!page.startsWith('studio/')) return hash;
  const id = routeProject(page);
  if (id && chosen.has(id)) return hash;
  return '#/studio' + (q ? '?' + q : '');
}
