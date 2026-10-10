import { useEffect, useRef, useState } from 'react';

export function LocalAuthoringPanel({ projectDir }: { projectDir: string }) {
  const [stage, setStage] = useState<string | null>(null);
  const [message, setMessage] = useState('After the outline, author scenes and shots in order.');
  const [failed, setFailed] = useState(false);
  const [saved, setSaved] = useState<Awaited<ReturnType<ElectronAPI['getLocalRunState']>> | null>(null);
  const [stateError, setStateError] = useState('');
  const active = useRef(false);
  const refresh = async () => {
    if (!window.electronAPI?.getLocalRunState) throw new Error('Saved local stage state is unavailable.');
    const value = await window.electronAPI.getLocalRunState(projectDir);
    setSaved(value); setStateError('');
  };
  useEffect(() => {
    let mounted = true;
    const poll = async () => {
      try {
        if (!window.electronAPI?.getLocalRunState) throw new Error('Saved local stage state is unavailable.');
        const value = await window.electronAPI.getLocalRunState(projectDir);
        if (mounted) { setSaved(value); setStateError(''); }
      } catch { if (mounted) setStateError('Saved stage state could not be read. Retry after checking the local connection.'); }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 3000);
    return () => { mounted = false; window.clearInterval(timer); };
  }, [projectDir]);
  const running = Object.values(saved?.phases || {}).some(value => value.status === 'running');
  const savedStages = Object.entries(saved?.phases || {}).filter(([name]) => ['scenes', 'shots', 'export'].includes(name));
  const run = async (next: 'scenes' | 'shots' | 'stitch') => {
    if (active.current) return;
    active.current = true;
    setStage(next); setFailed(false); setMessage(`Running local ${next}…`);
    try {
      if (!window.electronAPI) throw new Error('The local desktop connection is unavailable.');
      const result = await window.electronAPI.runPipelineStage(projectDir, next, crypto.randomUUID());
      if (result?.cancelled) { setMessage('Local stage cancelled. Saved authoring was preserved.'); return; }
      if (!result?.ok) throw new Error(`Local ${next} did not return a completed result.`);
      setMessage(next === 'stitch' ? `Export saved: ${result.output_path}` : `${next === 'scenes' ? 'Scenes' : 'Shots'} completed and saved by Story Atom.`);
      window.dispatchEvent(new Event('morpheus:local-outline-accepted-change'));
    } catch (error) {
      setFailed(true); setMessage(error instanceof Error ? error.message : `Local ${next} failed.`);
    } finally { active.current = false; setStage(null); void refresh().catch(() => {}); }
  };
  const cancel = async () => {
    if (!saved?.active_run || !window.electronAPI) return;
    try {
      const result = await window.electronAPI.cancelOutlineRun(saved.active_run.run_id);
      if (!result.ok) throw new Error(result.message || 'No active local run was found.');
      setMessage('Cancellation requested. Waiting for the saved run state.');
      await refresh();
    } catch (error) { setFailed(true); setMessage(error instanceof Error ? error.message : 'Cancellation failed.'); }
  };
  return <section className="local-outline-panel" aria-label="Local production stages">
    <div><strong>Local production stages</strong><p role={failed ? 'alert' : 'status'}>{message}</p>
      {stateError && <p role="alert">{stateError}</p>}
      {savedStages.map(([name, value]) => <p key={name} data-run-id={value.details?.run_id}>
        {name === 'export' ? 'Export' : name === 'scenes' ? 'Scenes' : 'Shots'}: {value.status}
        {value.error && <span> — {value.error.slice(-700)}</span>}
      </p>)}
      <p>Media generation is unavailable until a supported local provider and explicit spending authorization are configured.</p></div>
    <div className="local-outline-controls">
      <button type="button" disabled={!!stage || running || !saved || !!stateError} onClick={() => void run('scenes')}>Author scenes</button>
      <button type="button" disabled={!!stage || running || !saved || !!stateError} onClick={() => void run('shots')}>Author shots</button>
      <button type="button" disabled={!!stage || running || !saved || !!stateError} onClick={() => void run('stitch')}>Export existing clips</button>
      {saved?.active_run && saved.active_run.stage !== 'world' && <button type="button" onClick={() => void cancel()}>Cancel local stage</button>}
    </div>
  </section>;
}
