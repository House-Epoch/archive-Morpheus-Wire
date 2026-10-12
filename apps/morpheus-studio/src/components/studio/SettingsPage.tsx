import { useCallback, useEffect, useState } from 'react';
import { Check, ChevronLeft, ExternalLink, KeyRound, Link2, RefreshCw, Terminal } from 'lucide-react';
import { useChatModel, type ChatEffort } from '../../store/chatModel';
import { setStudioReducedMotion, studioReducedMotion } from '../../lib/reducedMotion';
import { CliSetupButton } from './CliSetupButton';

export type SettingsSection = 'models' | 'higgsfield' | 'media' | 'engine' | 'storage' | 'general';

const SECTIONS: { id: SettingsSection; label: string }[] = [
  { id: 'models', label: 'Models' },
  { id: 'higgsfield', label: 'Higgsfield' },
  { id: 'media', label: 'Media' },
  { id: 'engine', label: 'Engine' },
  { id: 'storage', label: 'Storage' },
  { id: 'general', label: 'General' },
];
const EFFORTS: { id: ChatEffort; label: string }[] = [
  { id: 'low', label: 'Low' }, { id: 'medium', label: 'Med' }, { id: 'high', label: 'High' }, { id: 'max', label: 'Max' },
];

type Settings = StudioSettings;

function Switch({ on, onChange, labelledBy, disabled }: { on: boolean; onChange: (next: boolean) => void; labelledBy: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-labelledby={labelledBy} disabled={disabled}
      className={`studio-switch${on ? ' is-on' : ''}`} onClick={() => onChange(!on)}>
      <span aria-hidden="true" />
    </button>
  );
}

function useSettingsFile() {
  const api = window.electronAPI;
  const [settings, setSettings] = useState<Settings | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try { setSettings(await api?.getSettings() ?? {}); } catch { setSettings({}); }
  }, [api]);
  useEffect(() => { queueMicrotask(() => void reload()); }, [reload]);
  const save = useCallback(async (patch: (s: Settings) => Settings) => {
    if (!settings || !api?.saveSettings) return;
    const { _metadata: _ignored, ...current } = settings;
    void _ignored;
    const next = patch(structuredClone(current));
    await api.saveSettings(next);
    setSettings({ ...next, _metadata: settings._metadata });
    setSaved('Saved');
    window.setTimeout(() => setSaved(null), 1800);
  }, [api, settings]);
  return { settings, save, saved, reload };
}

// ---------------------------------------------------------------------------

function ModelsSection({ settings, save }: { settings: Settings | null; save: (p: (s: Settings) => Settings) => Promise<void> }) {
  const { selection, providers, loaded, loadProviders, setSelection } = useChatModel();
  const [tests, setTests] = useState<Record<string, { ok: boolean; message: string } | 'running'>>({});
  const [timeout, setTimeoutValue] = useState('');
  const [auth, setAuth] = useState<CliAuthStatus | null>(null);
  const readAuth = useCallback(() => window.electronAPI?.getCliAuth?.().then(setAuth).catch(() => setAuth(null)), []);
  useEffect(() => { if (!loaded) void loadProviders(); }, [loaded, loadProviders]);
  useEffect(() => { void readAuth(); }, [readAuth]);
  useEffect(() => { setTimeoutValue(String(settings?.llm?.timeoutSeconds ?? 600)); }, [settings?.llm?.timeoutSeconds]);
  const installed = providers.filter((p) => p.installed);
  const current = providers.find((p) => p.providerId === selection.provider);

  const test = async (providerId: string) => {
    setTests((t) => ({ ...t, [providerId]: 'running' }));
    try {
      const result = await window.electronAPI!.testLLM(providerId);
      setTests((t) => ({ ...t, [providerId]: { ok: Boolean(result?.ok), message: String(result?.message || (result?.ok ? 'Connected' : 'Failed')) } }));
    } catch (error) {
      setTests((t) => ({ ...t, [providerId]: { ok: false, message: error instanceof Error ? error.message : 'Failed' } }));
    }
  };

  return (
    <div className="studio-settings-stack">
      <header><h1>Models</h1><p>The director runs through a CLI on this computer. Switching models keeps the conversation.</p></header>
      <section className="studio-card">
        <h2>Default for new chats</h2>
        <div className="studio-grid-2">
          <label className="studio-field">
            <span>Model</span>
            <select value={`${selection.provider}::${selection.model}`} data-testid="settings-model"
              onChange={(e) => { const [provider, model] = e.target.value.split('::'); setSelection({ provider, model }); }}>
              {installed.flatMap((p) => p.models.map((m) => (
                <option key={`${p.providerId}::${m.modelId}`} value={`${p.providerId}::${m.modelId}`}>{p.label} · {m.label}</option>
              )))}
            </select>
          </label>
          <div className="studio-field">
            <span>Effort</span>
            <div className="studio-segment" role="group" aria-label="Effort">
              {EFFORTS.map((e) => (
                <button key={e.id} type="button" aria-pressed={selection.effort === e.id} disabled={current?.efforts.length === 0}
                  className={selection.effort === e.id ? 'is-active' : ''} onClick={() => setSelection({ effort: e.id })}>{e.label}</button>
              ))}
            </div>
          </div>
        </div>
        <div className="studio-row">
          <label htmlFor="st-timeout">Give up on a turn after</label>
          <span className="studio-inline">
            <input id="st-timeout" type="number" min={60} max={1800} value={timeout} onChange={(e) => setTimeoutValue(e.target.value)}
              onBlur={() => void save((s) => ({ ...s, llm: { ...(s.llm || {}), timeoutSeconds: Math.max(60, Math.min(1800, Number(timeout) || 600)) } }))} />
            sec
          </span>
        </div>
      </section>
      <section className="studio-card is-list">
        <div className="studio-card-head">
          <h2>CLIs on this computer</h2>
          <button type="button" className="studio-btn-ghost" onClick={() => { void loadProviders(); void readAuth(); }}><RefreshCw size={14} aria-hidden="true" />Rescan</button>
        </div>
        {!loaded ? <p className="studio-faint">Looking for installed CLIs…</p> : null}
        {providers.map((p) => {
          const result = tests[p.providerId];
          const signedIn = auth?.clis[p.providerId]?.signed_in;
          return (
            <div key={p.providerId} className={`studio-list-row${p.installed ? '' : ' is-muted'}`} data-testid="settings-cli-row">
              <span className="studio-list-icon" aria-hidden="true"><Terminal size={16} /></span>
              <div className="studio-list-main">
                <strong>{p.label}</strong>
                <code>{p.installed ? p.path : 'not found on PATH'}</code>
                {result && result !== 'running' ? <small className={result.ok ? 'is-good' : 'is-bad'}>{result.message}</small> : null}
              </div>
              <span className={`studio-tag ${p.installed ? 'is-good' : ''}`}>{p.installed ? (p.tools ? 'Found · tools' : 'Found') : 'Not installed'}</span>
              {p.installed && auth ? (
                <span className={`studio-tag ${signedIn ? 'is-good' : signedIn === false ? 'is-bad' : ''}`} data-testid="settings-cli-auth"
                  title={auth.clis[p.providerId]?.detail}>
                  {signedIn ? 'Signed in' : signedIn === false ? 'Signed out' : 'Sign-in unknown'}
                </span>
              ) : null}
              <CliSetupButton id={p.providerId} installed={p.installed} onDone={() => { void loadProviders(); void readAuth(); }} />
              {p.installed ? (
                <button type="button" className="studio-btn-ghost" disabled={result === 'running'} onClick={() => void test(p.providerId)}>
                  {result === 'running' ? 'Testing…' : 'Test'}
                </button>
              ) : null}
            </div>
          );
        })}
      </section>
      <ClaudeTokenCard auth={auth} onChange={() => void readAuth()} />
      <StoryModelCard />
    </div>
  );
}

const CLAUDE_TOKEN = 'CLAUDE_CODE_OAUTH_TOKEN';

/** Claude's browser sign-in can lapse; a long-lived token saved here keeps every launch signed in. */
function ClaudeTokenCard({ auth, onChange }: { auth: CliAuthStatus | null; onChange: () => void }) {
  const api = window.electronAPI;
  const [value, setValue] = useState('');
  const [state, setState] = useState<string | null>(null);
  const claude = auth?.clis.claude;
  if (!api?.saveCliCredential || !claude?.installed) return null;
  const saved = claude.saved.includes(CLAUDE_TOKEN);
  const act = async (work: () => Promise<unknown>, done: string) => {
    setState('Working…');
    try { await work(); setValue(''); setState(done); onChange(); }
    catch (error) { setState(error instanceof Error ? error.message : 'That did not work.'); }
  };
  return (
    <section className="studio-card" data-testid="settings-claude-token">
      <h2><KeyRound size={15} aria-hidden="true" /> Keep Claude signed in</h2>
      <p className="studio-faint">
        Claude's browser sign-in can expire. A long-lived token from <code>claude setup-token</code> keeps the director
        signed in on every launch. It is stored only for your Windows user in <code>{auth?.store}</code>.
      </p>
      {saved ? (
        <div className="studio-row">
          <span className="studio-good"><Check size={13} aria-hidden="true" /> Token saved</span>
          <button type="button" className="studio-btn-ghost" onClick={() => void act(() => api.forgetCliCredential(CLAUDE_TOKEN), 'Token removed')}>Forget</button>
        </div>
      ) : (
        <>
          <div className="studio-row">
            <span>1. Create a token (opens a window and your browser)</span>
            <button type="button" className="studio-btn-ghost" onClick={() => void act(() => api.runCliSetup('claude', 'token'), 'Paste the token below')}>Get token</button>
          </div>
          <div className="studio-row">
            <label htmlFor="st-claude-token">2. Paste it here</label>
            <span className="studio-inline">
              <input id="st-claude-token" type="password" autoComplete="off" spellCheck={false} value={value}
                placeholder="sk-ant-oat…" onChange={(e) => setValue(e.target.value)} />
              <button type="button" className="studio-btn-primary" disabled={!value.trim()}
                onClick={() => void act(() => api.saveCliCredential(CLAUDE_TOKEN, value), 'Token saved')}>Save</button>
            </span>
          </div>
        </>
      )}
      {state ? <p className="studio-faint" role="status">{state}</p> : null}
    </section>
  );
}

const STORY_MODEL_LABEL: Record<string, string> = {
  'codex:gpt-6.1-sol': 'Codex · GPT-6.1 Sol', 'codex:gpt-6-luna': 'Codex · GPT-6 Luna',
  'agy:gemini-3.8-flash': 'Gemini 3.8 Flash', 'agy:flash': 'Gemini Flash', 'agy:pro': 'Gemini Pro', 'agy:flash_lite': 'Gemini Flash Lite',
};
const storyKey = (o: Partial<StoryModelOption>) => `${o.providerId}:${o.modelId}:${o.reasoningEffort}`;

/** Which CLI writes the story in the World stage; the chat model is chosen separately. */
function StoryModelCard() {
  const api = window.electronAPI;
  const [config, setConfig] = useState<StoryModelConfig | null>(null);
  const [state, setState] = useState<string | null>(null);
  useEffect(() => { void api?.getStoryModel().then(setConfig).catch(() => setState('The story model could not be read.')); }, [api]);
  const choose = async (key: string) => {
    const option = config?.options.find((o) => storyKey(o) === key);
    if (!option || !api) return;
    try {
      const saved = await api.setStoryModel({ ...option, expectedRevision: config?.configRevision ?? 0 });
      setConfig({ ...saved, options: config?.options ?? [] });
      setState('Saved');
    } catch { setState('The story model could not be saved.'); }
  };
  return (
    <section className="studio-card">
      <h2>Story writing</h2>
      <p className="studio-faint">The CLI that writes the world, cast and story when a World stage runs.</p>
      <label className="studio-field">
        <span>Model</span>
        <select value={config ? storyKey(config) : ''} onChange={(e) => void choose(e.target.value)} data-testid="settings-story-model" disabled={!config}>
          {(config?.options ?? []).map((o) => (
            <option key={storyKey(o)} value={storyKey(o)}>
              {STORY_MODEL_LABEL[`${o.providerId}:${o.modelId}`] ?? `${o.providerId} · ${o.modelId}`} · {o.reasoningEffort}
            </option>
          ))}
        </select>
      </label>
      {state ? <p className={state === 'Saved' ? 'studio-good' : 'studio-form-error'} role="status">{state === 'Saved' ? <Check size={13} /> : null} {state}</p> : null}
    </section>
  );
}

// ---------------------------------------------------------------------------

function HiggsfieldSection({ onRoutes }: { onRoutes: () => void }) {
  const api = window.electronAPI;
  const [status, setStatus] = useState<HiggsfieldCLIStatus | null>(null);
  const [login, setLogin] = useState<HiggsfieldLoginStatus | null>(null);
  const [credits, setCredits] = useState<number | null>(null);
  const [plan, setPlan] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const awaiting = login?.state === 'awaiting_browser';
  const connected = Boolean(status?.authenticated);

  const read = useCallback(async (live: boolean) => {
    if (!api?.getHiggsfieldCLIStatus) throw new Error('The local connection is unavailable.');
    const next = await api.getHiggsfieldCLIStatus(live);
    setStatus(next);
    setLogin(next.login ?? null);
    if (live && next.authenticated) {
      try {
        const account = await api.getHiggsfieldAccount();
        setCredits(Number.isFinite(account.credits) ? account.credits : null);
        setPlan(account.subscription_plan_type ?? null);
      } catch { setCredits(null); }
    }
    window.dispatchEvent(new Event('morpheus:higgsfield-changed'));
  }, [api]);

  useEffect(() => {
    void read(false).catch(() => {
      setStatus({ installed: true, authenticated: false, state: 'unchecked', version: null, paid_generation_verified: false, message: 'Status could not be read. You can still open Higgsfield sign-in.' });
      setError('Higgsfield status is unavailable. Connect still opens the sign-in window.');
    });
  }, [read]);
  useEffect(() => {
    if (!awaiting) return;
    const timer = window.setInterval(() => { void read(false).catch(() => undefined); }, 2000);
    return () => window.clearInterval(timer);
  }, [awaiting, read]);
  useEffect(() => {
    if (login?.state === 'completed') void read(true).catch(() => setError('Signed in, but the account could not be checked.'));
  }, [login?.state, login?.session_id, read]);

  const act = async (action: 'connect' | 'check' | 'cancel') => {
    if (!api) return;
    setBusy(true); setError(null);
    try {
      if (action === 'check') await read(true);
      else if (action === 'cancel') setLogin(await api.cancelHiggsfieldCLILogin(login?.session_id ?? ''));
      else {
        const started = await api.authorizeHiggsfieldCLI();
        setLogin(started);
        if (started?.state !== 'awaiting_browser') await read(false);
      }
    } catch {
      setError('The Higgsfield CLI did not respond. Check that it is installed, then try again.');
    } finally { setBusy(false); }
  };

  return (
    <div className="studio-settings-stack">
      <header><h1>Higgsfield</h1><p>Every image and video renders on your own Higgsfield account and monthly credits. No API keys.</p></header>
      {status && !status.installed ? (
        <section className="studio-card is-warn" data-testid="hf-missing">
          <h2>Higgsfield CLI not found</h2>
          <p className="studio-faint">One click installs the official Higgsfield CLI and opens its browser sign-in.</p>
          <div className="studio-actions">
            <CliSetupButton id="higgsfield" installed={false} onDone={() => void read(true).catch(() => undefined)} />
            <button type="button" className="studio-btn-ghost" onClick={() => void act('check')} disabled={busy}><RefreshCw size={14} />Check again</button>
          </div>
        </section>
      ) : awaiting ? (
        <section className="studio-card is-info" role="status" data-testid="hf-waiting">
          <div className="studio-hf-row">
            <span className="studio-spinner" aria-hidden="true" />
            <div><h2>Finish signing in in your browser</h2><p className="studio-faint">{login?.message || 'Waiting for Higgsfield to confirm…'}</p></div>
            <button type="button" className="studio-btn-ghost" onClick={() => void act('cancel')} disabled={busy}>Cancel</button>
          </div>
        </section>
      ) : connected ? (
        <>
          <section className="studio-card is-good" data-testid="hf-connected">
            <div className="studio-hf-row">
              <span className="studio-hf-icon is-good" aria-hidden="true"><Check size={22} /></span>
              <div><h2>Connected</h2><p className="studio-faint">{[plan, status?.version ? `CLI ${status.version}` : null].filter(Boolean).join(' · ') || 'Higgsfield CLI session stored locally'}</p></div>
              <div className="studio-hf-credits"><strong>{credits !== null ? credits.toFixed(0) : '—'}</strong><small>credits left</small></div>
            </div>
          </section>
          <div className="studio-actions">
            <button type="button" className="studio-btn-ghost" onClick={() => void act('check')} disabled={busy}><RefreshCw size={14} />{busy ? 'Checking…' : 'Check connection'}</button>
            <button type="button" className="studio-btn-ghost" onClick={onRoutes}>Model routes</button>
            <CliSetupButton id="higgsfield" installed onDone={() => void read(true).catch(() => undefined)} />
          </div>
        </>
      ) : (
        <section className="studio-card is-warn" data-testid="hf-disconnected">
          <div className="studio-hf-row">
            <span className="studio-hf-icon is-warn" aria-hidden="true"><Link2 size={22} /></span>
            <div><h2>{status ? 'Not connected' : 'Checking…'}</h2><p className="studio-faint">{status?.message || 'Nothing can render until you connect. Chat, story and storyboard text still work.'}</p></div>
            <button type="button" className="studio-btn-primary is-lg" onClick={() => void act('connect')} disabled={busy} data-testid="hf-connect">
              <ExternalLink size={15} aria-hidden="true" />Connect to Higgsfield
            </button>
          </div>
          <ol className="studio-steps">
            <li><span>01</span>Your browser opens Higgsfield</li>
            <li><span>02</span>Sign in and approve</li>
            <li><span>03</span>This page turns green by itself</li>
          </ol>
        </section>
      )}
      {error ? <p className="studio-form-error" role="alert">{error}</p> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------

function MediaSection() {
  const [routes, setRoutes] = useState<Record<string, HiggsfieldRoute> | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    window.electronAPI?.getHiggsfieldRoutes().then(setRoutes).catch(() => setFailed(true));
  }, []);
  const rows: { key: string; label: string }[] = [
    { key: 'base_image_edit', label: 'Cast portraits & variants' },
    { key: 'initial_image', label: 'Props & locations' },
    { key: 'comic_page', label: 'Comic pages' },
    { key: 'video', label: 'Video' },
    { key: 'voiceover', label: 'Voiceover' },
  ];
  return (
    <div className="studio-settings-stack">
      <header><h1>Media</h1><p>Which model makes what. Read from the studio's route table, so this is what actually runs.</p></header>
      <section className="studio-card is-list" data-testid="media-routes">
        <div className="studio-route-head"><span>For</span><span>First choice</span><span>If it fails</span></div>
        {failed ? <p className="studio-form-error">The route table could not be read.</p> : null}
        {!routes && !failed ? <p className="studio-faint">Reading routes…</p> : null}
        {routes ? rows.map((row) => {
          const route = routes[row.key];
          return (
            <div key={row.key} className="studio-route-row">
              <strong>{row.label}</strong>
              <span className={route ? '' : 'is-warn'}>{route ? `${route.display_name}${route.params?.resolution ? ` · ${route.params.resolution}` : ''}` : 'Not connected yet'}</span>
              <span className="studio-faint">{route?.fallback_display_name ?? '—'}</span>
            </div>
          );
        }) : null}
      </section>
      <section className="studio-card">
        <h2>Spending</h2>
        <p className="studio-faint">Paid renders always ask in the chat first. You see what will render and click Render; nothing is charged before that.</p>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------

function EngineSection({ settings, save, saved }: { settings: Settings | null; save: (p: (s: Settings) => Settings) => Promise<void>; saved: string | null }) {
  const api = window.electronAPI;
  const [status, setStatus] = useState<EngineStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [setup, setSetup] = useState<string | null>(null);
  const [python, setPython] = useState('');
  const check = useCallback(async () => {
    setChecking(true);
    try { setStatus(await api?.getEngineStatus() ?? null); } catch { setStatus(null); } finally { setChecking(false); }
  }, [api]);
  useEffect(() => { void check(); }, [check]);
  useEffect(() => { setPython(String(settings?.servers?.pythonPath ?? 'auto')); }, [settings?.servers?.pythonPath]);
  const ready = Boolean(status?.engine.ok);
  const runSetup = async () => {
    setSetup('A setup window is installing the engine…');
    try {
      const result = await api?.setupEngine();
      setSetup(result?.ok ? 'Engine installed.' : 'Setup did not finish; see the setup window.');
    } catch (error) { setSetup(error instanceof Error ? error.message : 'Setup could not start.'); }
    await check();
  };
  return (
    <div className="studio-settings-stack">
      <header className="studio-settings-head-row">
        <div><h1>Engine</h1><p>The Python engine on this computer writes stories, directs media and cuts the film.</p></div>
        <div className="studio-actions">
          <button type="button" className="studio-btn-ghost" onClick={() => void check()} disabled={checking}><RefreshCw size={14} aria-hidden="true" />{checking ? 'Checking…' : 'Check'}</button>
          <button type="button" className="studio-btn-ghost" onClick={() => void api?.restartApp()}>Restart app</button>
        </div>
      </header>
      <section className={`studio-card ${status ? (ready ? 'is-good' : 'is-warn') : ''}`} data-testid="engine-card">
        <div className="studio-server-head">
          <div><h2>{!status ? 'Checking…' : ready ? 'Ready' : 'Needs setup'}</h2>
            <small className="studio-faint">{status?.engine.version ? `Python ${status.engine.version}` : status?.engine.error || 'Python environment'}</small></div>
          <span className={`studio-tag ${ready ? 'is-good' : status ? 'is-bad' : ''}`}>{ready ? 'Running' : status ? 'Not ready' : '…'}</span>
        </div>
        {status ? <code>{status.engine.python}{status.engine.managed ? ' · studio environment' : ''}</code> : null}
        {status && !ready && api?.isElectron ? (
          <div className="studio-actions">
            <button type="button" className="studio-btn-primary" onClick={() => void runSetup()} data-testid="engine-setup">Set up the engine</button>
            <small className="studio-faint">Creates its own Python environment and installs what it needs. Needs Python 3.11+.</small>
          </div>
        ) : null}
        {setup ? <p className="studio-faint" role="status">{setup}</p> : null}
      </section>
      <section className="studio-card">
        <label className="studio-field">
          <span>Python interpreter</span>
          <input type="text" value={python} onChange={(e) => setPython(e.target.value)}
            onBlur={() => void save((s) => ({ ...s, servers: { ...(s.servers || {}), pythonPath: python.trim() || 'auto' } })).then(check)} />
          <small className="studio-faint">Leave on auto to use the studio environment once it is set up.</small>
        </label>
        {saved ? <p className="studio-good" role="status"><Check size={13} /> {saved}</p> : null}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------

function StorageSection({ settings, save }: { settings: Settings | null; save: (p: (s: Settings) => Settings) => Promise<void> }) {
  const api = window.electronAPI;
  const [effective, setEffective] = useState<string | null>(null);
  useEffect(() => { void api?.getEngineStatus().then((s) => setEffective(s.projectsDir)).catch(() => undefined); }, [api]);
  const projectsDir = settings?.workspace?.defaultProjectsDir || '';
  const shown = projectsDir || effective || '';
  return (
    <div className="studio-settings-stack">
      <header><h1>Storage</h1><p>Everything stays on this computer. Each project keeps its own database and chat in its folder.</p></header>
      <section className="studio-card is-list">
        <div className="studio-list-row">
          <div className="studio-list-main"><strong>New projects go to</strong><code>{shown || 'Morpheus Projects'}</code></div>
          <button type="button" className="studio-btn-ghost" onClick={async () => {
            const dir = await api?.selectDirectory();
            if (dir) await save((s) => ({ ...s, workspace: { ...(s.workspace || {}), defaultProjectsDir: dir } }));
          }}>Change</button>
          {shown ? <button type="button" className="studio-btn-ghost" onClick={() => void api?.openInExplorer(shown)}>Open</button> : null}
        </div>
        <div className="studio-list-row">
          <div className="studio-list-main"><strong>Settings file</strong><code>{settings?._metadata?.settingsPath ?? '~/.morpheuswire/settings.json'}</code></div>
          <button type="button" className="studio-btn-ghost" onClick={() => void api?.openSettingsFile()}>Show file</button>
        </div>
      </section>
    </div>
  );
}

function GeneralSection({ settings, save }: { settings: Settings | null; save: (p: (s: Settings) => Settings) => Promise<void> }) {
  const [motion, setMotion] = useState(studioReducedMotion());
  const [reopen, setReopen] = useState(() => { try { return localStorage.getItem('morpheus.reopenLast') === '1'; } catch { return false; } });
  return (
    <div className="studio-settings-stack">
      <header><h1>General</h1></header>
      <section className="studio-card is-list">
        <div className="studio-list-row">
          <div className="studio-list-main"><strong id="gn-motion">Reduce motion</strong><small className="studio-faint">Stops the logo and progress animations</small></div>
          <Switch labelledBy="gn-motion" on={motion} onChange={(on) => { setMotion(on); setStudioReducedMotion(on); }} />
        </div>
        <div className="studio-list-row">
          <div className="studio-list-main"><strong id="gn-reopen">Reopen the last project on launch</strong><small className="studio-faint">Skips the shelf after the splash</small></div>
          <Switch labelledBy="gn-reopen" on={reopen} onChange={(on) => { setReopen(on); try { if (on) localStorage.setItem('morpheus.reopenLast', '1'); else localStorage.removeItem('morpheus.reopenLast'); } catch { /* best effort */ } }} />
        </div>
        <div className="studio-list-row">
          <div className="studio-list-main"><strong id="gn-dev">Developer tools</strong><small className="studio-faint">Opens the inspector with the app (after restart)</small></div>
          <Switch labelledBy="gn-dev" on={Boolean(settings?.electron?.devTools)} onChange={(on) => void save((s) => ({ ...s, electron: { ...(s.electron || {}), devTools: on } }))} />
        </div>
      </section>
    </div>
  );
}

export function SettingsPage({ section, onSection, onBack, backLabel }: {
  section: SettingsSection;
  onSection: (section: SettingsSection) => void;
  onBack: () => void;
  backLabel: string;
}) {
  const { settings, save, saved } = useSettingsFile();
  return (
    <div className="studio-settings" data-testid="settings-page">
      <nav className="studio-settings-nav" aria-label="Settings sections">
        <button type="button" className="studio-settings-back" onClick={onBack}><ChevronLeft size={15} aria-hidden="true" />{backLabel}</button>
        {SECTIONS.map((s) => (
          <button key={s.id} type="button" aria-current={section === s.id ? 'page' : undefined}
            className={section === s.id ? 'is-active' : ''} onClick={() => onSection(s.id)} data-testid={`settings-nav-${s.id}`}>
            {s.label}
          </button>
        ))}
      </nav>
      <main className="studio-settings-main">
        {section === 'models' ? <ModelsSection settings={settings} save={save} /> : null}
        {section === 'higgsfield' ? <HiggsfieldSection onRoutes={() => onSection('media')} /> : null}
        {section === 'media' ? <MediaSection /> : null}
        {section === 'engine' ? <EngineSection settings={settings} save={save} saved={saved} /> : null}
        {section === 'storage' ? <StorageSection settings={settings} save={save} /> : null}
        {section === 'general' ? <GeneralSection settings={settings} save={save} /> : null}
      </main>
    </div>
  );
}
