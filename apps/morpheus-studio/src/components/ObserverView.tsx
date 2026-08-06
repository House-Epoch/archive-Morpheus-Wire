import { Suspense, lazy, useEffect, useState } from 'react';
import { Eye } from 'lucide-react';
import { useMorpheusStore } from '../store';
import { openSharedProject, setApiShareToken, API } from '../services/api';
import { GrainOverlay } from './GrainOverlay';
import { LoadingScreen } from './LoadingScreen';
import { projectDisplayName } from '../lib/projectDisplay';
import type { Project } from '../types';

const ProjectWorkspace = lazy(() =>
  import('./ProjectWorkspace').then((m) => ({ default: m.ProjectWorkspace })),
);

type ObserverLoadState = 'loading' | 'ready' | 'error';

function sharedPayloadToProject(payload: Awaited<ReturnType<typeof openSharedProject>>): Project {
  const meta = payload.project || ({} as Awaited<ReturnType<typeof openSharedProject>>['project']);
  return {
    id: payload.projectId,
    name: meta.name || payload.projectId,
    description: meta.description || '',
    status: (meta.status as Project['status']) || 'draft',
    createdAt: meta.createdAt ? new Date(meta.createdAt) : new Date(),
    updatedAt: meta.updatedAt ? new Date(meta.updatedAt) : new Date(),
    creativityLevel: (meta.creativityLevel as Project['creativityLevel']) || 'balanced',
    projectScope: (meta.projectScope as Project['projectScope']) || 'film',
    beatBudget: (meta.beatBudget as Project['beatBudget']) || 'auto',
    generationMode: (meta.generationMode as Project['generationMode']) || 'assisted',
    progress: typeof meta.progress === 'number' ? meta.progress : 0,
    coverImageUrl: null,
    coverSummary: meta.coverSummary ?? null,
  };
}

function observerErrorCopy(message: string): string {
  const normalized = message.toLowerCase();
  if (normalized.includes('revoked')) {
    return 'This view link has been revoked by the project owner.';
  }
  if (normalized.includes('expired')) {
    return 'This view link has expired. Ask the project owner for a fresh one.';
  }
  if (normalized.includes('not_found') || normalized.includes('not found') || normalized.includes('invalid')) {
    return 'This view link is invalid or no longer exists. Check the URL or ask the project owner for a new link.';
  }
  return message || 'The shared project could not be opened. Try again in a moment.';
}

/**
 * Read-only workspace surface booted from a `/?share=<token>` view link.
 *
 * Runs entirely without a Supabase session: the share token is the credential.
 * It resolves the link through the public share endpoints, binds the API layer
 * to the shared project's runtime, flips the store into observer mode (which
 * hides every mutation affordance — the gateway also enforces read-only
 * server-side), and renders the standard ProjectWorkspace under an observer
 * banner.
 */
export function ObserverView({ shareToken }: { shareToken: string }) {
  const currentProject = useMorpheusStore((s) => s.currentProject);
  const currentView = useMorpheusStore((s) => s.currentView);
  const [loadState, setLoadState] = useState<ObserverLoadState>('loading');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function boot() {
      setApiShareToken(shareToken);
      try {
        const payload = await openSharedProject(shareToken);
        if (cancelled) {
          return;
        }
        const project = sharedPayloadToProject(payload);
        // Bypass selectProject(): its side effects (userDismissedAutoSelect
        // bookkeeping) belong to the owner flow. Seed exactly the state the
        // workspace needs, with the observer flag set BEFORE the view flips
        // so no mutation affordance ever flashes in.
        useMorpheusStore.setState({
          isObserver: true,
          currentProject: project,
          projects: [project],
          currentView: 'project',
          creativeConcept: null,
          skeletonPlan: null,
          scriptText: '',
          entities: [],
          storyboardFrames: [],
          timelineFrames: [],
          dialogueBlocks: [],
          selectedFrameId: null,
          workers: [],
          messages: [],
          conversations: [],
          currentConversationId: null,
          workflow: { approvals: {}, changeRequests: [] },
          pipelineBlocked: null,
          schemaUpdate: null,
          reports: {},
        });
        setLoadState('ready');
      } catch (err) {
        if (cancelled) {
          return;
        }
        console.error('shared project open failed:', err);
        setError(observerErrorCopy(err instanceof Error ? err.message : ''));
        setLoadState('error');
      }
    }

    void boot();
    return () => {
      cancelled = true;
      API.ws.disconnect();
      setApiShareToken(null);
      useMorpheusStore.setState({
        isObserver: false,
        currentProject: null,
        currentView: 'home',
      });
    };
  }, [shareToken]);

  if (loadState === 'loading') {
    return (
      <LoadingScreen message="Opening the shared project in view-only mode." />
    );
  }

  // ProjectWorkspace bails to 'home' when the project can't be hydrated —
  // there is no home surface for an anonymous observer, so show a terminal
  // notice instead of an empty screen.
  if (loadState === 'error' || currentView !== 'project' || !currentProject) {
    return (
      <div className="observer-terminal-screen">
        <GrainOverlay />
        <div className="observer-terminal-card">
          <Eye size={22} aria-hidden="true" />
          <h1>Shared project unavailable</h1>
          <p>{error || 'This shared view has ended. Ask the project owner for a fresh link.'}</p>
          {/* A plain href (not SPA nav) on purpose: it drops the sticky
              ?share= token so the tab stops re-entering observer mode on
              reload. Without this the card is a terminal dead end. */}
          <a className="observer-terminal-exit" href="/">
            Go to Morpheus Wire
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="app observer-app">
      <GrainOverlay />
      <div className="observer-banner" role="status" data-testid="observer-banner">
        <Eye size={14} aria-hidden="true" />
        <span>
          Viewing <strong>{projectDisplayName(currentProject)}</strong> — read-only shared view
        </span>
      </div>
      <main className="main-content without-navigation observer-main">
        <Suspense fallback={<LoadingScreen message="Loading workspace…" />}>
          <ProjectWorkspace />
        </Suspense>
      </main>
    </div>
  );
}
