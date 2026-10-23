import { useEffect, useMemo, useState } from 'react';
import type { EngineEvent, Project } from '../lib/engine';
import { SECONDS_PER_TIME_POINT } from '../lib/duration';

type Clip = { id: string; kind: 'video' | 'image' | 'audio'; url: string; name: string; from: number; seconds: number; track: number };
type Timeline = {
  media: { media_id: string; mime_type: string; filename: string; url: string; duration_ms: number | null; time_point_ids?: string[]; story_time_point?: string | null }[];
  sources: { filename: string; mime_type: string; url: string }[];
  time_points?: { id: string; index: number }[];
};
const STILL = SECONDS_PER_TIME_POINT;   // a still holds one time point (5 s), same as the engine render

/** Plain lane view: picture clips on V1 (in story order), audio on A1, time point coverage, and the FFmpeg render. */
export function VideoTab({ project, lastEvent }: { project: Project; lastEvent?: EngineEvent | null }) {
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
    for (const m of [...tl.media, ...tl.sources]) {
      if (!/^(audio|video)\//.test(m.mime_type) || durations[m.url]) continue;
      const el = document.createElement(m.mime_type.startsWith('audio') ? 'audio' : 'video');
      el.preload = 'metadata'; el.src = m.url;
      el.onloadedmetadata = () => setDurations(d => ({ ...d, [m.url]: Math.max(0.1, el.duration) }));
    }
  }, [tl]);   // eslint-disable-line react-hooks/exhaustive-deps

  const timePoints = useMemo(() => tl?.time_points ?? [], [tl]);
  const order = useMemo(() => new Map(timePoints.map(t => [t.id, t.index])), [timePoints]);

  const clips = useMemo<Clip[]>(() => {
    if (!tl) return [];
    const out: Clip[] = [];
    // V1: by earliest linked time point, unlinked after, stable by creation (the engine lists media oldest first)
    const first = (m: Timeline['media'][number]) => Math.min(Infinity, ...[...(m.time_point_ids ?? []), ...(m.story_time_point ? [m.story_time_point] : [])].map(id => order.get(id) ?? Infinity));
    const pics = tl.media.map((m, i) => ({ m, i, k: first(m) })).filter(x => /^(image|video)\//.test(x.m.mime_type))
      .sort((a, b) => (a.k === b.k ? a.i - b.i : a.k - b.k));
    let t = 0;
    for (const { m } of pics) {
      const kind = m.mime_type.startsWith('video') ? 'video' : 'image';
      const seconds = kind === 'image' ? STILL : durations[m.url] ?? (m.duration_ms ? m.duration_ms / 1000 : STILL);
      out.push({ id: m.media_id, kind, url: m.url, name: m.filename, from: t, seconds, track: 0 }); t += seconds;
    }
    let a = 0;
    for (const s of [...tl.media.filter(m => m.mime_type.startsWith('audio/')), ...tl.sources.filter(s => s.mime_type.startsWith('audio/'))]) {
      const seconds = durations[s.url]; if (!seconds) continue;
      out.push({ id: s.url, kind: 'audio', url: s.url, name: s.filename, from: a, seconds, track: 1 }); a += seconds;
    }
    return out;
  }, [tl, durations, order]);

  // coverage: a time point is covered when at least one ready picture (image or video) is linked to it
  const covered = useMemo(() => {
    const set = new Set<string>();
    for (const m of tl?.media ?? []) if (/^(image|video)\//.test(m.mime_type)) for (const id of m.time_point_ids ?? []) set.add(id);
    return set;
  }, [tl]);

  const total = Math.max(1, ...clips.map(c => c.from + c.seconds));
  if (!tl) return <div className="mw-video-empty">Loading the timeline…</div>;
  const totalSec = timePoints.length * SECONDS_PER_TIME_POINT, coveredSec = timePoints.filter(t => covered.has(t.id)).length * SECONDS_PER_TIME_POINT;
  const pct = totalSec ? (coveredSec / totalSec) * 100 : 0;
  return (
    <div className="mw-video">
      <div className="mw-video-stage">
        {render.state === 'done' && render.url
          ? <video className="mw-video-player" src={render.url} controls />
          : <div className="mw-video-empty">{clips.length ? 'Render the video to watch it here.' : 'No clips yet. Media the director makes and links to the story lands here in story order.'}</div>}
      </div>
      <div className="mw-tracks">
        {timePoints.length > 0 && (
          <div className="mw-coverage">
            <span className="mw-muted">Coverage: {coveredSec.toLocaleString('en-US')} s of {totalSec.toLocaleString('en-US')} s ({pct.toFixed(1)}%)</span>
            <div className="mw-coverage-strip" role="img" aria-label="Time points with a picture linked">
              {timePoints.map(t => <i key={t.id} className={covered.has(t.id) ? 'is-covered' : ''} title={`${t.id}${covered.has(t.id) ? '' : ' (no picture yet)'}`} />)}
            </div>
          </div>
        )}
        {[{ n: 0, label: 'V1' }, { n: 1, label: 'A1' }].map(tr => (
          <div className="mw-track" key={tr.n}>
            <span className="mw-track-label">{tr.label}</span>
            <div className="mw-track-lane">
              {clips.filter(c => c.track === tr.n).map(c => (
                <div key={c.id} className={'mw-clip is-' + c.kind} style={{ left: `${(c.from / total) * 100}%`, width: `${(c.seconds / total) * 100}%` }} title={c.name}>{c.name}</div>
              ))}
            </div>
          </div>
        ))}
        <div className="mw-render-row">
          <span className="mw-muted">{total.toFixed(1)}s · {clips.length} clip{clips.length === 1 ? '' : 's'}</span>
          {render.state === 'running' && <span className="mw-muted">Rendering… {render.seconds ? render.seconds.toFixed(1) + 's' : ''}</span>}
          {render.state === 'done' && <a className="mw-link" href={render.url} target="_blank" rel="noreferrer">Rendered {render.seconds ? render.seconds.toFixed(1) + 's' : ''} · {render.file}</a>}
          {render.state === 'error' && <span className="mw-error">{render.error}</span>}
          <button className="mw-btn mw-btn-sm mw-btn-primary" disabled={render.state === 'running' || !clips.some(c => c.track === 0)} onClick={startRender}>Render video</button>
        </div>
      </div>
    </div>
  );
}
