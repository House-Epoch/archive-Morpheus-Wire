import { useState, useCallback, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'

// ─── Types ───────────────────────────────────────────────────────────────────

interface LogEntry {
  time: string
  action: string
  result?: unknown
  error?: string
}

interface AuthState {
  token: string | null
  user: { id: string; email: string; name: string | null } | null
}

interface JobState {
  id: string
  status: string
  progress: number
  stage?: string | null
  error?: string | null
  result?: Record<string, unknown> | null
}

interface ProjectData {
  id: string
  name: string
  status: string
  projectType: string
}

interface EntityItem {
  id: string
  name: string
  entityType: string
  mentionCount: number | null
}

interface PointItem {
  id: string
  title: string | null
  pointClass: string
  coarseLevel: number | null
}

interface ThreadItem {
  id: string
  name: string
  threadType: string | null
}

interface GlyphItem {
  id: string
  entityId: string
  glyphId: string | null
  glyphDomain: string | null
}

interface WorldContextData {
  era?: string | null
  culture?: string | null
  technologyLevel?: string | null
  technologyItems?: string | null
  biome?: string | null
  climate?: string | null
  mood?: string | null
  floraDesc?: string | null
  clothingNorms?: string | null
  architectureStyle?: string | null
}

interface ProjectState {
  project: ProjectData
  entities: EntityItem[]
  worldContext: WorldContextData | null
  points: PointItem[]
  threads: ThreadItem[]
  glyphs: GlyphItem[]
}

// ─── Fetch helper ─────────────────────────────────────────────────────────────

async function agentFetch<T = unknown>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...opts,
    headers: {
      ...(opts.body ? { 'Content-Type': 'application/json' } : {}),
      ...(opts.headers as Record<string, string> | undefined ?? {}),
    },
  })
  const body = await res.json()
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`)
  return (body.data !== undefined ? body.data : body) as T
}

// ─── Style constants ──────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page: {
    fontFamily: 'monospace',
    fontSize: '12px',
    background: '#f7fafc',
    minHeight: '100vh',
    padding: '16px',
    color: '#1a202c',
  },
  wrap: { maxWidth: '960px', margin: '0 auto' },
  section: {
    background: '#fff',
    border: '1px solid #e2e8f0',
    borderRadius: '4px',
    padding: '10px',
    marginBottom: '10px',
  },
  sectionH: {
    fontSize: '11px',
    fontWeight: 'bold' as const,
    letterSpacing: '0.05em',
    color: '#4a5568',
    textTransform: 'uppercase' as const,
    borderBottom: '1px solid #e2e8f0',
    paddingBottom: '4px',
    marginBottom: '8px',
  },
  grid2: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' },
  grid3: { display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '8px' },
}

function Btn({
  label,
  onClick,
  disabled = false,
  busy = false,
  danger = false,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  busy?: boolean
  danger?: boolean
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled || busy}
      style={{
        fontFamily: 'monospace',
        fontSize: '12px',
        padding: '4px 10px',
        background: disabled || busy ? '#e2e8f0' : danger ? '#fff5f5' : '#2d3748',
        color: disabled || busy ? '#a0aec0' : danger ? '#c53030' : '#fff',
        border: `1px solid ${danger ? '#feb2b2' : '#a0aec0'}`,
        borderRadius: '3px',
        cursor: disabled || busy ? 'not-allowed' : 'pointer',
        marginRight: '6px',
        marginBottom: '4px',
      }}
    >
      {busy ? '…' : label}
    </button>
  )
}

function Row({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div style={{ display: 'flex', gap: '8px', fontSize: '11px', marginBottom: '2px' }}>
      <span style={{ color: '#718096', minWidth: '90px', flexShrink: 0 }}>{label}</span>
      <span style={{ color: color ?? '#2d3748', wordBreak: 'break-all' }}>{value}</span>
    </div>
  )
}

function StatusBadge({ status }: { status: string }) {
  const color =
    status === 'completed' ? '#38a169' :
    status === 'failed' ? '#e53e3e' :
    status === 'awaiting_confirmation' ? '#dd6b20' :
    status === 'running' ? '#3182ce' :
    '#718096'
  return <span style={{ color, fontWeight: 'bold' }}>{status}</span>
}

function CheckBadge({ ok, label }: { ok: boolean; label?: string }) {
  return (
    <span style={{ color: ok ? '#38a169' : '#e53e3e' }}>
      {ok ? '✓' : '✗'}{label !== undefined ? ` ${label}` : ''}
    </span>
  )
}

// ─── Main component ───────────────────────────────────────────────────────────

export default function AgentBackdoor() {
  const navigate = useNavigate()
  const location = useLocation()

  const [auth, setAuth] = useState<AuthState>({ token: null, user: null })
  const [projectId, setProjectId] = useState<string | null>(null)
  const [sourceId, setSourceId] = useState<string | null>(null)
  const [jobState, setJobState] = useState<JobState | null>(null)
  const [projectState, setProjectState] = useState<ProjectState | null>(null)
  const [busy, setBusy] = useState<Record<string, boolean>>({})
  const [log, setLog] = useState<LogEntry[]>([])
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const addLog = useCallback((action: string, result?: unknown, error?: string) => {
    setLog((prev) => [
      { time: new Date().toLocaleTimeString(), action, result, error },
      ...prev,
    ].slice(0, 100))
  }, [])

  const setB = (key: string, val: boolean) => setBusy((p) => ({ ...p, [key]: val }))

  // ── Actions ──

  const doAutoLogin = useCallback(async () => {
    setB('login', true)
    try {
      const data = await agentFetch<{ token: string; user: { id: string; email: string; name: string } }>(
        '/agent-test/login',
        { method: 'POST' },
      )
      localStorage.setItem('token', data.token)
      setAuth({ token: data.token, user: data.user })
      addLog('POST /agent-test/login', { userId: data.user.id, email: data.user.email })
    } catch (e) {
      addLog('POST /agent-test/login', undefined, String(e))
    } finally {
      setB('login', false)
    }
  }, [addLog])

  const startPolling = useCallback((jobId: string) => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = setInterval(async () => {
      try {
        const job = await agentFetch<JobState>(`/agent-test/job/${jobId}/status`)
        setJobState(job)
        const terminal = ['completed', 'failed', 'awaiting_confirmation']
        if (terminal.includes(job.status)) {
          clearInterval(pollRef.current!)
          pollRef.current = null
          addLog(`poll → ${job.status}`, { progress: job.progress, stage: job.stage })
        }
      } catch (e) {
        clearInterval(pollRef.current!)
        pollRef.current = null
        addLog('poll error', undefined, String(e))
      }
    }, 2000)
  }, [addLog])

  const doCreateProject = useCallback(async () => {
    setB('create', true)
    try {
      const data = await agentFetch<{
        project: { id: string; name: string }
        source: { id: string }
        job: { id: string }
        token: string
      }>('/agent-test/create-project', { method: 'POST' })
      localStorage.setItem('token', data.token)
      setProjectId(data.project.id)
      setSourceId(data.source.id)
      setJobState({ id: data.job.id, status: 'pending', progress: 0 })
      setProjectState(null)
      addLog('POST /agent-test/create-project', { projectId: data.project.id, jobId: data.job.id })
      startPolling(data.job.id)
    } catch (e) {
      addLog('POST /agent-test/create-project', undefined, String(e))
    } finally {
      setB('create', false)
    }
  }, [addLog, startPolling])

  const doConfirmEntities = useCallback(async () => {
    if (!jobState?.id) { addLog('confirm — no job id'); return }
    setB('confirm', true)
    try {
      const data = await agentFetch<{ confirmed: number; entities: EntityItem[] }>(
        `/agent-test/job/${jobState.id}/confirm`,
        { method: 'POST' },
      )
      addLog(`POST /agent-test/job/${jobState.id}/confirm`, { confirmed: data.confirmed })
      startPolling(jobState.id)
    } catch (e) {
      addLog(`POST /agent-test/job/${jobState.id}/confirm`, undefined, String(e))
    } finally {
      setB('confirm', false)
    }
  }, [addLog, jobState, startPolling])

  const doFetchState = useCallback(async () => {
    if (!projectId) { addLog('fetch state — no projectId'); return }
    setB('state', true)
    try {
      const data = await agentFetch<ProjectState>(`/agent-test/project/${projectId}/state`)
      setProjectState(data)
      addLog(`GET /agent-test/project/${projectId}/state`, {
        entities: data.entities.length,
        points: data.points.length,
        threads: data.threads.length,
        glyphs: data.glyphs.length,
        hasWorld: !!data.worldContext,
      })
    } catch (e) {
      addLog(`GET /agent-test/project/${projectId}/state`, undefined, String(e))
    } finally {
      setB('state', false)
    }
  }, [addLog, projectId])

  const doReset = useCallback(async () => {
    setB('reset', true)
    try {
      const data = await agentFetch<{ deleted: number }>('/agent-test/reset', { method: 'POST' })
      setProjectId(null)
      setSourceId(null)
      setJobState(null)
      setProjectState(null)
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
      addLog('POST /agent-test/reset', data)
    } catch (e) {
      addLog('POST /agent-test/reset', undefined, String(e))
    } finally {
      setB('reset', false)
    }
  }, [addLog])

  const doLogout = useCallback(() => {
    localStorage.removeItem('token')
    setAuth({ token: null, user: null })
    addLog('localStorage.removeItem(token)')
  }, [addLog])

  // ─── Render ───

  const storedToken = localStorage.getItem('token')
  const isLoggedIn = !!(auth.token || storedToken)

  const wc = projectState?.worldContext
  const wcFields: Array<[string, string | null | undefined]> = wc ? [
    ['era', wc.era],
    ['culture', wc.culture],
    ['tech level', wc.technologyLevel],
    ['biome', wc.biome],
    ['climate', wc.climate],
    ['mood', wc.mood],
    ['flora', wc.floraDesc],
    ['clothing', wc.clothingNorms],
    ['architecture', wc.architectureStyle],
  ] : []

  return (
    <div style={s.page}>
      <div style={s.wrap}>
        {/* Header */}
        <div style={{ marginBottom: '12px', borderBottom: '2px solid #2d3748', paddingBottom: '6px' }}>
          <h1 style={{ fontSize: '16px', fontWeight: 'bold', margin: 0 }}>
            /agent-backdoor-frontend — Lucid Lines AI
          </h1>
          <p style={{ color: '#718096', fontSize: '11px', margin: '2px 0 0' }}>
            DEV ONLY · unauthenticated test control panel · route: <strong>{location.pathname}</strong>
          </p>
        </div>

        <div style={s.grid2}>
          {/* 1. Auto-Login */}
          <section style={s.section}>
            <h2 style={s.sectionH}>1. Auto-Login</h2>
            <Btn label="Auto Login" onClick={doAutoLogin} busy={busy['login']} />
            {isLoggedIn && <Btn label="Clear Token" onClick={doLogout} danger />}
            <div style={{ marginTop: '8px' }}>
              <Row
                label="auth status"
                value={isLoggedIn ? 'logged in' : 'no token'}
                color={isLoggedIn ? '#38a169' : '#e53e3e'}
              />
              <Row label="email" value={auth.user?.email ?? (storedToken ? '(token in localStorage)' : '—')} />
              <Row label="user id" value={auth.user?.id ?? '—'} />
            </div>
          </section>

          {/* 4. Navigation Controls */}
          <section style={s.section}>
            <h2 style={s.sectionH}>4. Navigation Controls</h2>
            <Btn label="→ Dashboard" onClick={() => navigate('/dashboard')} />
            <Btn label="→ Login" onClick={() => navigate('/login')} />
            {projectId && (
              <>
                <Btn label="→ ProjectInit" onClick={() => navigate(`/project/${projectId}/init`)} />
                <Btn label="→ Workspace" onClick={() => navigate(`/project/${projectId}`)} />
              </>
            )}
            <div style={{ marginTop: '8px' }}>
              <Row label="route" value={location.pathname} />
              <Row label="project id" value={projectId ?? '—'} />
              <Row label="source id" value={sourceId ?? '—'} />
            </div>
          </section>
        </div>

        {/* 2. Project Lifecycle */}
        <section style={s.section}>
          <h2 style={s.sectionH}>2. Project Lifecycle</h2>
          <div>
            <Btn label="Create Test Project" onClick={doCreateProject} busy={busy['create']} />
            {jobState?.status === 'awaiting_confirmation' && (
              <Btn label="Auto-Confirm Entities" onClick={doConfirmEntities} busy={busy['confirm']} />
            )}
            <Btn label="Refresh State" onClick={doFetchState} disabled={!projectId} busy={busy['state']} />
            <Btn label="Reset (delete all test data)" onClick={doReset} busy={busy['reset']} danger />
          </div>
          {jobState && (
            <div style={{ marginTop: '8px', padding: '8px', background: '#edf2f7', borderRadius: '3px' }}>
              <Row label="job id" value={jobState.id} />
              <div style={{ display: 'flex', gap: '8px', fontSize: '11px', marginBottom: '2px' }}>
                <span style={{ color: '#718096', minWidth: '90px', flexShrink: 0 }}>status</span>
                <StatusBadge status={jobState.status} />
              </div>
              <Row label="progress" value={`${jobState.progress ?? 0}%`} />
              <Row label="stage" value={jobState.stage ?? '—'} />
              {jobState.error && <Row label="error" value={jobState.error} color="#e53e3e" />}
              {jobState.status === 'awaiting_confirmation' && (
                <div style={{ marginTop: '4px', padding: '4px 6px', background: '#fffaf0', border: '1px solid #f6ad55', borderRadius: '3px', fontSize: '11px', color: '#dd6b20' }}>
                  ⚠ Phase 1 complete — waiting for entity confirmation. Click "Auto-Confirm Entities" to proceed.
                </div>
              )}
            </div>
          )}
        </section>

        {/* 3. State Inspector */}
        <section style={s.section}>
          <h2 style={s.sectionH}>3. State Inspector</h2>
          {!projectState ? (
            <p style={{ color: '#a0aec0', margin: 0 }}>
              No state loaded. Click "Refresh State" after creating a project.
            </p>
          ) : (
            <div style={s.grid3}>
              {/* Entities */}
              <div>
                <div style={{ fontWeight: 'bold', marginBottom: '4px' }}>
                  Entities <CheckBadge ok={projectState.entities.length > 0} label={String(projectState.entities.length)} />
                </div>
                <div style={{ maxHeight: '160px', overflowY: 'auto', fontSize: '11px' }}>
                  {projectState.entities.length === 0 ? (
                    <span style={{ color: '#a0aec0' }}>none</span>
                  ) : (
                    projectState.entities.map((e) => (
                      <div key={e.id} style={{ borderBottom: '1px solid #e2e8f0', padding: '1px 0' }}>
                        <span style={{ color: '#805ad5' }}>[{e.entityType[0].toUpperCase()}]</span>{' '}
                        {e.name}
                        {e.mentionCount != null && (
                          <span style={{ color: '#a0aec0' }}> ×{e.mentionCount}</span>
                        )}
                      </div>
                    ))
                  )}
                </div>
                <div style={{ marginTop: '8px', fontWeight: 'bold', marginBottom: '4px' }}>
                  Glyphs <CheckBadge ok={projectState.glyphs.length > 0} label={String(projectState.glyphs.length)} />
                </div>
                {projectState.glyphs.length > 0 && (
                  <div style={{ fontSize: '11px', color: '#718096' }}>
                    {[...new Set(projectState.glyphs.map((g) => g.glyphDomain).filter(Boolean))].join(', ')}
                  </div>
                )}
              </div>

              {/* World Context */}
              <div>
                <div style={{ fontWeight: 'bold', marginBottom: '4px' }}>
                  World Context <CheckBadge ok={!!wc} />
                </div>
                {!wc ? (
                  <span style={{ color: '#a0aec0', fontSize: '11px' }}>not populated</span>
                ) : (
                  wcFields.map(([k, v]) => (
                    <div key={k} style={{ fontSize: '11px', marginBottom: '1px' }}>
                      <span style={{ color: '#718096' }}>{k}:</span>{' '}
                      {v ? (
                        <span style={{ color: '#38a169' }}>✓ {String(v).slice(0, 35)}</span>
                      ) : (
                        <span style={{ color: '#e53e3e' }}>✗</span>
                      )}
                    </div>
                  ))
                )}
              </div>

              {/* Points & Threads */}
              <div>
                <div style={{ fontWeight: 'bold', marginBottom: '4px' }}>
                  Points <CheckBadge ok={projectState.points.length > 0} label={String(projectState.points.length)} />
                </div>
                {projectState.points.length > 0 && (
                  <div style={{ fontSize: '11px', color: '#718096', marginBottom: '6px' }}>
                    coarse: {projectState.points.filter((p) => p.pointClass === 'coarse').length} |{' '}
                    grain: {projectState.points.filter((p) => p.pointClass === 'grain').length}
                  </div>
                )}
                <div style={{ fontWeight: 'bold', marginBottom: '4px', marginTop: '6px' }}>
                  Threads <CheckBadge ok={projectState.threads.length > 0} label={String(projectState.threads.length)} />
                </div>
                {projectState.threads.length > 0 && (
                  <div style={{ maxHeight: '80px', overflowY: 'auto', fontSize: '11px' }}>
                    {projectState.threads.map((t) => (
                      <div key={t.id} style={{ borderBottom: '1px solid #e2e8f0', padding: '1px 0' }}>
                        {t.name}
                        {t.threadType && <span style={{ color: '#a0aec0' }}> [{t.threadType}]</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>

        {/* 5. Action Log */}
        <section style={s.section}>
          <h2 style={s.sectionH}>5. Action Log</h2>
          <div
            style={{
              maxHeight: '220px',
              overflowY: 'auto',
              background: '#1a202c',
              padding: '8px',
              borderRadius: '3px',
            }}
          >
            {log.length === 0 ? (
              <span style={{ color: '#4a5568', fontSize: '11px' }}>No actions yet.</span>
            ) : (
              log.map((entry, i) => (
                <div
                  key={i}
                  style={{
                    fontSize: '11px',
                    marginBottom: '4px',
                    borderBottom: '1px solid #2d3748',
                    paddingBottom: '3px',
                  }}
                >
                  <span style={{ color: '#4a5568' }}>{entry.time}</span>{' '}
                  <span style={{ color: entry.error ? '#fc8181' : '#68d391' }}>{entry.action}</span>
                  {entry.error && (
                    <div style={{ color: '#fc8181', paddingLeft: '16px', wordBreak: 'break-all' }}>
                      ERR: {entry.error}
                    </div>
                  )}
                  {entry.result !== undefined && !entry.error && (
                    <div style={{ color: '#a0aec0', paddingLeft: '16px', wordBreak: 'break-all' }}>
                      {JSON.stringify(entry.result).slice(0, 200)}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
