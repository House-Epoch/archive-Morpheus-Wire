import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import {
  login as apiLogin,
  createProject,
  getSources,
  getEntities,
  getDebugPipelineLogs,
  type PipelineLogEntry,
} from '../lib/api'

// ---- Types ----

interface LogEntry {
  time: string
  level: 'log' | 'warn' | 'error'
  msg: string
}

interface TestStep {
  name: string
  status: 'pending' | 'running' | 'pass' | 'fail'
  ms?: number
  detail?: string
}

interface AppStateSnapshot {
  path: string
  projectId: string | null
  token: string | null
  user: { email?: string; id?: string } | null
  entityCount: number | null
  sourceCount: number | null
  scopeLevel: string | null
}

// ---- Helpers ----

function decodeToken(token: string): Record<string, unknown> | null {
  try {
    const payload = token.split('.')[1]
    return JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/')))
  } catch {
    return null
  }
}

function getProjectIdFromPath(path: string): string | null {
  const m = path.match(/\/project\/([^/]+)/)
  return m ? m[1] : null
}

function reactSetValue(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto =
    el.tagName === 'TEXTAREA'
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype
  const nativeSetter = Object.getOwnPropertyDescriptor(proto, 'value')?.set
  nativeSetter?.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.dispatchEvent(new Event('change', { bubbles: true }))
}

function waitFor(selector: string, timeout = 5000): Promise<HTMLElement> {
  return new Promise((resolve, reject) => {
    const start = Date.now()
    const check = () => {
      const el = document.querySelector(selector) as HTMLElement | null
      if (el) return resolve(el)
      if (Date.now() - start > timeout) return reject(new Error(`Timeout waiting for: ${selector}`))
      setTimeout(check, 100)
    }
    check()
  })
}

// ---- Main Component ----

export default function DevPanel() {
  const navigate = useNavigate()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const [sectionsOpen, setSectionsOpen] = useState({
    actions: true,
    state: true,
    logs: false,
    pipeline: false,
    test: false,
  })

  const [pipelineLogs, setPipelineLogs] = useState<PipelineLogEntry[]>([])
  const pipelineIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const [logs, setLogs] = useState<LogEntry[]>([])
  const logsRef = useRef<LogEntry[]>([])

  const [appState, setAppState] = useState<AppStateSnapshot>({
    path: location.pathname,
    projectId: null,
    token: null,
    user: null,
    entityCount: null,
    sourceCount: null,
    scopeLevel: null,
  })

  const [testSteps, setTestSteps] = useState<TestStep[]>([])
  const [testRunning, setTestRunning] = useState(false)
  const [actionMsg, setActionMsg] = useState<string | null>(null)

  // ---- Pipeline Logs Auto-Refresh ----
  useEffect(() => {
    if (sectionsOpen.pipeline && open) {
      const fetchPipeline = async () => {
        const logs = await getDebugPipelineLogs()
        setPipelineLogs(logs)
      }
      fetchPipeline()
      pipelineIntervalRef.current = setInterval(fetchPipeline, 5000)
    } else {
      if (pipelineIntervalRef.current) {
        clearInterval(pipelineIntervalRef.current)
        pipelineIntervalRef.current = null
      }
    }
    return () => {
      if (pipelineIntervalRef.current) clearInterval(pipelineIntervalRef.current)
    }
  }, [sectionsOpen.pipeline, open])

  // ---- Console Capture ----
  useEffect(() => {
    const origLog = console.log
    const origWarn = console.warn
    const origErr = console.error

    function capture(level: LogEntry['level']) {
      return (...args: unknown[]) => {
        const msg = args
          .map((a) => (typeof a === 'object' ? JSON.stringify(a) : String(a)))
          .join(' ')
        const entry: LogEntry = { time: new Date().toLocaleTimeString(), level, msg: msg.slice(0, 200) }
        logsRef.current = [entry, ...logsRef.current].slice(0, 100)
        setLogs([...logsRef.current])
        if (level === 'log') origLog(...args)
        else if (level === 'warn') origWarn(...args)
        else origErr(...args)
      }
    }

    console.log = capture('log')
    console.warn = capture('warn')
    console.error = capture('error')

    return () => {
      console.log = origLog
      console.warn = origWarn
      console.error = origErr
    }
  }, [])

  // ---- State Snapshot Refresh ----
  const refreshState = useCallback(async () => {
    const token = localStorage.getItem('token')
    const decoded = token ? decodeToken(token) : null
    const projectId = getProjectIdFromPath(location.pathname)

    let entityCount: number | null = null
    let sourceCount: number | null = null

    if (projectId && token) {
      try {
        const sources = await getSources(projectId)
        sourceCount = sources.length
        if (sources.length > 0) {
          const entities = await getEntities(sources[0].id)
          entityCount = entities.length
        }
      } catch {
        // ignore
      }
    }

    const scopeEl = document.querySelector('[data-scope]')
    const scopeLevel = scopeEl?.getAttribute('data-scope') ?? null

    setAppState({
      path: location.pathname,
      projectId,
      token: token ? `${token.slice(0, 20)}…` : null,
      user: decoded
        ? { email: decoded.email as string | undefined, id: (decoded.sub ?? decoded.id) as string | undefined }
        : null,
      entityCount,
      sourceCount,
      scopeLevel,
    })
  }, [location.pathname])

  useEffect(() => {
    refreshState()
  }, [refreshState])

  // ---- Action Helpers ----
  const flash = useCallback((msg: string) => {
    setActionMsg(msg)
    setTimeout(() => setActionMsg(null), 2500)
  }, [])

  const clickByText = (texts: string[]) => {
    const buttons = Array.from(document.querySelectorAll('button'))
    for (const text of texts) {
      const btn = buttons.find((b) => b.textContent?.toLowerCase().includes(text.toLowerCase()))
      if (btn) { btn.click(); return true }
    }
    return false
  }

  const doAutoLogin = useCallback(async () => {
    navigate('/login')
    await new Promise((r) => setTimeout(r, 350))
    const emailEl = document.querySelector('input[type="email"]') as HTMLInputElement | null
    const passEl = document.querySelector('input[type="password"]') as HTMLInputElement | null
    if (!emailEl || !passEl) { flash('Login form inputs not found'); return }
    reactSetValue(emailEl, 'quora-agent@lucidlines.test')
    reactSetValue(passEl, 'password123')
    const submitBtn = document.querySelector('button[type="submit"]') as HTMLButtonElement | null
    submitBtn?.click()
    flash('Login submitted')
  }, [navigate, flash])

  const doCreateTestProject = useCallback(async () => {
    navigate('/dashboard')
    await new Promise((r) => setTimeout(r, 400))
    const opened = clickByText(['New Project', 'new project', '+ New', 'Create'])
    if (!opened) { flash('New Project button not found'); return }
    await new Promise((r) => setTimeout(r, 300))
    const nameInput = document.querySelector('input[placeholder*="name" i], input[placeholder*="title" i]') as HTMLInputElement | null
    if (nameInput) reactSetValue(nameInput, 'Test Project')
    const typeSelect = document.querySelector('select') as HTMLSelectElement | null
    if (typeSelect) {
      typeSelect.value = 'series'
      typeSelect.dispatchEvent(new Event('change', { bubbles: true }))
    }
    const pitchEl = document.querySelector('textarea') as HTMLTextAreaElement | null
    if (pitchEl) reactSetValue(pitchEl, 'A young warrior discovers she has the power to control time. Her journey leads her through ancient ruins and modern cities as she battles forces that seek to weaponize her gift.')
    flash('Project form filled — click Create to submit')
  }, [navigate, flash])

  const doRunBootstrap = useCallback(() => {
    const found = clickByText(['bootstrap', 'analyse', 'analyze', 'run pipeline'])
    flash(found ? 'Bootstrap triggered' : 'Bootstrap button not found')
  }, [flash])

  const doNavigateWorld = useCallback(() => {
    clickByText(['World'])
    flash('World view activated')
  }, [flash])

  const doNavigateWriter = useCallback(() => {
    clickByText(['Writer'])
    flash('Writer view activated')
  }, [flash])

  const doNavigateChronograph = useCallback(() => {
    clickByText(['Chronograph', 'Timeline', 'Boards', 'boards'])
    flash('Chronograph view activated')
  }, [flash])

  const doSelectFirstEntity = useCallback(() => {
    const cards = document.querySelectorAll('.rounded-xl button, [data-entity], .entity-card')
    const first = cards[0] as HTMLElement | undefined
    if (first) { first.click(); flash('First entity clicked') }
    else flash('No entity elements found')
  }, [flash])

  const doToggleAllNarratives = useCallback(() => {
    const checkboxes = document.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')
    checkboxes.forEach((c) => c.click())
    flash(`Toggled ${checkboxes.length} checkboxes`)
  }, [flash])

  // ---- window.__lucidTest ----
  useEffect(() => {
    const testApi = {
      login: async (email: string, password: string) => {
        const res = await apiLogin(email, password)
        localStorage.setItem('token', res.token)
        navigate('/dashboard')
        return res
      },
      createProject: (name: string, type: string, pitch: string) =>
        createProject({ name, projectType: type as 'series' | 'feature' | 'book', pitchText: pitch }),
      navigate: (path: string) => navigate(path),
      getState: () => ({ ...appState, path: location.pathname }),
      click: (selector: string) => {
        const el = document.querySelector<HTMLElement>(selector)
        if (!el) throw new Error(`Element not found: ${selector}`)
        el.click()
      },
      type: (selector: string, text: string) => {
        const el = document.querySelector<HTMLInputElement | HTMLTextAreaElement>(selector)
        if (!el) throw new Error(`Element not found: ${selector}`)
        reactSetValue(el, text)
      },
      waitFor,
    }
    ;(window as any).__lucidTest = testApi
    return () => { delete (window as any).__lucidTest }
  }, [navigate, location.pathname, appState])

  // ---- Auto-test Runner ----
  const runFullTest = useCallback(async () => {
    if (testRunning) return
    setTestRunning(true)

    const steps: TestStep[] = [
      { name: '1. Login with test credentials', status: 'pending' },
      { name: '2. Wait for dashboard', status: 'pending' },
      { name: '3. Create test project via API', status: 'pending' },
      { name: '4. Wait for sources to appear', status: 'pending' },
      { name: '5. Verify entities loaded', status: 'pending' },
      { name: '6. Navigate to World view', status: 'pending' },
      { name: '7. Navigate to Chronograph', status: 'pending' },
      { name: '8. Navigate to Writer', status: 'pending' },
    ]
    setTestSteps([...steps])

    const update = (i: number, patch: Partial<TestStep>) => {
      steps[i] = { ...steps[i], ...patch }
      setTestSteps([...steps])
    }

    const run = async (i: number, fn: () => Promise<void>) => {
      update(i, { status: 'running' })
      const t0 = Date.now()
      try {
        await fn()
        update(i, { status: 'pass', ms: Date.now() - t0 })
      } catch (e: unknown) {
        const msg = e instanceof Error ? e.message : String(e)
        update(i, { status: 'fail', ms: Date.now() - t0, detail: msg })
      }
    }

    let testProjectId: string | null = null

    await run(0, async () => {
      const res = await apiLogin('quora-agent@lucidlines.test', 'password123')
      localStorage.setItem('token', res.token)
    })

    await run(1, async () => {
      navigate('/dashboard')
      await new Promise((r) => setTimeout(r, 600))
    })

    await run(2, async () => {
      const res = await createProject({
        name: `Test Project ${Date.now()}`,
        projectType: 'series',
        pitchText: 'A young warrior discovers she has the power to control time. Her journey leads her through ancient ruins and modern cities as she battles forces that seek to weaponize her gift.',
      })
      if (!res.project?.id) throw new Error('No project ID returned')
      testProjectId = res.project.id
    })

    await run(3, async () => {
      if (!testProjectId) throw new Error('No test project ID')
      let attempts = 0
      while (attempts < 20) {
        const sources = await getSources(testProjectId)
        if (sources.length > 0) return
        await new Promise((r) => setTimeout(r, 1000))
        attempts++
      }
      throw new Error('Sources never appeared after 20s')
    })

    await run(4, async () => {
      if (!testProjectId) throw new Error('No test project ID')
      const sources = await getSources(testProjectId)
      if (sources.length === 0) throw new Error('No sources found')
      const entities = await getEntities(sources[0].id)
      update(4, { detail: `${entities.length} entities` })
      if (entities.length === 0) throw new Error('0 entities after bootstrap')
    })

    await run(5, async () => {
      if (testProjectId) navigate(`/project/${testProjectId}`)
      await new Promise((r) => setTimeout(r, 500))
      doNavigateWorld()
    })

    await run(6, async () => {
      await new Promise((r) => setTimeout(r, 300))
      doNavigateChronograph()
    })

    await run(7, async () => {
      await new Promise((r) => setTimeout(r, 300))
      doNavigateWriter()
    })

    setTestRunning(false)
  }, [testRunning, navigate, doNavigateWorld, doNavigateChronograph, doNavigateWriter])

  // ---- Render Helpers ----
  const toggleSection = (s: keyof typeof sectionsOpen) =>
    setSectionsOpen((prev) => ({ ...prev, [s]: !prev[s] }))

  const logColor = (level: LogEntry['level']) => {
    if (level === 'error') return 'text-red-400'
    if (level === 'warn') return 'text-yellow-400'
    return 'text-gray-300'
  }

  const stepStyle = (status: TestStep['status']) => {
    if (status === 'pass') return 'text-green-400'
    if (status === 'fail') return 'text-red-400'
    if (status === 'running') return 'text-yellow-300'
    return 'text-gray-600'
  }

  const stepIcon = (status: TestStep['status']) => {
    if (status === 'pass') return '✓'
    if (status === 'fail') return '✗'
    if (status === 'running') return '⟳'
    return '○'
  }

  const QUICK_ACTIONS: [string, () => void][] = [
    ['Auto Login', doAutoLogin],
    ['Create Test Project', doCreateTestProject],
    ['Run Bootstrap', doRunBootstrap],
    ['Navigate → World', doNavigateWorld],
    ['Navigate → Writer', doNavigateWriter],
    ['Navigate → Chronograph', doNavigateChronograph],
    ['Select First Entity', doSelectFirstEntity],
    ['Toggle All Narratives', doToggleAllNarratives],
  ]

  const STATE_ROWS: [string, string][] = [
    ['Route', appState.path],
    ['User', appState.user?.email ?? appState.user?.id ?? '—'],
    ['Project ID', appState.projectId ?? '—'],
    ['Entities', appState.entityCount !== null ? String(appState.entityCount) : '—'],
    ['Sources', appState.sourceCount !== null ? String(appState.sourceCount) : '—'],
    ['Scope', appState.scopeLevel ?? '—'],
    ['Token', appState.token ?? 'none'],
  ]

  return (
    <>
      {/* Toggle button */}
      <button
        onClick={() => setOpen((o) => !o)}
        title="Dev Panel"
        className="fixed bottom-4 right-4 z-[100] w-10 h-10 rounded-full bg-[#1a1a1a] border border-[#333] text-lg flex items-center justify-center shadow-lg hover:border-green-500/50 hover:bg-[#222] transition-all"
      >
        🔧
      </button>

      {/* Panel */}
      <div
        className={`fixed top-0 right-0 h-full w-80 bg-[#0d0d0d] border-l border-[#232323] z-[99] flex flex-col transition-transform duration-300 ${
          open ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-[#232323] shrink-0">
          <span className="text-sm font-semibold text-green-500 font-mono">🔧 Dev Panel</span>
          <div className="flex items-center gap-3">
            <button
              onClick={refreshState}
              className="text-xs text-gray-600 hover:text-gray-400 transition-colors"
            >
              ↻
            </button>
            <button
              onClick={() => setOpen(false)}
              className="text-gray-600 hover:text-gray-400 text-xl leading-none transition-colors"
            >
              ×
            </button>
          </div>
        </div>

        {/* Action toast */}
        {actionMsg && (
          <div className="mx-3 mt-2 shrink-0 px-3 py-1.5 bg-green-500/10 border border-green-500/30 rounded text-xs text-green-400 font-mono">
            {actionMsg}
          </div>
        )}

        {/* Content */}
        <div className="flex-1 overflow-y-auto">

          {/* Quick Actions */}
          <section className="border-b border-[#1e1e1e]">
            <button
              onClick={() => toggleSection('actions')}
              className="w-full flex items-center justify-between px-4 py-2 text-[10px] font-bold text-gray-600 hover:text-gray-400 uppercase tracking-widest transition-colors"
            >
              Quick Actions
              <span>{sectionsOpen.actions ? '▲' : '▼'}</span>
            </button>
            {sectionsOpen.actions && (
              <div className="px-3 pb-3 grid grid-cols-1 gap-1.5">
                {QUICK_ACTIONS.map(([label, fn]) => (
                  <button
                    key={label}
                    onClick={fn}
                    className="w-full text-left px-3 py-2 rounded bg-[#161616] hover:bg-[#1e1e1e] border border-[#2a2a2a] hover:border-green-500/30 text-xs text-gray-400 hover:text-white transition-all"
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* State Inspector */}
          <section className="border-b border-[#1e1e1e]">
            <button
              onClick={() => toggleSection('state')}
              className="w-full flex items-center justify-between px-4 py-2 text-[10px] font-bold text-gray-600 hover:text-gray-400 uppercase tracking-widest transition-colors"
            >
              State Inspector
              <span>{sectionsOpen.state ? '▲' : '▼'}</span>
            </button>
            {sectionsOpen.state && (
              <div className="px-3 pb-3 space-y-1.5">
                {STATE_ROWS.map(([k, v]) => (
                  <div key={k} className="flex items-start gap-2 text-xs font-mono">
                    <span className="text-gray-600 w-20 shrink-0">{k}</span>
                    <span className="text-gray-300 break-all">{v}</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Console Logs */}
          <section className="border-b border-[#1e1e1e]">
            <button
              onClick={() => toggleSection('logs')}
              className="w-full flex items-center justify-between px-4 py-2 text-[10px] font-bold text-gray-600 hover:text-gray-400 uppercase tracking-widest transition-colors"
            >
              Console Logs
              <span className="flex items-center gap-2">
                {logs.length > 0 && (
                  <span className="text-green-600 font-mono">{logs.length}</span>
                )}
                <span>{sectionsOpen.logs ? '▲' : '▼'}</span>
              </span>
            </button>
            {sectionsOpen.logs && (
              <div className="mx-3 mb-3 rounded bg-[#080808] border border-[#1e1e1e] h-44 overflow-y-auto">
                {logs.length === 0 ? (
                  <p className="text-xs text-gray-700 p-3 font-mono">No logs captured yet.</p>
                ) : (
                  <div className="p-2 space-y-0.5">
                    {logs.map((entry, i) => (
                      <div key={i} className="flex gap-2 text-[11px] font-mono leading-relaxed">
                        <span className="text-gray-700 shrink-0">{entry.time}</span>
                        <span className={`${logColor(entry.level)} break-all`}>{entry.msg}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Pipeline Logs */}
          <section className="border-b border-[#1e1e1e]">
            <button
              onClick={() => toggleSection('pipeline')}
              className="w-full flex items-center justify-between px-4 py-2 text-[10px] font-bold text-gray-600 hover:text-gray-400 uppercase tracking-widest transition-colors"
            >
              Pipeline Logs
              <span className="flex items-center gap-2">
                {pipelineLogs.length > 0 && (
                  <span className="text-green-600 font-mono">{pipelineLogs.length}</span>
                )}
                {pipelineLogs.filter((e) => e.level === 'error').length > 0 && (
                  <span className="text-red-500 font-mono font-bold">
                    {pipelineLogs.filter((e) => e.level === 'error').length}ERR
                  </span>
                )}
                <span>{sectionsOpen.pipeline ? '▲' : '▼'}</span>
              </span>
            </button>
            {sectionsOpen.pipeline && (
              <div className="mx-3 mb-3 rounded bg-[#080808] border border-[#1e1e1e] h-52 overflow-y-auto">
                {pipelineLogs.length === 0 ? (
                  <p className="text-xs text-gray-700 p-3 font-mono">No pipeline activity yet.</p>
                ) : (
                  <div className="p-1 space-y-0.5">
                    {pipelineLogs.slice(-100).map((entry, i) => {
                      const levelColor =
                        entry.level === 'error'
                          ? 'text-red-400'
                          : entry.level === 'warn'
                          ? 'text-yellow-400'
                          : entry.level === 'debug'
                          ? 'text-gray-600'
                          : 'text-blue-400'
                      return (
                        <div key={i} className={`flex gap-1.5 text-[10px] font-mono leading-relaxed ${entry.level === 'error' ? 'bg-red-500/10 rounded px-1' : ''}`}>
                          <span className="text-gray-700 shrink-0 w-14">{entry.timestamp.slice(11, 19)}</span>
                          <span className={`${levelColor} shrink-0 w-8 font-bold`}>{entry.level.slice(0,4).toUpperCase()}</span>
                          <span className="text-purple-400/60 shrink-0 w-20 truncate">{entry.stage}</span>
                          <span className={`${entry.level === 'error' ? 'text-red-300' : 'text-gray-400'} break-all flex-1`}>{entry.message}</span>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Auto-test Runner */}
          <section>
            <button
              onClick={() => toggleSection('test')}
              className="w-full flex items-center justify-between px-4 py-2 text-[10px] font-bold text-gray-600 hover:text-gray-400 uppercase tracking-widest transition-colors"
            >
              Auto-test Runner
              <span>{sectionsOpen.test ? '▲' : '▼'}</span>
            </button>
            {sectionsOpen.test && (
              <div className="px-3 pb-4">
                <button
                  onClick={runFullTest}
                  disabled={testRunning}
                  className="w-full px-3 py-2 mb-3 rounded bg-green-500/10 hover:bg-green-500/20 border border-green-500/30 text-xs text-green-400 font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-all"
                >
                  {testRunning ? '⟳  Running…' : '▶  Run Full Test'}
                </button>
                {testSteps.length > 0 && (
                  <div className="space-y-2">
                    {testSteps.map((step, i) => (
                      <div key={i} className="flex items-start gap-2 text-xs font-mono">
                        <span className={`${stepStyle(step.status)} shrink-0 w-3`}>
                          {stepIcon(step.status)}
                        </span>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className={stepStyle(step.status)}>{step.name}</span>
                            {step.ms !== undefined && (
                              <span className="text-gray-700">{step.ms}ms</span>
                            )}
                          </div>
                          {step.detail && (
                            <p className="text-gray-600 mt-0.5 truncate">{step.detail}</p>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>
        </div>

        {/* Footer */}
        <div className="px-4 py-2 border-t border-[#1e1e1e] text-[10px] text-gray-700 font-mono shrink-0">
          window.__lucidTest available in console
        </div>
      </div>
    </>
  )
}
