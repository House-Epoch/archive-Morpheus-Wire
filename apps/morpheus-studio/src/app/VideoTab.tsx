import { useEffect, useMemo, useState } from 'react';
import { Player } from '@remotion/player';
import { AbsoluteFill, Audio, Img, OffthreadVideo, Sequence } from 'remotion';
import type { Project } from '../lib/engine';

type Clip = { id: string; kind: 'video' | 'image' | 'audio'; url: string; name: string; from: number; frames: number; track: number };
type Timeline = { media: { media_id: string; mime_type: string; filename: string; url: string; duration_ms: number | null }[]; sources: { filename: string; mime_type: string; url: string }[] };
const FPS = 30, STILL = 3 * FPS;

/** Multi-track video + audio, previewed with Remotion. Picture clips in story order on V1; audio on A1. */
export function VideoTab({ project }: { project: Project }) {
  const [tl, setTl] = useState<Timeline | null>(null);
  const [durations, setDurations] = useState<Record<string, number>>({});
  useEffect(() => { fetch(`/api/projects/${project.id}/timeline`).then(r => r.json()).then(setTl).catch(() => setTl({ media: [], sources: [] })); }, [project.id]);

  // real lengths of audio / video, read from the files themselves
  useEffect(() => {
    if (!tl) return;
    for (const m of [...tl.media, ...tl.sources]) {
      if (!/^(audio|video)\//.test(m.mime_type) || durations[m.url]) continue;
      const el = document.createElement(m.mime_type.startsWith('audio') ? 'audio' : 'video');
      el.preload = 'metadata'; el.src = m.url;
      el.onloadedmetadata = () => setDurations(d => ({ ...d, [m.url]: Math.max(1, Math.round(el.duration * FPS)) }));
    }
  }, [tl]);   // eslint-disable-line react-hooks/exhaustive-deps

  const clips = useMemo<Clip[]>(() => {
    if (!tl) return [];
    const out: Clip[] = [];
    let t = 0;
    for (const m of tl.media.filter(m => /^(image|video)\//.test(m.mime_type))) {
      const kind = m.mime_type.startsWith('video') ? 'video' : 'image';
      const frames = kind === 'image' ? STILL : durations[m.url] ?? (m.duration_ms ? Math.round((m.duration_ms / 1000) * FPS) : STILL);
      out.push({ id: m.media_id, kind, url: m.url, name: m.filename, from: t, frames, track: 0 }); t += frames;
    }
    let a = 0;
    for (const s of [...tl.media.filter(m => m.mime_type.startsWith('audio/')), ...tl.sources.filter(s => s.mime_type.startsWith('audio/'))]) {
      const frames = durations[s.url]; if (!frames) continue;
      out.push({ id: s.url, kind: 'audio', url: s.url, name: s.filename, from: a, frames, track: 1 }); a += frames;
    }
    return out;
  }, [tl, durations]);

  const total = Math.max(FPS, ...clips.map(c => c.from + c.frames));
  if (!tl) return <div className="mw-video-empty">Loading the timeline…</div>;
  return (
    <div className="mw-video">
      <div className="mw-video-stage">
        {clips.length ? (
          <Player component={Composition} inputProps={{ clips }} durationInFrames={total} fps={FPS} compositionWidth={1920} compositionHeight={1080}
            style={{ width: '100%', height: '100%' }} controls clickToPlay acknowledgeRemotionLicense />
        ) : <div className="mw-video-empty">No clips yet. Media the director makes and links to the story lands here in story order.</div>}
      </div>
      <div className="mw-tracks">
        {[{ n: 0, label: 'V1' }, { n: 1, label: 'A1' }].map(tr => (
          <div className="mw-track" key={tr.n}>
            <span className="mw-track-label">{tr.label}</span>
            <div className="mw-track-lane">
              {clips.filter(c => c.track === tr.n).map(c => (
                <div key={c.id} className={'mw-clip is-' + c.kind} style={{ left: `${(c.from / total) * 100}%`, width: `${(c.frames / total) * 100}%` }} title={c.name}>{c.name}</div>
              ))}
            </div>
          </div>
        ))}
        <div className="mw-track-time mw-muted">{(total / FPS).toFixed(1)}s · {clips.length} clip{clips.length === 1 ? '' : 's'}</div>
      </div>
    </div>
  );
}

function Composition({ clips }: { clips: Clip[] }) {
  return (
    <AbsoluteFill style={{ background: '#05070d' }}>
      {clips.map(c => (
        <Sequence key={c.id} from={c.from} durationInFrames={c.frames}>
          {c.kind === 'video' ? <OffthreadVideo src={c.url} /> : c.kind === 'image' ? <Img src={c.url} style={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <Audio src={c.url} />}
        </Sequence>
      ))}
    </AbsoluteFill>
  );
}
