import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import { PageLoader } from './PageLoader';
import { projectDisplayName } from '../lib/projectDisplay';
import { STAGE_RUN_EVENT, useStageRun } from '../lib/stageRun';
import { DirectorChat } from './studio/DirectorChat';
import { Showcase } from './studio/NativeShowcase';

// While a stage runs, new media lands every few seconds; otherwise the project
// only changes when the chat says so.
const RUNNING_REFRESH_MS = 3000;

/** One open local project: the director chat beside the showcase. */
export function ProjectWorkspace() {
  const currentProject = useMorpheusStore((s) => s.currentProject);
  const hydrateWorkspace = useMorpheusStore((s) => s.hydrateWorkspace);
  const selectProject = useMorpheusStore((s) => s.selectProject);
  const setCurrentView = useMorpheusStore((s) => s.setCurrentView);
  const { isMobile } = useWindowSize();
  const running = useStageRun();
  const [chatSplit, setChatSplit] = useState(38);
  const resizing = useRef(false);
  const [state, setState] = useState<{ phase: 'loading' | 'ready' | 'error'; error?: string; key?: string }>({ phase: 'loading' });
  const projectId = currentProject?.id ?? null;
  const localPath = currentProject?.localPath ?? null;
  const key = `${projectId}|${localPath}`;
  const inFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (!projectId || !localPath || !window.electronAPI || inFlight.current) return;
    inFlight.current = true;
    try {
      const snapshot = await window.electronAPI.getWorkspaceSnapshot(localPath);
      const selected = useMorpheusStore.getState().currentProject;
      if (selected?.id !== projectId || selected.localPath !== localPath) return;
      if (snapshot?.project?.id !== projectId) throw new Error('The project on disk is not the one that was opened.');
      hydrateWorkspace({ ...snapshot, project: { ...snapshot.project, localPath } });
      setState({ phase: 'ready', key });
    } catch (error) {
      setState((current) => (current.phase === 'ready' && current.key === key ? current
        : { phase: 'error', key, error: error instanceof Error ? error.message : 'The project could not be read.' }));
    } finally {
      inFlight.current = false;
    }
  }, [projectId, localPath, key, hydrateWorkspace]);

  useEffect(() => { queueMicrotask(() => void refresh()); }, [refresh]);
  useEffect(() => {
    const onChange = () => void refresh();
    window.addEventListener('morpheus:local-outline-accepted-change', onChange);
    window.addEventListener(STAGE_RUN_EVENT, onChange);
    return () => {
      window.removeEventListener('morpheus:local-outline-accepted-change', onChange);
      window.removeEventListener(STAGE_RUN_EVENT, onChange);
    };
  }, [refresh]);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void refresh(), RUNNING_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [running, refresh]);

  const leave = () => { selectProject(null); setCurrentView('home'); };

  if (!currentProject || !localPath) return null;
  const name = projectDisplayName(currentProject);
  if (state.key !== key || state.phase === 'loading') {
    return <PageLoader kicker="Morpheus" title={`Opening ${name}`} message="Getting your project ready." onBack={leave} />;
  }
  if (state.phase === 'error') {
    return <PageLoader variant="error" kicker="Morpheus" title={`Couldn't open ${name}`} message={state.error ?? ''}
      onRetry={() => { setState({ phase: 'loading' }); void refresh(); }} onBack={leave} />;
  }

  if (isMobile) {
    return (
      <div className="studio-workspace-mobile" data-testid="project-workspace-mobile">
        <DirectorChat projectDir={localPath} />
        <Showcase />
      </div>
    );
  }

  const resize = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!resizing.current) return;
    const bounds = event.currentTarget.parentElement?.getBoundingClientRect();
    if (bounds) setChatSplit(Math.max(26, Math.min(60, ((event.clientX - bounds.left) / bounds.width) * 100)));
  };
  return (
    <div className="studio-workspace" data-testid="project-workspace-shell">
      <div className="studio-workspace-main" style={{ '--studio-chat-pct': `${chatSplit}%` } as CSSProperties} data-testid="project-workspace">
        <DirectorChat projectDir={localPath} />
        <div className="studio-splitter" role="separator" aria-label="Resize chat and showcase" aria-orientation="vertical"
          aria-valuemin={26} aria-valuemax={60} aria-valuenow={Math.round(chatSplit)} tabIndex={0}
          onPointerDown={(e) => { resizing.current = true; e.currentTarget.setPointerCapture(e.pointerId); }}
          onPointerMove={resize}
          onPointerUp={(e) => { resizing.current = false; e.currentTarget.releasePointerCapture(e.pointerId); }}
          onPointerCancel={() => { resizing.current = false; }}
          onKeyDown={(e) => {
            if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
            e.preventDefault();
            setChatSplit((v) => Math.max(26, Math.min(60, v + (e.key === 'ArrowRight' ? 2 : -2))));
          }}>
          <span aria-hidden="true" />
        </div>
        <Showcase />
      </div>
    </div>
  );
}
