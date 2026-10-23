import { useEffect, useState } from 'react';
import { engine, type Project } from '../lib/engine';

/** Use this project from another AI app or a terminal agent: the MCP config to paste. Everything stays on this computer. */
export function ConnectApps({ project, onClose }: { project: Project; onClose: () => void }) {
  const [json, setJson] = useState('');
  const [copied, setCopied] = useState(false);
  useEffect(() => { engine.mcpConfig(project.id).then(c => setJson(JSON.stringify(c, null, 2))).catch(e => setJson('// ' + e.message)); }, [project.id]);
  const copy = async () => { await navigator.clipboard.writeText(json); setCopied(true); setTimeout(() => setCopied(false), 1500); };
  return (
    <div className="mw-modal-back" onClick={onClose}>
      <div className="mw-modal is-wide" onClick={e => e.stopPropagation()} role="dialog" aria-label="Use from another AI app">
        <h3>Use this project from another AI app</h3>
        <p className="mw-muted">Add these two servers to any app or CLI that supports MCP (its "mcpServers" settings). They run on this computer and work on this project's folder; while Morpheus Wire has the project open, they go through the app so nothing is written twice.</p>
        <pre className="mw-code">{json || 'Loading…'}</pre>
        <div className="mw-actions">
          <button className="mw-btn mw-btn-primary" onClick={copy} disabled={!json}>{copied ? 'Copied' : 'Copy config'}</button>
          <button className="mw-btn" onClick={onClose}>Done</button>
        </div>
      </div>
    </div>
  );
}
