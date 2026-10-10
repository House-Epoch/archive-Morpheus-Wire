/**
 * Operating-surface routing for renderer requests.
 *
 * This is UI context, not project identity, ownership, or server authorization.
 * A local folder can have the same canonical ID as its cloud record. While that
 * folder is selected, project requests must not silently use the cloud runtime.
 * The explicit local-only renderer refuses cloud requests on every endpoint.
 */
export interface ProjectSurfaceSelection {
  id: string;
  localPath?: string | null;
}

export type ProjectSurfaceReader = () => ProjectSurfaceSelection | null | undefined;

let readProjectSurface: ProjectSurfaceReader = () => null;
let localOnlySurface = false;

/** Register after store creation; this module never imports the store or API. */
export function configureProjectSurfaceReader(reader: ProjectSurfaceReader): void {
  readProjectSurface = reader;
}

/** Mark the renderer as an explicitly local-only desktop surface. */
export function setLocalOnlyProjectSurface(active: boolean): void {
  localOnlySurface = active;
}

export class LocalProjectSurfaceError extends Error {
  readonly code = 'local_project_surface_unavailable';

  constructor() {
    super('This action has no supported local implementation. Use the local project and provider controls.');
    this.name = 'LocalProjectSurfaceError';
  }
}

/** Preserve this refusal through recovery/fallback catches. */
export function isLocalProjectSurfaceError(error: unknown): error is LocalProjectSurfaceError {
  return error instanceof LocalProjectSurfaceError
    || (typeof error === 'object' && error !== null
      && 'code' in error && error.code === 'local_project_surface_unavailable');
}

function isProjectEndpoint(endpoint: string | undefined): boolean {
  // Runtime binding and WebSocket entry points have an explicit project role
  // even when their public caller has no endpoint string yet.
  if (endpoint === undefined) return true;

  let pathname: string;
  try {
    pathname = decodeURIComponent(new URL(endpoint, 'https://morpheus.invalid').pathname);
  } catch {
    // A malformed endpoint is never a reason to send through a local selection.
    return true;
  }

  return /^\/(?:api|bridge)\/projects(?:\/|$)/.test(pathname)
    || /^\/runtime(?:\/|$)/.test(pathname)
    || /^\/ws\/projects(?:\/|$)/.test(pathname)
    || /^\/share\/projects(?:\/|$)/.test(pathname)
    || /^\/api\/workers(?:\/|$)/.test(pathname)
    || /^\/api\/video\/jobs(?:\/|$)/.test(pathname)
    || /^\/bridge\/(?:backend-state|return-to-projects)\/?$/.test(pathname);
}

/**
 * Check before any rebind/network call. Invoke the returned assertion again
 * after awaited work, before retries, and before publishing the resolved body.
 * Reading live state on completion also rejects a cloud response that arrives
 * after the user selects a local folder with the exact same canonical ID.
 */
export function assertCloudProjectSurface(endpoint?: string): () => void {
  if (!isProjectEndpoint(endpoint) && !localOnlySurface) return () => undefined;

  const assertStillCloud = () => {
    if (localOnlySurface || readProjectSurface()?.localPath) throw new LocalProjectSurfaceError();
  };
  assertStillCloud();
  return assertStillCloud;
}
