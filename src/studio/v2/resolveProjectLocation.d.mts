export type ProjectDestination =
  | 'overview'
  | 'story'
  | 'graph'
  | 'scenes'
  | 'references'
  | 'production'
  | 'delivery';

export type RouteDestination = ProjectDestination | 'activity';

export type ProjectLens = 'focused' | 'detailed' | 'narrative' | 'list' | 'timeline';

export type ProjectLocation = {
  contract: 'studio.project_location/1';
  projectId: string;
  destination: RouteDestination;
  outputWorkspaceId: string | null;
  storySceneId: string | null;
  shotId: string | null;
  entityId: string | null;
  assetId: string | null;
  runId: string | null;
  lens: ProjectLens | null;
  range: [number, number] | null;
  conversationId: string | null;
};

export type ResolvedLocationResult =
  | { ok: true; kind: 'non_studio'; hash: string; location: null }
  | { ok: true; kind: 'shelf'; hash: string; location: null }
  | {
      ok: true;
      kind: 'project';
      adaptedFrom: 'canonical' | 'uuid' | 'alias';
      location: ProjectLocation;
      canonicalHash: string;
    }
  | {
      ok: false;
      kind: 'error';
      reason: 'invalid_target' | 'unauthorized' | 'deleted' | 'unavailable' | 'stale_target';
      projectId: string | null;
      message: string;
      recoveryHash: string;
      location: null;
    };

export const PROJECT_DESTINATIONS: readonly ProjectDestination[];
export const ALL_ROUTE_DESTINATIONS: readonly RouteDestination[];
export const PROJECT_LENSES: readonly ProjectLens[];

export function adaptLegacyProjectId(
  rawSegment: string,
  aliasMap?: Record<string, string>,
): { projectId: string; adaptedFrom: 'canonical' | 'uuid' | 'alias' } | null;

export function parseDestination(rawDestination: string | null | undefined): RouteDestination | null;
export function parseLens(rawLens: string | null | undefined): ProjectLens | null;
export function serializeProjectLocation(location: ProjectLocation): string;

export function resolveProjectLocation(
  hash: string,
  options?: {
    aliasMap?: Record<string, string>;
    accessState?: Record<string, 'authorized' | 'unauthorized' | 'deleted' | 'unavailable'>;
    projectAccess?: 'authorized' | 'unauthorized' | 'deleted' | 'unavailable';
  },
): ResolvedLocationResult;

export function resolveProjectLocationAsync(
  hash: string,
  checkAccess?: (
    projectId: string,
    location: ProjectLocation,
  ) => Promise<{
    authorized?: boolean;
    status?: 'authorized' | 'unauthorized' | 'deleted' | 'unavailable';
    canonicalProjectId?: string;
    message?: string;
  }>,
  options?: { aliasMap?: Record<string, string> },
): Promise<ResolvedLocationResult>;

export function preserveReturnHash(hash: string): string;
