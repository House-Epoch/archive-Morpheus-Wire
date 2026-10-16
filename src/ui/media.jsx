import React, { useRef, useState } from 'react';
import { COLOR, chrLabel, kindOf } from './data.js';
import { Drawer, Icon, PointButton, Preview, ROLE_COLOR, assetName, roleLabel, useWidth } from './parts.jsx';

const KINDS = [['all', 'All'], ['image', 'Images'], ['video', 'Video'], ['audio', 'Audio']];
const GROUP = { image: 'Images', video: 'Video', audio: 'Audio' };
const ACCEPT = 'image/png,image/jpeg,image/webp,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg';
const PROVIDER = { higgsfield: 'Higgsfield', runway: 'Runway' };
// Where an asset came from: a provider's generation, or a file someone uploaded (every asset today).
const sourceOf = a => (a.source === 'generation' || a.provider ? PROVIDER[a.provider] || a.provider || 'Generated' : 'Your upload');
// generation_status from the job when the core sends it; otherwise the asset's own status.
function statusOf(a) {
  const s = a.generation_status || a.job_status;
  if (s === 'failed') return ['Failed', 'is-bad'];
  if (s && s !== 'completed') return [s[0].toUpperCase() + s.slice(1), 'is-accent'];
  return a.status === 'ready' ? ['Ready', 'is-good'] : ['Processing', 'is-accent'];
}
const when = a => (a.created_at ? a.created_at.slice(0, 16).replace('T', ' ') : null);
const bytes = n => (n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : n + ' B');

export function MediaView({ story, previews, selection, onSelect, onClear, onShowNode, onExpired, busy, onUpload, half }) {
  const rootRef = useRef(null), input = useRef(null);
  const width = useWidth(rootRef);
  const [kind, setKind] = useState('all');
  const [source, setSource] = useState('all');
  const [linked, setLinked] = useState('all');
  const [open, setOpen] = useState(null);
  const media = story.media.slice().sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''));
  const links = a => story.nodesOf.get(a.asset_id) || [];
  const byKind = k => media.filter(a => k === 'all' || kindOf(a) === k);
  const sources = [...new Set(media.map(sourceOf))];
  const pass = a => (kind === 'all' || kindOf(a) === kind) && (source === 'all' || sourceOf(a) === source)
    && (linked === 'all' || (linked === 'yes') === links(a).length > 0);
  const shown = media.filter(pass);
  const groups = kind === 'all' ? ['image', 'video', 'audio'].map(k => [k, shown.filter(a => kindOf(a) === k)]).filter(([, l]) => l.length) : [[kind, shown]];
  const asset = open ? story.assets.get(open) : null;
  const docked = Boolean(asset) && !half && width >= 900;
  const pick = a => { onSelect({ type: 'media', asset_id: a.asset_id, label: assetName(a) }); setOpen(a.asset_id); };

  return (
    <div ref={rootRef} className={'stage-wrap' + (asset ? ' has-drawer' : '') + (docked ? ' is-docked' : '') + (width && width < 760 ? ' is-narrow' : '')}>
      <div className="scroll">
        <div className="sc-stack">
          <div className="sc-toolbar">
            <div className="sc-segment" role="tablist" aria-label="Media type">
              {KINDS.map(([id, label]) => (
                <button key={id} type="button" role="tab" aria-selected={kind === id} onClick={() => setKind(id)}>{label} <span>{byKind(id).length}</span></button>
              ))}
            </div>
            <button type="button" className="sc-btn is-primary" disabled={busy} onClick={() => input.current?.click()}><Icon name="upload" size={14} />Upload</button>
            <input ref={input} type="file" hidden accept={ACCEPT} onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onUpload(f); }} />
          </div>
          <div className="sc-pills" role="group" aria-label="Filter media">
            {sources.length > 1 ? <>
              <button type="button" aria-pressed={source === 'all'} onClick={() => setSource('all')}>Any source <span>{media.length}</span></button>
              {sources.map(s => <button key={s} type="button" aria-pressed={source === s} onClick={() => setSource(s)}>{s} <span>{media.filter(a => sourceOf(a) === s).length}</span></button>)}
              <hr aria-hidden="true" />
            </> : null}
            <button type="button" aria-pressed={linked === 'all'} onClick={() => setLinked('all')}>Any node</button>
            <button type="button" aria-pressed={linked === 'yes'} onClick={() => setLinked('yes')}>On a node <span>{media.filter(a => links(a).length).length}</span></button>
            <button type="button" aria-pressed={linked === 'no'} onClick={() => setLinked('no')}>Not linked <span>{media.filter(a => !links(a).length).length}</span></button>
          </div>
          {!media.length ? <p className="sc-empty">No media yet. Upload a file, or ask the agent to make images and clips with Higgsfield or Runway.</p>
            : !shown.length ? <p className="sc-empty">Nothing matches these filters.</p> : null}
          {groups.map(([k, list]) => (
            <section key={k} className="sc-group">
              <h2 className="sc-eyebrow">{GROUP[k] || k} · {list.length}</h2>
              <div className="sc-grid">
                {list.map(a => {
                  const [status, tone] = statusOf(a);
                  const on = selection?.type === 'media' && selection.asset_id === a.asset_id;
                  return (
                    <button key={a.asset_id} type="button" className="sc-entity" aria-pressed={on} onClick={() => pick(a)}>
                      <span className="sc-entity-media">
                        <span className={'sc-badge' + (sourceOf(a) === 'Your upload' ? ' is-yours' : '')}>{sourceOf(a)}</span>
                        <span className={'sc-tag ' + tone}>{status}</span>
                        <Preview asset={a} url={previews[a.asset_id]} label={assetName(a)} onExpired={onExpired} />
                      </span>
                      <span className="sc-entity-text">
                        <b>{assetName(a)}</b>
                        <span className="sc-links">
                          {links(a).length ? links(a).slice(0, 3).map(l => {
                            const n = story.byKey.get(l.key);
                            const index = story.indexOf.get(l.key);
                            return <span key={l.key + l.role} className={'sc-link' + (l.is_stale ? ' is-stale' : '')} style={{ '--c': index !== undefined ? '#ff7eb6' : COLOR[n.category] }}><i aria-hidden="true" />{index !== undefined ? chrLabel(index + 1) : n.label}{l.is_stale ? ' · stale' : ''}</span>;
                          }) : <span className="sc-link" style={{ '--c': '#4a5869' }}><i aria-hidden="true" />Not linked</span>}
                          {links(a).length > 3 ? <span className="sc-link">+{links(a).length - 3}</span> : null}
                        </span>
                        <span className="sc-when">{when(a) || a.mime_type + ' · ' + bytes(a.size)}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      </div>
      {asset ? (
        <Drawer kind={GROUP[kindOf(asset)] ? GROUP[kindOf(asset)].replace(/s$/, '') : 'Media'} color="#65d3ff" title={assetName(asset)} bodyKey={asset.asset_id}
          meta={'asset ' + asset.asset_id.slice(0, 8) + ' · ' + asset.mime_type} onClose={() => setOpen(null)}
          foot={<PointButton on={selection?.type === 'media' && selection.asset_id === asset.asset_id} onPoint={() => pick(asset)} onClear={onClear} />}>
          <div className="pg-media"><Preview asset={asset} url={previews[asset.asset_id]} label={assetName(asset)} controls onExpired={onExpired} /></div>
          <section>
            <h3>Linked to</h3>
            {links(asset).length ? (
              <div className="pg-chips">
                {links(asset).map(l => {
                  const n = story.byKey.get(l.key), index = story.indexOf.get(l.key);
                  return (
                    <button key={l.key + l.role} type="button" className="pg-chip" style={{ '--c': index !== undefined ? '#ff7eb6' : COLOR[n.category] }} onClick={() => onShowNode(l.key)}>
                      <i aria-hidden="true" />{index !== undefined ? chrLabel(index + 1) + ' · ' + n.label : n.label}
                      <small style={{ color: ROLE_COLOR[l.role] }}>{roleLabel(l.role)}{l.is_primary_thumbnail ? ' ★' : ''}{l.is_stale ? ' · stale' : ''}</small>
                    </button>
                  );
                })}
              </div>
            ) : <p>Not linked to a node. Ask the agent to link it, with this asset selected.</p>}
          </section>
          <section>
            <h3>Details</h3>
            <dl className="pg-kv">
              <dt>asset</dt><dd className="mono">{asset.asset_id}</dd>
              <dt>type</dt><dd className="mono">{asset.mime_type}</dd>
              <dt>size</dt><dd className="mono">{bytes(asset.size)}{asset.width ? ' · ' + asset.width + '×' + asset.height : ''}{asset.duration_ms ? ' · ' + (asset.duration_ms / 1000).toFixed(1) + 's' : ''}</dd>
              <dt>status</dt><dd><span className={'sc-tag ' + statusOf(asset)[1]}>{statusOf(asset)[0]}</span></dd>
              <dt>source</dt><dd>{sourceOf(asset)}</dd>
              {when(asset) ? <><dt>created</dt><dd className="mono">{when(asset)}</dd></> : null}
              {asset.sha256 ? <><dt>sha256</dt><dd className="mono">{asset.sha256}</dd></> : null}
            </dl>
          </section>
          <section>
            <h3>Generation receipt</h3>
            {asset.job_id || asset.provider_job_id ? (
              <dl className="pg-kv">
                <dt>provider</dt><dd>{sourceOf(asset)}</dd>
                {asset.provider_job_id ? <><dt>job</dt><dd className="mono">{asset.provider_job_id}</dd></> : null}
                {asset.job_id ? <><dt>receipt</dt><dd className="mono">{asset.job_id}</dd></> : null}
                {asset.generated_from ? <><dt>made from</dt><dd className="mono">{asset.generated_from.cid} v{asset.generated_from.version}</dd></> : null}
              </dl>
            ) : <p>{sourceOf(asset) === 'Your upload' ? 'An uploaded file; there is no generation receipt.' : 'The receipt shows here once the core reports its job.'}</p>}
          </section>
        </Drawer>
      ) : null}
    </div>
  );
}
