import { useEffect, useState } from 'react';
import type { Services } from './CloudConnectors';

type Node = { cid: string; type?: string; fields?: Record<string, unknown>; body?: string };
type Snapshot = {
  project: { id: string; name: string; revision: number; updated_at: string };
  documents: { path: string; revision: number; mime_type: string; bytes: number }[];
  nodes: Node[]; edges: { from_cid: string; to_cid: string; type?: string }[];
  media: { asset_id: string; mime_type: string; status: string; metadata?: { name?: string } }[];
  previews: Record<string, string>;
};

const GROUPS: [string, string[]][] = [['Cast', ['cast']], ['Places', ['loc', 'subloc']], ['Props', ['prop']], ['Story', ['scene', 'beat', 'chr', 'arc']]];
const label = (n: Node) => String(n.fields?.name ?? n.fields?.title ?? n.cid);

/** Read-only project view: where an agent's receipt link ("open") lands. */
export function Workspace({ services, token, project, service }: { services: Services; token: string; project: string | null; service: string | null }) {
  const origin = [services.mcp, services.sdk].find(s => s && s.pluginOrigin === service)?.pluginOrigin ?? services.mcp.pluginOrigin;
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!project || !/^[0-9a-f-]{36}$/i.test(project)) { setError('This link does not name a project.'); return; }
    const controller = new AbortController();
    fetch(origin + '/portal/workspace/' + project, { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store', referrerPolicy: 'no-referrer', signal: controller.signal })
      .then(async r => { const d = await r.json(); if (!r.ok) throw Error(d.error === 'not_found' ? 'That project is not in your account.' : d.error || 'Unable to open the project.'); setSnap(d); })
      .catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : String(e)); });
    return () => controller.abort();
  }, [origin, project, token]);

  if (error) return <p role="alert" className="splash-error">{error}</p>;
  if (!snap) return <p role="status" className="splash-hint">Opening the project…</p>;
  const assets = new Map(snap.media.map(a => [a.asset_id, a]));
  const image = (n: Node) => {
    const id = typeof n.fields?.media_id === 'string' ? n.fields.media_id : null;
    const a = id ? assets.get(id) : null;
    return a && a.mime_type.startsWith('image/') ? snap.previews[a.asset_id] : null;
  };
  return (
    <div className="cloud-connectors cc-workspace" data-testid="workspace">
      <header className="cc-head">
        <p className="cc-eyebrow">Project</p>
        <h2 className="cc-title">{snap.project.name}</h2>
        <p className="cc-lede">Revision {snap.project.revision} · {snap.nodes.length} nodes · {snap.edges.length} links · {snap.media.length} media · {snap.documents.length} documents</p>
      </header>
      {GROUPS.map(([title, types]) => {
        const items = snap.nodes.filter(n => types.includes(String(n.type)));
        if (!items.length) return null;
        return (
          <section key={title} aria-label={title}>
            <h3 className="cc-group">{title} · {items.length}</h3>
            <div className="cc-cards">
              {items.map(n => {
                const src = image(n);
                return (
                  <figure key={n.cid} className="cc-card">
                    <div className="cc-frame">{src ? <img src={src} alt={label(n)} /> : <span aria-hidden="true">{label(n).slice(0, 1)}</span>}</div>
                    <figcaption><b>{label(n)}</b><small>{n.cid}</small></figcaption>
                  </figure>
                );
              })}
            </div>
          </section>
        );
      })}
      <section aria-label="Documents">
        <h3 className="cc-group">Documents · {snap.documents.length}</h3>
        <div className="cc-table-wrap"><table className="cc-table"><thead><tr><th scope="col">Path</th><th scope="col">Revision</th><th scope="col">Type</th></tr></thead>
          <tbody>{snap.documents.map(d => <tr key={d.path}><th scope="row">{d.path}</th><td>{d.revision}</td><td>{d.mime_type}</td></tr>)}</tbody></table></div>
      </section>
      <p className="splash-hint is-quiet">Read-only. Open the project in ChatGPT or Claude for the full workspace, or ask your agent to change it.</p>
    </div>
  );
}
