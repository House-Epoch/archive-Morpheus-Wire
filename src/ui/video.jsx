import React, { useEffect, useRef, useState } from 'react';
import { COLOR, chrLabel, kindOf } from './data.js';
import { PlayIcon, Preview, STATE_LABEL, assetName, clock } from './parts.jsx';

const PEOPLE_PLACES = new Set(['Characters', 'Places', 'Props']);
const TONE = { clip: 'is-good', rendering: 'is-accent', frame: 'is-amber', written: '' };
const DEFAULT_SEC = 5;

// The committed sequence: one V1 clip per CHR event in story order, as the desktop's Video tab lays it out. A clip is
// the event's current shot_render; one clip can cover a block of moments, and association_meta gives each moment its
// slice (clip_start_ms, clip_duration_ms). D1 and audio lanes appear once the core has an assembly contract.
export function VideoView({ story, previews, selection, onSelect, onShowNode, onExpired }) {
  const clips = story.events.map((e, i) => ({ e, i, m: story.stateOf.get(e.key) }));
  const seconds = clips.map(c => (c.m.clip_duration_ms ? c.m.clip_duration_ms / 1000 : DEFAULT_SEC));
  const sliceStart = i => (clips[i]?.m.clip_start_ms || 0) / 1000;
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));
  const total = seconds.reduce((a, b) => a + b, 0) || 1;
  const ready = clips.filter(c => c.m.clip);
  const onTimeline = new Set(ready.map(c => c.m.clip.asset_id));
  const loose = story.media.filter(a => kindOf(a) === 'video' && !onTimeline.has(a.asset_id));

  const [current, setCurrent] = useState(null);
  const [other, setOther] = useState(null);
  const [time, setTime] = useState(0);
  const videoRef = useRef(null), autoplay = useRef(false), sequence = useRef(false);
  const at = current ?? (ready.length ? ready[0].i : null);
  const playing = at !== null ? clips[at] : null;
  const otherAsset = other ? story.assets.get(other) : null;
  const shownAsset = otherAsset || playing?.m.clip || null;
  const url = shownAsset ? previews[shownAsset.asset_id] : null;
  const poster = clips.map(c => c.m.frame && previews[c.m.frame.asset_id]).find(Boolean);

  // Go to this moment's slice of the clip; when the next moment shares the clip and starts where this one ends, the
  // video just keeps playing.
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const start = otherAsset || at === null ? 0 : sliceStart(at);
    const seek = () => { if (Math.abs(video.currentTime - start) > 0.3) video.currentTime = start; };
    if (video.readyState > 0) seek(); else video.addEventListener('loadedmetadata', seek, { once: true });
    if (autoplay.current) { autoplay.current = false; void video.play().catch(() => {}); }
  }, [shownAsset?.asset_id, url, at, other]);
  const onTime = e => {
    const t = e.currentTarget.currentTime;
    if (otherAsset || at === null) { setTime(t); return; }
    setTime(Math.max(0, t - sliceStart(at)));
    // A shared clip runs past this moment: stop at the slice's end, or go on to the next moment in a sequence.
    if (clips[at].m.clip_duration_ms && t >= sliceStart(at) + seconds[at] - 0.05 && t < e.currentTarget.duration - 0.1) {
      if (sequence.current) next(); else e.currentTarget.pause();
    }
  };
  const play = (i, sequential = false) => { setOther(null); setCurrent(i); setTime(0); autoplay.current = true; sequence.current = sequential; };
  const next = () => {
    if (!sequence.current || at === null) return;
    const following = ready.find(c => c.i > at);
    if (following) play(following.i, true); else sequence.current = false;
  };
  const pick = c => {
    onSelect({ type: 'chr_event', key: c.e.key, asset_id: c.m.clip?.asset_id ?? null });
    if (c.m.clip) play(c.i);
  };

  const focusKey = selection?.type === 'chr_event' && story.indexOf.has(selection.key) ? selection.key : playing?.e.key;
  const focus = focusKey ? clips[story.indexOf.get(focusKey)] : null;
  const head = otherAsset ? 0 : Math.min(1, ((at !== null ? starts[at] : 0) + time) / total);
  const ticks = Array.from({ length: 7 }, (_, i) => (total * i) / 6);

  if (!clips.length && !loose.length) return <div className="scroll"><p className="sc-empty">The cut appears here once CHR events have clips.</p></div>;
  return (
    <div className="scroll">
      <div className="sc-stack">
        <div className="sc-player">
          {shownAsset && url ? (
            <video ref={videoRef} key={shownAsset.asset_id} src={url} poster={poster} controls playsInline preload="metadata" aria-label={assetName(shownAsset)}
              onTimeUpdate={onTime} onEnded={next} onError={() => onExpired(shownAsset.asset_id)} />
          ) : (
            <div className="sc-player-empty">
              {poster ? <img src={poster} alt="" /> : null}
              <span><PlayIcon size={22} />{shownAsset ? 'Preview loading' : 'No clips yet'}</span>
            </div>
          )}
          <div className="sc-player-bar">
            <span className="mono">{clock(otherAsset ? time : (at !== null ? starts[at] : 0) + time)} / {clock(otherAsset ? (otherAsset.duration_ms || 0) / 1000 : total)}</span>
            <span className="faint">{otherAsset ? 'Not on the timeline' : playing ? 'Clip · ' + chrLabel(playing.i + 1) : ''}</span>
            <span className="spacer" />
            <span className="mono faint">{ready.length} of {clips.length} clips</span>
            {ready.length ? <button type="button" className="sc-btn" onClick={() => play(ready[0].i, true)}>Play sequence</button> : null}
          </div>
        </div>

        {clips.length ? (
          <section className="sc-card sc-tracks" aria-label="Sequence">
            <div className="sc-track"><span /><div className="sc-ticks">{ticks.map((t, i) => <span key={i}>{clock(t)}</span>)}</div></div>
            <div className="sc-track-body">
              <div className="sc-track">
                <span className="sc-track-id">V1</span>
                <div className="sc-clips">
                  {clips.map(c => {
                    const frame = c.m.frame && previews[c.m.frame.asset_id];
                    const sel = focusKey === c.e.key;
                    return (
                      <button key={c.e.key} type="button" style={{ width: (seconds[c.i] / total) * 100 + '%' }} aria-pressed={sel}
                        className={'sc-clip is-' + c.m.state + (c.m.state === 'rendering' ? ' sc-stripe' : '') + (sel ? ' is-selected' : '')}
                        title={chrLabel(c.i + 1) + ': ' + c.e.label + (c.m.clip ? ' (click to play)' : '')}
                        aria-label={chrLabel(c.i + 1) + ', ' + STATE_LABEL[c.m.state] + ': ' + c.e.label} onClick={() => pick(c)}>
                        {frame ? <img src={frame} alt="" /> : null}
                        <span>{c.i + 1}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
              <span className="sc-playhead" aria-hidden="true" style={{ left: `calc(38px + (100% - 38px) * ${head})` }} />
            </div>
            <div className="legend" aria-hidden="true">
              <span><i style={{ borderColor: 'rgba(59,212,160,.6)', background: '#000' }} />Clip ready</span>
              <span><i className="sc-stripe" style={{ borderColor: 'rgba(101,211,255,.55)' }} />Rendering</span>
              <span><i style={{ borderColor: 'rgba(243,191,116,.55)', background: '#0d1622' }} />Frame only</span>
              <span><i style={{ borderColor: '#33404f', borderStyle: 'dashed' }} />Not made yet</span>
            </div>
          </section>
        ) : null}

        {focus ? (
          <div className="sc-clip-info">
            <div className="info">
              <span className="row"><b>{chrLabel(focus.i + 1)}</b><span className="mono faint">{clock(starts[focus.i])}–{clock(starts[focus.i] + seconds[focus.i])}</span>
                <span className={'sc-tag ' + TONE[focus.m.state]}>{STATE_LABEL[focus.m.state]}</span></span>
              <span className="sub">{focus.e.label}</span>
            </div>
            <div className="pg-chips">
              {[...story.adjacency.get(focus.e.key)].map(k => story.byKey.get(k)).filter(n => n && PEOPLE_PLACES.has(n.category)).slice(0, 4).map(n => (
                <button key={n.key} type="button" className="pg-chip" style={{ '--c': COLOR[n.category] }} onClick={() => onShowNode(n.key)}><i aria-hidden="true" />{n.label}</button>
              ))}
              <button type="button" className="sc-btn" onClick={() => onShowNode(focus.e.key)}>Show in Project</button>
            </div>
          </div>
        ) : null}

        {loose.length ? (
          <section className="sc-group">
            <h2 className="sc-eyebrow">Not on the timeline · {loose.length}</h2>
            <div className="sc-grid">
              {loose.map(a => (
                <button key={a.asset_id} type="button" className="sc-entity" aria-pressed={other === a.asset_id}
                  onClick={() => { setOther(a.asset_id); setCurrent(null); setTime(0); autoplay.current = true; onSelect({ type: 'media', asset_id: a.asset_id, label: assetName(a) }); }}>
                  <span className="sc-entity-media"><Preview asset={a} url={previews[a.asset_id]} label={assetName(a)} onExpired={onExpired} /></span>
                  <span className="sc-entity-text"><b>{assetName(a)}</b><span className="sc-when">{a.mime_type}</span></span>
                </button>
              ))}
            </div>
          </section>
        ) : null}
      </div>
    </div>
  );
}
