import React, { useEffect, useRef, useState } from 'react';
import { COLOR, chrLabel, kindOf } from './data.js';
import { Icon, PlayIcon, Preview, STATE_COLOR, STATE_LABEL, assetName, clock } from './parts.jsx';

const PEOPLE_PLACES = new Set(['Characters', 'Places', 'Props']);
const TONE = { clip: 'is-good', rendering: 'is-accent', frame: 'is-amber', written: '' };
const DEFAULT_SEC = 5;

// The committed sequence, one V1 clip per CHR event in story order, laid out like the Project graph: a large viewer,
// and under it one solid bar for the whole cut with a dot per CHR event. Drag the bar to scrub through the sequence;
// tap the timestamp to pin that moment to the chat (it goes out as model context with the selection, like a node).
// A clip can cover a block of moments; association_meta gives each moment its slice (clip_start_ms, clip_duration_ms).
export function VideoView({ story, previews, selection, onSelect, onShowNode, onExpired }) {
  const clips = story.events.map((e, i) => ({ e, i, m: story.stateOf.get(e.key) }));
  const seconds = clips.map(c => (c.m.clip_duration_ms ? c.m.clip_duration_ms / 1000 : DEFAULT_SEC));
  const sliceStart = i => (clips[i]?.m.clip_start_ms || 0) / 1000;
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));
  const total = seconds.reduce((a, b) => a + b, 0) || 1;
  const ready = clips.filter(c => c.m.clip);
  const onTimeline = new Set(ready.map(c => c.m.clip.asset_id));
  const loose = story.media.filter(a => kindOf(a) === 'video' && !onTimeline.has(a.asset_id));
  const indexAt = t => { let i = 0; while (i < clips.length - 1 && starts[i + 1] <= t) i++; return i; };

  const [current, setCurrent] = useState(null);
  const [other, setOther] = useState(null);
  const [time, setTime] = useState(0);
  const videoRef = useRef(null), autoplay = useRef(false), sequence = useRef(false), seekTo = useRef(0);
  const at = current ?? (ready.length ? ready[0].i : clips.length ? 0 : null);
  const playing = at !== null ? clips[at] : null;
  const otherAsset = other ? story.assets.get(other) : null;
  const shownAsset = otherAsset || playing?.m.clip || null;
  const url = shownAsset ? previews[shownAsset.asset_id] : null;
  // With no clip yet, the moment shows its frame, or any image linked to it.
  const still = playing && !otherAsset && !playing.m.clip ? (playing.m.frame && kindOf(playing.m.frame) === 'image' ? playing.m.frame : story.imageOf?.(playing.e.key)) : null;
  const stillUrl = still ? previews[still.asset_id] : null;
  const poster = clips.map(c => c.m.frame && previews[c.m.frame.asset_id]).find(Boolean);

  // Go to this moment's slice of the clip (plus where the bar was dragged to); when the next moment shares the clip
  // and starts where this one ends, the video just keeps playing.
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const start = (otherAsset || at === null ? 0 : sliceStart(at)) + seekTo.current;
    seekTo.current = 0;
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
  // Scrub: a point on the bar is a moment and an offset into it.
  const scrubTo = t => {
    const i = indexAt(Math.max(0, Math.min(total - 0.01, t)));
    const offset = Math.max(0, t - starts[i]);
    setOther(null);
    if (i !== at) { seekTo.current = offset; setCurrent(i); setTime(offset); }
    else { setTime(offset); const v = videoRef.current; if (v) v.currentTime = sliceStart(i) + offset; }
  };

  const global = otherAsset ? time : (at !== null ? starts[at] : 0) + time;
  // Pin: the moment, its clip and the time, as the chat's context.
  const pin = () => {
    if (otherAsset) { onSelect({ type: 'media', asset_id: otherAsset.asset_id, label: assetName(otherAsset), time_ms: Math.round(time * 1000) }); return; }
    if (!playing) return;
    onSelect({ type: 'chr_event', key: playing.e.key, asset_id: playing.m.clip?.asset_id ?? null, time_ms: Math.round(global * 1000), offset_ms: Math.round(time * 1000) });
  };
  const pinnedAt = selection?.time_ms != null && !otherAsset ? selection.time_ms / 1000 : null;
  const pinnedHere = selection?.time_ms != null && (otherAsset ? selection.asset_id === otherAsset.asset_id : selection.key === playing?.e.key)
    && Math.abs(selection.time_ms / 1000 - (otherAsset ? time : global)) < 0.5;

  const focus = playing;
  if (!clips.length && !loose.length) return <div className="scroll"><p className="sc-empty">The cut appears here once CHR events have clips.</p></div>;
  return (
    <div className="vt">
      <div className="vt-stage">
        <div className="sc-player vt-player">
          {shownAsset && url ? (
            <video ref={videoRef} key={shownAsset.asset_id} src={url} poster={poster} controls playsInline preload="metadata" aria-label={assetName(shownAsset)}
              onTimeUpdate={onTime} onEnded={next} onError={() => onExpired(shownAsset.asset_id)} />
          ) : (
            <div className="sc-player-empty">
              {stillUrl || poster ? <img src={stillUrl || poster} alt="" style={stillUrl ? { opacity: 1, objectFit: 'contain' } : undefined} /> : null}
              {stillUrl ? null : <span><PlayIcon size={22} />{shownAsset ? 'Preview loading' : playing ? STATE_LABEL[playing.m.state] + ' · no clip yet' : 'No clips yet'}</span>}
            </div>
          )}
        </div>

        <div className="vt-meta">
          <button type="button" className={'vt-stamp' + (pinnedHere ? ' is-pinned' : '')} onClick={pin}
            aria-label={'Pin ' + clock(otherAsset ? time : global) + (playing && !otherAsset ? ', ' + chrLabel(playing.i + 1) : '') + ' to the chat'}
            title="Pin this moment to the chat">
            <Icon name="target" size={14} /><span className="mono">{clock(otherAsset ? time : global)}</span><span className="faint mono">/ {clock(otherAsset ? (otherAsset.duration_ms || 0) / 1000 : total)}</span>
          </button>
          {focus && !otherAsset ? (
            <span className="vt-now"><b>{chrLabel(focus.i + 1)}</b><span className={'sc-tag ' + TONE[focus.m.state]}>{STATE_LABEL[focus.m.state]}</span><span className="sub">{focus.e.label}</span></span>
          ) : <span className="vt-now faint">{otherAsset ? 'Not on the timeline · ' + assetName(otherAsset) : ''}</span>}
          <span className="spacer" />
          {ready.length ? <button type="button" className="sc-btn" onClick={() => play(ready[0].i, true)}>Play sequence</button> : null}
        </div>

        {focus && !otherAsset ? (
          <div className="pg-chips vt-chips">
            {[...story.adjacency.get(focus.e.key)].map(k => story.byKey.get(k)).filter(n => n && PEOPLE_PLACES.has(n.category)).slice(0, 5).map(n => (
              <button key={n.key} type="button" className="pg-chip" style={{ '--c': COLOR[n.category] }} onClick={() => onShowNode(n.key)}><i aria-hidden="true" />{n.label}</button>
            ))}
            <button type="button" className="sc-btn" onClick={() => onShowNode(focus.e.key)}>Show in Project</button>
          </div>
        ) : null}

        {loose.length ? (
          <section className="sc-group vt-loose">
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

      {clips.length ? (
        <CutBar clips={clips} starts={starts} seconds={seconds} total={total} head={otherAsset ? null : global} pinned={pinnedAt}
          onScrub={scrubTo} onPin={pin} />
      ) : null}
    </div>
  );
}

// The cut as one solid bar: a dot per CHR event, coloured by how far it has got (written, frame, rendering, clip),
// placed at its time in the sequence. Press anywhere and drag to scrub; the white dot is the playhead and the ring
// is the moment pinned to the chat. Arrows step a second, Page keys a moment, Enter pins the playhead.
function CutBar({ clips, starts, seconds, total, head, pinned, onScrub, onPin }) {
  const ref = useRef(null);
  const drag = useRef(false);
  const tAt = e => { const r = ref.current.getBoundingClientRect(); return ((e.clientX - r.left) / r.width) * total; };
  const down = e => { if (e.button !== 0) return; drag.current = true; e.currentTarget.setPointerCapture?.(e.pointerId); onScrub(tAt(e)); };
  const move = e => { if (drag.current) onScrub(tAt(e)); };
  const up = () => { drag.current = false; };
  const now = head ?? 0;
  const key = e => {
    const i = clips.findIndex((_, j) => starts[j] + seconds[j] > now);
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (by) { e.preventDefault(); onScrub(now + by); }
    else if (e.key === 'PageDown') { e.preventDefault(); onScrub(starts[Math.min(clips.length - 1, i + 1)]); }
    else if (e.key === 'PageUp') { e.preventDefault(); onScrub(starts[Math.max(0, i - 1)]); }
    else if (e.key === 'Home') { e.preventDefault(); onScrub(0); }
    else if (e.key === 'End') { e.preventDefault(); onScrub(total - 0.01); }
    else if (e.key === 'Enter') { e.preventDefault(); onPin(); }
  };
  const pct = t => (t / total) * 100 + '%';
  return (
    <div className="pg-scope vt-cut">
      <span className="pg-scope-label mono">0:00</span>
      <div ref={ref} className="pg-scope-bar" role="slider" tabIndex={0} aria-label="The cut: drag to scrub, Enter pins the moment to the chat"
        aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)} aria-valuetext={clock(now)}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key}>
        {clips.map(c => (
          <span key={c.e.key} className="pg-scope-tick" title={chrLabel(c.i + 1)} style={{ left: pct(starts[c.i] + seconds[c.i] / 2), '--s': STATE_COLOR[c.m.state] }} />
        ))}
        <span className="pg-scope-window" style={{ left: 0, width: pct(now) }} />
        {pinned != null ? <span className="vt-pin" style={{ left: pct(pinned) }} aria-hidden="true" /> : null}
        {head != null ? <span className="vt-head" style={{ left: pct(head) }} aria-hidden="true" /> : null}
      </div>
      <span className="pg-scope-label mono">{clock(total)}</span>
    </div>
  );
}
