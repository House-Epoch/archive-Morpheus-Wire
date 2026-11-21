import React, { useEffect, useMemo, useRef, useState } from 'react';
import { CoverStandIn } from './cover/CoverStandIn';
import { Icon } from './parts.jsx';

// The project library, as a streaming app's home: the project you are most likely to continue as a hero, then rows
// of 2:3 cover tiles you scroll sideways — Continue, your own categories, and everything. Tap a tile to open it;
// the + tile starts a new project. A project's cover is its generated cover image (ask the chat "make my cover
// image"); until it has one, its own seeded stand-in art. Categories are kept in this browser for now.
const SORTS = [['recent', 'Recently updated'], ['name', 'Name A–Z'], ['oldest', 'Oldest first']];
const shelfStore = {
  get: () => { try { const v = JSON.parse(localStorage.getItem('mw-shelves') || '{}'); return v && typeof v === 'object' ? v : {}; } catch { return {}; } },
  set: v => { try { localStorage.setItem('mw-shelves', JSON.stringify(v)); } catch { /* storage may be blocked */ } },
};
const when = p => new Date(p.updated_at || 0).getTime();
function ago(t) {
  if (!t) return '';
  const m = Math.round((Date.now() - t) / 60000);
  if (m < 2) return 'just now';
  if (m < 60) return m + 'm ago';
  const h = Math.round(m / 60);
  if (h < 24) return h + 'h ago';
  const d = Math.round(h / 24);
  return d < 30 ? d + 'd ago' : new Date(t).toLocaleDateString();
}

function Cover({ project, still, title }) {
  const src = project.cover_url || null;
  const [failed, setFailed] = useState(null);
  if (!src || failed === src) return <CoverStandIn seed={project.id} title={title ? project.name : undefined} still={still} />;
  return <img src={src} alt="" loading="lazy" draggable={false} onError={() => setFailed(src)} />;
}

function Tile({ project, last, shelves, onOpen, onShelf }) {
  const [menu, setMenu] = useState(false);
  return (
    <div className="lb-item">
      <button type="button" className="lb-tile" onClick={() => onOpen(project.id)} aria-label={'Open ' + project.name}>
        <Cover project={project} title={!project.cover_url} />
        {last ? <span className="lb-badge">Last opened</span> : null}
      </button>
      <div className="lb-caption">
        <div><strong title={project.name}>{project.name}</strong><span>Revision {project.revision}{project.updated_at ? ' · ' + ago(when(project)) : ''}</span></div>
        <div className="lb-more">
          <button type="button" className="round" aria-label={'Categories for ' + project.name} aria-expanded={menu} onClick={() => setMenu(m => !m)}><Icon name="plus" size={14} /></button>
          {menu ? (
            <div className="menu lb-menu" role="menu" onMouseLeave={() => setMenu(false)}>
              {Object.keys(shelves).length ? Object.keys(shelves).map(name => (
                <button key={name} type="button" role="menuitemcheckbox" aria-checked={shelves[name].includes(project.id)} onClick={() => onShelf(name, project.id)}>{name}</button>
              )) : <span className="lb-menu-empty">Make a category first: + Category</span>}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Row({ title, items, children, ...tile }) {
  if (!items.length && !children) return null;
  return (
    <section className="lb-row" aria-label={title}>
      <h2>{title} <span>{items.length}</span></h2>
      <div className="lb-scroll">
        {children}
        {items.map(p => <Tile key={p.id} project={p} {...tile} />)}
      </div>
    </section>
  );
}

export function Library({ projects, busy, lastId, compact, bound, onOpen, onCreate, onAll, onUnbind }) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState('recent');
  const [shelves, setShelves] = useState(shelfStore.get);
  const [making, setMaking] = useState(null); // 'project' | 'category' | null
  const [name, setName] = useState('');
  const inputRef = useRef(null);
  useEffect(() => { if (making) inputRef.current?.focus(); }, [making]);
  const saveShelves = next => { setShelves(next); shelfStore.set(next); };
  const toggleShelf = (shelf, id) => saveShelves({ ...shelves, [shelf]: shelves[shelf].includes(id) ? shelves[shelf].filter(x => x !== id) : [...shelves[shelf], id] });

  const list = useMemo(() => {
    const q = query.trim().toLowerCase();
    const by = { recent: (a, b) => when(b) - when(a), name: (a, b) => a.name.localeCompare(b.name), oldest: (a, b) => when(a) - when(b) };
    return projects.filter(p => !q || p.name.toLowerCase().includes(q)).sort(by[sort]);
  }, [projects, query, sort]);
  const recent = [...projects].sort((a, b) => when(b) - when(a));
  const hero = projects.find(p => p.id === lastId) || recent[0] || null;
  const tile = { last: false, shelves, onOpen, onShelf: toggleShelf };
  const submit = e => {
    e.preventDefault();
    const v = name.trim();
    if (!v) return;
    if (making === 'category') { if (!shelves[v]) saveShelves({ ...shelves, [v]: [] }); }
    else onCreate(v);
    setName(''); setMaking(null);
  };
  const newTile = (
    <div className="lb-item">
      <button type="button" className="lb-tile lb-new" onClick={() => setMaking('project')} disabled={busy}>
        <span><Icon name="plus" size={22} /></span>New project
      </button>
    </div>
  );

  // The project this conversation is tied to (the chat keeps using it): say so, with a way back in and a way out.
  const working = bound ? (
    <div className="lb-working" role="status">
      <span className="faint">This chat is working on</span><b>{bound.name || 'a project'}</b>
      <span className="spacer" />
      <button type="button" className="sc-btn" onClick={() => onOpen(bound.id)}>Continue</button>
      {onUnbind ? <button type="button" className="sc-btn" onClick={onUnbind}>Clear</button> : null}
    </div>
  ) : null;

  // In the chat: the hero and one row; everything else opens in the full view.
  if (compact) {
    return (
      <div className="lb is-compact">
        <h2 className="lb-title">Your projects <span>{projects.length}</span></h2>
        {working}
        <div className="lb-scroll">{newTile}{recent.slice(0, 8).map(p => <Tile key={p.id} project={p} {...tile} last={p.id === lastId} />)}</div>
        {making ? <MakeForm making={making} name={name} setName={setName} inputRef={inputRef} busy={busy} onSubmit={submit} onCancel={() => setMaking(null)} /> : null}
        {projects.length > 8 && onAll ? <button type="button" className="sc-btn" onClick={onAll}>All {projects.length} projects</button> : null}
      </div>
    );
  }
  return (
    <div className="lb">
      {hero && !query ? (
        <section className="lb-hero" aria-label="Continue">
          <div className="lb-hero-backdrop"><Cover project={hero} still /></div>
          <div className="lb-hero-scrim" aria-hidden="true" />
          <div className="lb-hero-inner">
            <div className="lb-hero-text">
              <span className="lb-kicker">{hero.id === lastId ? 'Continue' : 'Most recent'}</span>
              <h1>{hero.name}</h1>
              <p className="faint">Revision {hero.revision}{hero.updated_at ? ' · updated ' + ago(when(hero)) : ''}</p>
              <div className="lb-hero-actions">
                <button type="button" className="sc-btn is-primary lb-play" onClick={() => onOpen(hero.id)}><Icon name="right" size={16} />Open</button>
                {!hero.cover_url ? <span className="faint lb-hint">No cover yet. Ask the chat: “make my cover image”.</span> : null}
              </div>
            </div>
            <div className="lb-hero-poster"><Cover project={hero} title={!hero.cover_url} /></div>
          </div>
        </section>
      ) : null}

      <div className="lb-pad">{working}</div>
      <div className="lb-tools">
        <label className="lb-search"><Icon name="search" size={15} /><span className="sr">Search projects</span>
          <input type="search" placeholder="Search projects" value={query} onChange={e => setQuery(e.target.value)} /></label>
        <label className="lb-sort"><span className="sr">Sort</span>
          <select value={sort} onChange={e => setSort(e.target.value)}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <button type="button" className="sc-btn" onClick={() => setMaking('category')}><Icon name="plus" size={14} />Category</button>
      </div>
      {making ? <MakeForm making={making} name={name} setName={setName} inputRef={inputRef} busy={busy} onSubmit={submit} onCancel={() => setMaking(null)} /> : null}

      {query ? (
        <Row title={'Results for “' + query + '”'} items={list} {...tile} />
      ) : (
        <>
          <Row title="Continue" items={recent.slice(0, 12)} {...tile}>{newTile}</Row>
          {Object.entries(shelves).map(([shelf, ids]) => (
            <Row key={shelf} title={shelf} items={list.filter(p => ids.includes(p.id))} {...tile}>
              {ids.length ? null : <p className="faint lb-empty">Add projects with the + under any cover.</p>}
            </Row>
          ))}
          <Row title="All projects" items={list} {...tile} />
        </>
      )}
      {query && !list.length ? <p className="faint lb-empty">Nothing matches “{query}”.</p> : null}
      {!projects.length ? <p className="faint lb-empty">No projects yet. Start one with New project.</p> : null}
    </div>
  );
}

function MakeForm({ making, name, setName, inputRef, busy, onSubmit, onCancel }) {
  return (
    <form className="lb-make" onSubmit={onSubmit}>
      <label className="field">{making === 'category' ? 'New category' : 'New project'}
        <input ref={inputRef} type="text" value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder={making === 'category' ? 'Noir, In production, Client work…' : 'Untitled'} />
      </label>
      <button type="submit" className="sc-btn is-primary" disabled={busy || !name.trim()}>{making === 'category' ? 'Add' : 'Create'}</button>
      <button type="button" className="sc-btn" onClick={onCancel}>Cancel</button>
    </form>
  );
}
