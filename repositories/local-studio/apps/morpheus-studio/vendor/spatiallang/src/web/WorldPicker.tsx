import React, { useEffect, useState } from 'react';
import { Globe, Plus } from 'lucide-react';

interface WorldCard {
  id: string;
  name: string;
  title: string;
  dir: string;
  places: number;
  scenes: number;
  updatedAt: string | null;
  snapshot: string | null;
  current: boolean;
}

const when = (iso: string | null) => {
  if (!iso) return 'Not saved yet';
  const d = new Date(iso);
  return `Updated ${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} ${d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`;
};

/** Every world (project) as a card; open one, or start a new one */
export default function WorldPicker({ onOpen }: { onOpen: (id: string) => void }) {
  const [worlds, setWorlds] = useState<WorldCard[] | null>(null);
  const [error, setError] = useState<string>();
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch('/api/worlds')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((data) => setWorlds(data.worlds))
      .catch(() => setError('Can’t reach the worlds. Start the dev server with npx vite, then reload this page.'));
  }, []);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    const res = await fetch('/api/worlds', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'create', name }),
    }).then((r) => r.json()).catch(() => null);
    setBusy(false);
    if (res?.ok) onOpen(res.world.id);
    else setError(res?.error ?? 'Couldn’t create the world.');
  };

  return (
    <div className="picker">
      <header className="bar">
        <span className="brand">SpatialLang</span>
        <span className="picker-title">Worlds</span>
      </header>
      <main className="picker-body">
        {error && <p className="notice">{error}</p>}
        {!worlds && !error && <p className="notice">Loading worlds…</p>}
        {worlds && (
          <ul className="world-grid">
            {worlds.map((w) => (
              <li key={w.id}>
                <button className="world-card" onClick={() => onOpen(w.id)} aria-current={w.current}>
                  <span className="world-thumb">
                    {w.snapshot ? <img src={`/api/worlds/snapshot?world=${encodeURIComponent(w.id)}`} alt="" /> : <Globe size={34} aria-hidden="true" />}
                  </span>
                  <span className="world-name">{w.title}</span>
                  <span className="world-meta">
                    {w.places} {w.places === 1 ? 'place' : 'places'}, {w.scenes} {w.scenes === 1 ? 'scene' : 'scenes'}
                  </span>
                  <span className="world-meta">{when(w.updatedAt)}</span>
                  <span className="world-dir">{w.dir === '.' ? 'Main world' : w.dir}</span>
                  {w.current && <span className="world-current">Current</span>}
                </button>
              </li>
            ))}
            <li>
              <form className="world-card world-new" onSubmit={create}>
                <span className="world-thumb">
                  <Plus size={30} aria-hidden="true" />
                </span>
                <label className="world-name" htmlFor="new-world">
                  New world
                </label>
                <input id="new-world" className="world-input" placeholder="Name it" value={name} onChange={(e) => setName(e.target.value)} />
                <button className="key" type="submit" disabled={!name.trim() || busy}>
                  Create
                </button>
              </form>
            </li>
          </ul>
        )}
      </main>
    </div>
  );
}
