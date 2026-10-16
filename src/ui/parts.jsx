import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { kindOf } from './data.js';

// Stroke icons drawn like the desktop's lucide set.
const PATHS = {
  left: 'M15 6l-6 6 6 6', right: 'M9 6l6 6-6 6', up: 'M6 15l6-6 6 6', down: 'M6 9l6 6 6-6',
  x: 'M6 6l12 12M18 6L6 18', minus: 'M5 12h14', plus: 'M5 12h14M12 5v14',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6',
  eyeOff: 'M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.2M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6',
  target: 'M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16M12 2v4M12 18v4M2 12h4M18 12h4',
  fit: 'M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14M12 10a2 2 0 1 0 0 4a2 2 0 1 0 0-4',
  upload: 'M12 16V4M7 9l5-5 5 5M5 20h14',
  wave: 'M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2',
  half: 'M4 5h16v14H4zM12 5v14', search: 'M11 4a7 7 0 1 0 0 14a7 7 0 1 0 0-14M16 16l5 5', book: 'M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 21V5M8 7h7', map: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15', gear: 'M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1', expand: 'M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7', dock: 'M4 5h16v14H4zM15 5v14',
};
export const Icon = ({ name, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
);
export const PlayIcon = ({ size = 22 }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z" /></svg>;

export const pad2 = n => String(n).padStart(2, '0');
export const clock = seconds => { const s = Math.max(0, Math.round(seconds)); return Math.floor(s / 60) + ':' + pad2(s % 60); };
export const STATE_COLOR = { written: 'rgba(255,126,182,0.6)', frame: '#8df0ff', rendering: '#f3bf74', clip: '#3bd4a0' };
export const STATE_LABEL = { written: 'Written', frame: 'Frame', rendering: 'Rendering', clip: 'Clip' };
export const ROLE_COLOR = {
  thumbnail: '#a8eeff', reference: '#f3bf74', style_guide: '#9b85ff', director_board: '#8df0ff', board_cell: '#c9d6ff', shot_render: '#3bd4a0', audio_track: '#a4b5c8',
};
export const roleLabel = (role, meta) => (meta?.cell_label ? meta.cell_label : role.replace(/_/g, ' '));
export const assetName = a => a?.metadata?.name || a?.name || (a ? kindOf(a) + ' · ' + a.asset_id.slice(0, 8) : '');

// Size of an element, kept current as the host resizes the frame.
export function useSize(ref) {
  const [size, setSize] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    if (!ref.current) return undefined;
    setSize({ w: ref.current.clientWidth, h: ref.current.clientHeight });
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => setSize({ w: Math.floor(entry.contentRect.width), h: Math.floor(entry.contentRect.height) }));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);
  return size;
}
export const useWidth = ref => useSize(ref).w;

// An asset's picture, clip or sound. A signed URL that has expired is refreshed once through onExpired.
export function Preview({ asset, url, label, controls = false, onExpired }) {
  const tried = useRef(null);
  if (!asset) return <span className="sub">No media</span>;
  if (asset.status !== 'ready') return <span className="sub">Still processing</span>;
  if (!url) return <span className="sub">Preview loading</span>;
  const expired = () => { if (tried.current !== url) { tried.current = url; onExpired?.(asset.asset_id); } };
  const kind = kindOf(asset);
  if (kind === 'image') return <img src={url} alt={label} onError={expired} draggable={false} />;
  if (kind === 'video') return <video src={url} muted={!controls} controls={controls} playsInline preload="metadata" aria-label={label} onError={expired} />;
  return controls ? <audio src={url} controls aria-label={label} onError={expired} /> : <span className="sc-wave-icon"><Icon name="wave" size={40} /></span>;
}

// The desktop's overlay card (pg-overlay). Closes with ×, Escape, or a swipe to the right.
export function Drawer({ kind, color, meta, title, onClose, foot, children, bodyKey }) {
  const [dx, setDx] = useState(0);
  const start = useRef(null);
  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  const begin = e => { if (e.pointerType === 'touch') start.current = e.clientX; };
  const end = () => { if (start.current === null) return; if (dx > 80) onClose(); start.current = null; setDx(0); };
  return (
    <aside className="pg-overlay" role="dialog" aria-label={title} style={dx ? { transform: `translateX(${dx}px)`, animation: 'none' } : undefined}
      onPointerDown={begin} onPointerMove={e => { if (start.current !== null) setDx(Math.max(0, e.clientX - start.current)); }} onPointerUp={end} onPointerCancel={end}>
      <header className="pg-ov-head">
        <div>
          <p className="pg-ov-badges">
            <span className="pg-ov-kind" style={{ '--c': color }}><i aria-hidden="true" />{kind}</span>
            {meta ? <span className="pg-ov-meta">{meta}</span> : null}
          </p>
          <h2>{title}</h2>
        </div>
        <button type="button" className="pg-icon" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
      </header>
      <div className="pg-ov-body" key={bodyKey}>{children}</div>
      {foot ? <footer className="pg-ov-foot">{foot}</footer> : null}
    </aside>
  );
}

// The desktop's "Point the director at this", for the host chat. Selecting never writes anything.
export function PointButton({ on, onPoint, onClear }) {
  return (
    <button type="button" className={'pg-point' + (on ? ' is-on' : '')} aria-pressed={on} onClick={on ? onClear : onPoint}>
      <Icon name="target" size={15} />{on ? 'The chat is looking at this' : 'Point the chat at this'}
    </button>
  );
}

// Canonical field values as plain text.
export function fieldText(value) {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value) && value.every(v => typeof v !== 'object')) return value.join(', ');
  const text = JSON.stringify(value);
  return text.length > 240 ? text.slice(0, 237) + '…' : text;
}
