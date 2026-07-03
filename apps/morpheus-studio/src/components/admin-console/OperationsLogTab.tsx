import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, Pause, Play, Search } from 'lucide-react';
import {
  fetchOperationsLog,
  type OperationsLogEntry,
} from '../../lib/adminConsoleApi';

function sinceForRange(range: string): string {
  const now = new Date();
  switch (range) {
    case '1h': return new Date(now.getTime() - 3600_000).toISOString();
    case '24h': return new Date(now.getTime() - 86400_000).toISOString();
    case '7d': return new Date(now.getTime() - 7 * 86400_000).toISOString();
    default: return new Date(now.getTime() - 86400_000).toISOString();
  }
}

export function OperationsLogTab({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [entries, setEntries] = useState<OperationsLogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);

  const [projectFilter, setProjectFilter] = useState('');
  const [levelFilter, setLevelFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [workerFilter] = useState('');
  const [searchText, setSearchText] = useState('');
  const [timeRange, setTimeRange] = useState('24h');
  const [offset, setOffset] = useState(0);

  const liveRef = useRef(true);
  const limit = 100;

  const load = useCallback(async (resetOffset = false) => {
    if (!accessToken) return;
    setLoading(true);
    setError(null);
    const currentOffset = resetOffset ? 0 : offset;
    if (resetOffset) setOffset(0);

    try {
      const data = await fetchOperationsLog(teamId, {
        accessToken,
        projectId: projectFilter || undefined,
        level: levelFilter || undefined,
        type: typeFilter || undefined,
        worker: workerFilter || undefined,
        search: searchText || undefined,
        since: sinceForRange(timeRange),
        limit,
        offset: currentOffset,
      });
      setEntries(data.entries);
      setTotal(data.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load log');
    } finally {
      setLoading(false);
    }
  }, [accessToken, levelFilter, offset, projectFilter, searchText, teamId, timeRange, typeFilter, workerFilter]);

  useEffect(() => {
    load(true);
  }, [load]);

  // Live polling
  useEffect(() => {
    liveRef.current = !paused;
    if (paused) return;
    const id = setInterval(() => {
      if (liveRef.current && offset === 0) load(false);
    }, 5000);
    return () => clearInterval(id);
  }, [load, offset, paused]);

  const handleExport = () => {
    const csv = [
      ['timestamp', 'project', 'type', 'level', 'worker', 'message'].join(','),
      ...entries.map((e) => [
        e.timestamp,
        e.project_id || '',
        e.type,
        e.level,
        e.worker || '',
        JSON.stringify(e.message).slice(1, -1),
      ].join(','))
    ].join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `operations-log-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const levelColor = (level: string) => {
    switch (level) {
      case 'error': return '#f87171';
      case 'critical': return '#f87171';
      case 'warning': return '#fbbf24';
      default: return '#34d399';
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      {/* Filters */}
      <div className="admin-console-card">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center' }}>
          <select value={projectFilter} onChange={(e) => setProjectFilter(e.target.value)} style={selectStyle}>
            <option value="">All projects</option>
          </select>
          <select value={levelFilter} onChange={(e) => setLevelFilter(e.target.value)} style={selectStyle}>
            <option value="">All levels</option>
            <option value="info">Info</option>
            <option value="warning">Warning</option>
            <option value="error">Error</option>
            <option value="critical">Critical</option>
          </select>
          <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} style={selectStyle}>
            <option value="">All types</option>
            <option value="job">Job</option>
            <option value="event">Event</option>
            <option value="worker">Worker</option>
            <option value="system">System</option>
            <option value="deployment">Deployment</option>
          </select>
          <select value={timeRange} onChange={(e) => setTimeRange(e.target.value)} style={selectStyle}>
            <option value="1h">Last hour</option>
            <option value="24h">Last 24h</option>
            <option value="7d">Last 7d</option>
          </select>
          <div style={{ position: 'relative', flex: '1 1 200px' }}>
            <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-secondary, #a4b5c8)' }} />
            <input
              type="text"
              placeholder="Search messages…"
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && load(true)}
              style={{ ...selectStyle, paddingLeft: 32, width: '100%' }}
            />
          </div>
          <button className="admin-console-back" type="button" onClick={() => load(true)} disabled={loading}>
            {loading ? 'Loading…' : 'Search'}
          </button>
          <button className="admin-console-back" type="button" onClick={() => setPaused(!paused)}>
            {paused ? <Play size={14} /> : <Pause size={14} />}
            {paused ? 'Resume' : 'Pause'}
          </button>
          <button className="admin-console-back" type="button" onClick={handleExport}>
            <Download size={14} />
            Export CSV
          </button>
        </div>
      </div>

      {error && <div className="admin-console-card" style={{ color: '#f87171', fontSize: 13 }}>{error}</div>}

      {/* Log table */}
      <div className="admin-console-card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: 'var(--text-secondary, #a4b5c8)', textAlign: 'left', borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))' }}>
                <th style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>Time</th>
                <th style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>Project</th>
                <th style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>Type</th>
                <th style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>Level</th>
                <th style={{ padding: '10px 14px', whiteSpace: 'nowrap' }}>Worker</th>
                <th style={{ padding: '10px 14px' }}>Message</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id} style={{ borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
                  <td style={{ padding: '8px 14px', whiteSpace: 'nowrap', color: 'var(--text-secondary, #a4b5c8)', fontFamily: 'monospace', fontSize: 11 }}>
                    {new Date(entry.timestamp).toLocaleTimeString()}
                  </td>
                  <td style={{ padding: '8px 14px', whiteSpace: 'nowrap', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12 }}>
                    {entry.project_id ? entry.project_id.slice(0, 12) + '…' : '—'}
                  </td>
                  <td style={{ padding: '8px 14px', whiteSpace: 'nowrap' }}>
                    <span style={{ fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em', color: 'var(--text-secondary, #a4b5c8)' }}>
                      {entry.type}
                    </span>
                  </td>
                  <td style={{ padding: '8px 14px', whiteSpace: 'nowrap' }}>
                    <span style={{ fontSize: 11, fontWeight: 800, color: levelColor(entry.level), background: levelColor(entry.level) + '14', padding: '2px 8px', borderRadius: 999 }}>
                      {entry.level}
                    </span>
                  </td>
                  <td style={{ padding: '8px 14px', whiteSpace: 'nowrap', color: 'var(--text-secondary, #a4b5c8)', fontSize: 12, fontFamily: 'monospace' }}>
                    {entry.worker ? entry.worker.slice(0, 20) : '—'}
                  </td>
                  <td style={{ padding: '8px 14px', color: 'var(--text-primary, #eff6ff)', fontSize: 13, maxWidth: 400, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {entry.message}
                  </td>
                </tr>
              ))}
              {entries.length === 0 && !loading && (
                <tr>
                  <td colSpan={6} style={{ padding: 24, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
                    No entries match the current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '12px 14px', borderTop: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))' }}>
          <span style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)' }}>
            Showing {entries.length} of {total} entries
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="admin-console-back" type="button" disabled={offset === 0} onClick={() => { setOffset(Math.max(0, offset - limit)); load(false); }}>
              Previous
            </button>
            <button className="admin-console-back" type="button" disabled={offset + limit >= total} onClick={() => { setOffset(offset + limit); load(false); }}>
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

const selectStyle: React.CSSProperties = {
  padding: '8px 12px',
  borderRadius: 10,
  border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))',
  background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
  fontSize: 13,
  color: 'var(--text-primary, #eff6ff)',
  outline: 'none',
};
