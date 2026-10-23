import { useEffect, useMemo, useState } from 'react';
import type { EngineEvent, Project } from '../lib/engine';
import { SECONDS_PER_TIME_POINT } from '../lib/duration';

type Clip = { id: string; kind: 'video' | 'image' | 'audio'; url: string; name: string; from: number; seconds: number; track: number };
type Timeline = {
  media: { media_id: string; mime_type: string; filename: string; url: string; duration_ms: number | null; time_point_ids?: string[]; story_time_point?: string | null }[];
  sources: { filename: string; mime_type: string; url: string }[];
  time_points?: { id: string; index: number }[];
  plan?: Plan | null;
  plan_reason?: string | null;
};
type Plan = {
  mode: string;
  clips: { media_id: string | null; url: string; kind: 'video' | 'image'; time_point: string | null; role?: string | null; start_s: number; dur_s: number }[];
  a1: { media_id?: string; file?: string; url: string } | null;
  voiceovers: { media_id: string | null; url: string; at_seconds: number }[];
  warning: string | null;
};

/** Cloud Studio's editor layout over Local's plain lane view: picture clips on V1 (in story order), audio on A1, time point coverage, and the FFmpeg render. */
export function VideoTab({ project, lastEvent, onAsk }: { project: Project; lastEvent?: EngineEvent | null; onAsk?: (text: string) => void }) {
  const [tl, setTl] = useState<Timeline | null>(null);
  const [durations, setDurations] = useState<Record<string, number>>({});
  const [render, setRender] = useState<{ state: 'idle' | 'running' | 'done' | 'error'; seconds?: number; url?: string; file?: string; error?: string }>({ state: 'idle' });
  useEffect(() => {
    const e = lastEvent;
    if (!e || e.project !== project.id) return;
    if (e.type === 'render_start') setRender({ state: 'running', seconds: 0 });
    if (e.type === 'render_progress') setRender(r => ({ ...r, state: 'running', seconds: e.seconds }));
    if (e.type === 'render_done') setRender({ state: 'done', url: e.url, file: e.file, seconds: e.seconds });
    if (e.type === 'render_error') setRender({ state: 'error', error: e.error });
  }, [lastEvent, project.id]);
  const startRender = async () => {
    setRender({ state: 'running', seconds: 0 });
    const r = await fetch(`/api/projects/${project.id}/render`, { method: 'POST' });
    if (!r.ok) setRender({ state: 'error', error: (await r.json().catch(() => ({}))).error || `HTTP ${r.status}` });
  };
  useEffect(() => { fetch(`/api/projects/${project.id}/timeline`).then(r => r.json()).then(setTl).catch(() => setTl({ media: [], sources: [], time_points: [] })); }, [project.id]);
  // media can land while the tab is open
  useEffect(() => {
    const e = lastEvent;
    if (e && e.project === project.id && e.graph_changed) fetch(`/api/projects/${project.id}/timeline`).then(r => r.json()).then(setTl).catch(() => {});
  }, [lastEvent, project.id]);

  // real lengths of audio / video, read from the files themselves
  useEffect(() => {
    if (!tl) return;
    for (const m of [...tl.media, ...tl.sources, ...(tl.plan?.a1 ? [{ ...tl.plan.a1, mime_type: 'audio/x' }] : []), ...(tl.plan?.voiceovers ?? []).map(v => ({ url: v.url, mime_type: 'audio/x' }))]) {
      if (!/^(audio|video)\//.test(m.mime_type) || durations[m.url]) continue;
      const el = document.createElement(m.mime_type.startsWith('audio') ? 'audio' : 'video');
      el.preload = 'metadata'; el.src = m.url;
      el.onloadedmetadata = () => setDurations(d => ({ ...d, [m.url]: Math.max(0.1, el.duration) }));
    }
  }, [tl]);   // eslint-disable-line react-hooks/exhaustive-deps

  const timePoints = useMemo(() => tl?.time_points ?? [], [tl]);

  // lanes come from the same plan the render uses (server: resolveRenderPlan)
  const plan = tl?.plan ?? null;
  const clips = useMemo<Clip[]>(() => {
    if (!plan) return [];
    const nameOf = (url: string) => decodeURIComponent(url.split('/').pop() || url);
    const out: Clip[] = plan.clips.map((c, i) => ({ id: `${c.media_id ?? i}:${i}`, kind: c.kind, url: c.url, name: c.time_point ? `${c.time_point} · ${nameOf(c.url)}` : nameOf(c.url), from: c.start_s, seconds: c.dur_s, track: 0 }));
    const end = Math.max(0.1, ...out.map(c => c.from + c.seconds));
    if (plan.a1) { const d = durations[plan.a1.url]; if (d) out.push({ id: 'a1', kind: 'audio', url: plan.a1.url, name: nameOf(plan.a1.url), from: 0, seconds: Math.min(d, end), track: 1 }); }
    plan.voiceovers.forEach((v, i) => { const d = durations[v.url]; if (d) out.push({ id: `vo${i}`, kind: 'audio', url: v.url, name: nameOf(v.url), from: v.at_seconds, seconds: d, track: 2 }); });
    return out;
  }, [plan, durations]);

  // coverage: a time point is covered when at least one ready picture (image or video) is linked to it
  const covered = useMemo(() => {
    const set = new Set<string>();
    for (const m of tl?.media ?? []) if (/^(image|video)\//.test(m.mime_type)) for (const id of m.time_point_ids ?? []) set.add(id);
    return set;
  }, [tl]);

  const total = Math.max(1, ...clips.map(c => c.from + c.seconds));
  const lanes = [{ n: 0, label: 'Video', kind: 'video' }, { n: 1, label: 'Music', kind: 'audio' }, ...(plan?.voiceovers.length ? [{ n: 2, label: 'Voice', kind: 'audio' }] : [])];
  if (!tl) return (
    <div className="ed-root is-loading" data-testid="editor-root" aria-busy="true">
      <p className="ed-wait" role="status"><span className="ed-spin" aria-hidden="true" />Loading the editor…</p>
      <div className="ed-stage-wrap" aria-hidden="true"><div className="ed-stage ed-skel" /></div>
      <div className="ed-skel ed-skel-tl" aria-hidden="true" />
    </div>
  );
  const totalSec = timePoints.length * SECONDS_PER_TIME_POINT, coveredSec = timePoints.filter(t => covered.has(t.id)).length * SECONDS_PER_TIME_POINT;
  const pct = totalSec ? (coveredSec / totalSec) * 100 : 0;
  const why = tl.plan_reason || 'No story frames or clips are linked to time points yet.';
  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  return (
    <div className="ed-root" data-testid="editor-root">
      <div className="ed-top">
        <section className="ed-player-col" aria-label="Preview">
          <div className="ed-stage-wrap">
            <div className="ed-stage">
              {render.state === 'done' && render.url
                ? <video className="ed-video" src={render.url} controls data-testid="editor-player" />
                : render.state === 'running'
                ? <div className="ed-stage-empty" role="status"><p className="ed-wait"><span className="ed-spin" aria-hidden="true" />Rendering{render.seconds ? ' · ' + render.seconds.toFixed(1) + ' s' : ''}…</p></div>
                : plan
                ? <div className="ed-stage-empty"><strong>Ready to render</strong><p className="ed-hint">Render the video to watch it here.</p></div>
                : <div className="ed-stage-empty" data-testid="editor-empty"><strong>Nothing to play yet</strong><p className="ed-hint">{why}</p>
                    {onAsk ? <button type="button" className="cc-btn-quiet" onClick={() => onAsk('What can you make for the video so far?')}>Ask Morpheus what to make</button> : null}</div>}
            </div>
          </div>
          <div className="ed-controls">
            <span className="ed-time" data-testid="editor-time" title="Length of the cut">{clock(plan ? total : 0)}</span>
            <span className="ed-hint ed-grow">{plan?.clips.length ?? 0} clip{plan?.clips.length === 1 ? '' : 's'}{plan?.warning === 'silent' ? ' · no music or voiceover yet, the render will be silent' : ''}</span>
            <button type="button" className="splash-button" disabled={render.state === 'running' || !plan?.clips.length} onClick={startRender} data-testid="editor-render">
              {render.state === 'running' ? <><span className="ed-spin" aria-hidden="true" />Rendering…</> : 'Render video'}
            </button>
          </div>
          {render.state === 'done' && render.url ? <p className="ed-hint ed-center"><a className="st-link" href={render.url} target="_blank" rel="noreferrer">Open the rendered file{render.file ? ' · ' + render.file : ''}</a></p> : null}
          {render.state === 'error' ? <p className="ed-hint ed-bad" role="alert">The render didn't finish: {render.error}</p> : null}
        </section>
      </div>
      {timePoints.length > 0 && (
        <section className="ed-card" aria-label="Coverage">
          <div className="ed-card-head"><h3>Coverage</h3><span className="ed-hint">{coveredSec.toLocaleString('en-US')} s of {totalSec.toLocaleString('en-US')} s with a picture ({pct.toFixed(1)}%)</span></div>
          <div className="ed-coverage" role="img" aria-label={`Time points with a picture linked: ${pct.toFixed(1)}%`}>
            {timePoints.map(t => <i key={t.id} className={covered.has(t.id) ? 'is-covered' : ''} title={`${t.id}${covered.has(t.id) ? '' : ' (no picture yet)'}`} />)}
          </div>
        </section>
      )}
      <section className="ed-timeline" aria-label="Timeline">
        <div className="ed-tl-tools"><span className="ed-tl-label">Tracks</span><span className="ed-hint">{plan ? `${clock(total)} · in story order` : 'Empty'}</span></div>
        <div className="ed-tl-wrap">
          <div className="ed-tl">
            {lanes.map(tr => (
              <div className="ed-lane" key={tr.n}>
                <span className={'ed-lane-head is-' + tr.kind}>{tr.label}</span>
                <div className="ed-lane-body">
                  {clips.filter(c => c.track === tr.n).map(c => (
                    <div key={c.id} className={'ed-clip is-' + c.kind} style={{ left: `${(c.from / total) * 100}%`, width: `${(c.seconds / total) * 100}%` }} title={c.name}>{c.name}</div>
                  ))}
                </div>
              </div>
            ))}
            {!plan ? <div className="ed-lanes-empty"><strong>No clips yet</strong><p>{why}</p></div> : null}
          </div>
        </div>
      </section>
    </div>
  );
}
