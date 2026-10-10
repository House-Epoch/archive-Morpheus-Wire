import { useEffect, useRef, useState } from 'react';

type ModelConfig = {
  providerId: string;
  modelId: string;
  reasoningEffort: string;
  configRevision: number;
  sandboxPolicy?: string;
  approvalPolicy?: string;
};

type OutlineRun = {
  runId: string;
  providerId: string;
  modelId: string;
  reasoningEffort: string;
  state: string;
  error?: string;
  selectionSource?: string;
};

function modelLabel(selection: Pick<OutlineRun, 'providerId' | 'modelId' | 'reasoningEffort'>) {
  return `${selection.providerId} · ${selection.modelId} · ${selection.reasoningEffort}`;
}

export function LocalOutlinePanel({ projectDir }: { projectDir: string }) {
  const [config, setConfig] = useState<ModelConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('Outline not started');
  const [runId, setRunId] = useState<string | null>(null);
  const [lastRun, setLastRun] = useState<OutlineRun | null>(null);
  const [activeSelection, setActiveSelection] = useState<Pick<OutlineRun, 'providerId' | 'modelId' | 'reasoningEffort'> | null>(null);
  const runBusyRef = useRef(false);

  const refresh = async () => {
    try { setConfig(await window.electronAPI?.getGlobalModelConfig() ?? null); }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Could not load the global model configuration.'); }
    try {
      const latest = await window.electronAPI?.getOutlineRunState(projectDir) as OutlineRun | null | undefined;
      if (!latest) return;
      setLastRun(latest);
      if (latest.state === 'running') {
        runBusyRef.current = true;
        setRunId(latest.runId);
        setActiveSelection({ providerId: latest.providerId, modelId: latest.modelId, reasoningEffort: latest.reasoningEffort });
        setBusy(true);
        setMessage('Writing the story outline…');
      } else if (runId !== latest.runId || !runBusyRef.current) {
        runBusyRef.current = false;
        setRunId(null);
        setActiveSelection(null);
        setBusy(false);
        if (latest.state === 'succeeded') setMessage('Outline completed and saved by Story Atom');
        else if (latest.state === 'failed' || latest.state === 'timed_out') setMessage(latest.error || 'The latest outline run needs attention');
        else if (latest.state === 'cancelled') setMessage('Outline cancelled. Saved authoring remains in the project.');
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not read the local outline run.');
    }
  };
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 1200);
    const offConfig = window.electronAPI?.onGlobalModelConfigChanged?.((next) => setConfig(next));
    const offProgress = window.electronAPI?.onPipelineProgress?.((data) => {
      if (data?.message) setMessage(data.message);
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
    });
    return () => { window.clearInterval(timer); offConfig?.(); offProgress?.(); };
  }, [projectDir]);

  const run = async () => {
    if (!window.electronAPI || !config || runBusyRef.current) return;
    const id = crypto.randomUUID();
    runBusyRef.current = true;
    const selection = { providerId: config.providerId, modelId: config.modelId, reasoningEffort: config.reasoningEffort };
    setRunId(id); setBusy(true); setActiveSelection(selection); setMessage('Starting Story Atom outline…');
    window.dispatchEvent(new CustomEvent('morpheus:local-outline-run-state', { detail: { active: true, runId: id, modelSelection: selection } }));
    try {
      const result = await window.electronAPI.runPipelineStage(projectDir, 'world', id);
      setMessage(result?.cancelled ? 'Outline cancelled. Saved authoring remains in the project.'
        : result?.ok ? 'Outline completed and saved by Story Atom' : 'Outline run ended without a completed result');
    } catch (error) { setMessage(error instanceof Error ? error.message : 'The outline run failed.'); }
    finally {
      runBusyRef.current = false;
      setBusy(false); setRunId(null); setActiveSelection(null);
      window.dispatchEvent(new CustomEvent('morpheus:local-outline-run-state', { detail: { active: false, runId: id } }));
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
    }
  };
  const cancel = async () => {
    if (!runId) return;
    try {
      const result = await window.electronAPI?.cancelOutlineRun(runId);
      setMessage(result?.ok ? 'Cancelling outline…' : result?.message || 'The outline process is not active yet. Retry cancellation.');
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Outline cancellation failed.'); }
  };

  return (
    <section className="local-outline-panel" aria-label="Local Story Atom outline">
      <div><strong>Story Atom outline</strong><p>{message}</p></div>
      <div className="local-outline-controls">
        <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#94a3b8' }}>
          <span>Adapter:</span>
          <select
            data-testid="local-outline-model-dropdown"
            aria-label="Story Atom Model Adapter"
            value={config ? `${config.providerId}:${config.modelId}:${config.reasoningEffort}` : 'agy:gemini-3.8-flash:high'}
            onChange={async (e) => {
              const [p, m, r] = e.target.value.split(':');
              try {
                const updated = await window.electronAPI?.setGlobalModelConfig({
                  expectedRevision: config?.configRevision ?? 0,
                  providerId: p,
                  modelId: m,
                  reasoningEffort: r,
                });
                if (updated) setConfig(updated);
              } catch (err) {
                setMessage(err instanceof Error ? err.message : String(err));
              }
            }}
            disabled={busy}
            style={{
              padding: '4px 8px',
              borderRadius: '6px',
              background: '#0f172a',
              color: '#bae6fd',
              border: '1px solid rgba(56, 189, 248, 0.35)',
              fontSize: '11px',
              fontWeight: 500,
              cursor: busy ? 'not-allowed' : 'pointer',
            }}
          >
            <option value="agy:gemini-3.8-flash:high">Gemini 3.8 Flash · High (Recommended)</option>
            <option value="agy:gemini-3.8-flash:medium">Gemini 3.8 Flash · Medium</option>
            <option value="agy:gemini-3.8-flash:low">Gemini 3.8 Flash · Low</option>
            <option value="codex:gpt-6.1-sol:medium">Codex · GPT-6.1 Sol · Medium</option>
            <option value="codex:gpt-6-luna:low">Codex · GPT-6 Luna · Low</option>
          </select>
        </label>
        <span data-testid="local-outline-global-model">{config ? `Next run · ${modelLabel(config)}` : 'Choose a model in Local Adapters'}</span>
        {busy && activeSelection ? <span data-testid="local-outline-active-model">Running · {modelLabel(activeSelection)}</span> : null}
        {!busy ? <button type="button" onClick={run} disabled={!config || runBusyRef.current}>{lastRun?.state === 'succeeded' ? 'Run outline again' : 'Run outline'}</button> : <button type="button" onClick={cancel} disabled={!runId}>Cancel outline</button>}
      </div>
    </section>
  );
}
