import { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, ExternalLink, Loader2, RefreshCw } from 'lucide-react';

const buttonStyle = { padding: '9px 12px', borderRadius: '8px', border: '1px solid rgba(56,189,248,0.3)',
  background: 'rgba(56,189,248,0.08)', color: '#bae6fd', display: 'inline-flex', alignItems: 'center',
  gap: '6px', fontSize: '12px', cursor: 'pointer' };

export function HiggsfieldAuthorization() {
  const [status, setStatus] = useState<HiggsfieldCLIStatus | null>(null);
  const [login, setLogin] = useState<HiggsfieldLoginStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [credits, setCredits] = useState<number | null>(null);
  const [estimate, setEstimate] = useState<number | null>(null);
  const [estimateModel, setEstimateModel] = useState<string | null>(null);
  const [estimateRoute, setEstimateRoute] = useState<string | null>(null);
  const [financeState, setFinanceState] = useState<'unchecked' | 'ready' | 'unavailable'>('unchecked');
  const [selectedRoute, setSelectedRoute] = useState('initial_image');
  const [routes, setRoutes] = useState<Record<string, any>>({});
  const awaiting = login?.state === 'awaiting_browser';

  async function readStatus(live: boolean) {
    const api = window.electronAPI;
    if (!api?.getHiggsfieldCLIStatus) throw new Error('Local CLI bridge unavailable');
    const next = await api.getHiggsfieldCLIStatus(live);
    if (typeof next.installed !== 'boolean') throw new Error('Invalid CLI status');
    setStatus(next); setLogin(next.login ?? null); setError('');
    if (live && next.authenticated) {
      try {
        const [account, cost, routeMap] = await Promise.all([
          api.getHiggsfieldAccount(), api.getHiggsfieldCost(selectedRoute), api.getHiggsfieldRoutes(),
        ]);
        if (!Number.isFinite(account.credits) || !Number.isFinite(cost.credits)) throw new Error('Invalid credit response');
        setCredits(account.credits); setEstimate(cost.credits); setRoutes(routeMap); setFinanceState('ready');
      } catch { setFinanceState('unavailable'); }
    }
  }
  async function readEstimate(route: string) {
    try {
      const api = window.electronAPI;
      if (!api?.getHiggsfieldCost) throw new Error('Local CLI bridge unavailable');
      const result = await api.getHiggsfieldCost(route);
      if (!Number.isFinite(result.credits)) throw new Error('Invalid estimate');
      setEstimate(result.credits); setEstimateModel(result.model); setEstimateRoute(route); setFinanceState('ready');
    } catch {
      setEstimate(null); setEstimateModel(null); setEstimateRoute(null); setFinanceState('unavailable');
    }
  }
  useEffect(() => {
    let mounted = true;
    if (!window.electronAPI?.getHiggsfieldCLIStatus) {
      setError('The local desktop connection is unavailable.');
      return;
    }
    void window.electronAPI.getHiggsfieldCLIStatus(false).then(next => {
      if (!mounted) return;
      if (typeof next.installed !== 'boolean') throw new Error('Invalid CLI status');
      setStatus(next); setLogin(next.login ?? null);
    }).catch(() => { if (mounted) setError('CLI status is unavailable. Open Studio on localhost and retry.'); });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    if (!awaiting) return;
    const timer = window.setInterval(() => {
      void readStatus(false).catch(() => setError('Sign-in status is unavailable. Check the connection again.'));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [awaiting]);

  useEffect(() => {
    if (login?.state === 'completed') {
      void readStatus(true).catch(() => setError('Browser sign-in finished, but the account connection could not be checked.'));
    }
  }, [login?.state, login?.session_id]);

  useEffect(() => {
    if (status?.authenticated) void readEstimate(selectedRoute);
  }, [selectedRoute]);

  async function act(action: 'login' | 'check' | 'cancel') {
    if (!window.electronAPI) return;
    setBusy(true); setError('');
    try {
      if (action === 'check') await readStatus(true);
      else {
        const result = action === 'login' ? await window.electronAPI.authorizeHiggsfieldCLI()
          : await window.electronAPI.cancelHiggsfieldCLILogin(login?.session_id ?? '');
        if (!result.state || !result.message) throw new Error('Invalid sign-in response');
        setLogin(result);
      }
    } catch {
      setError('The local CLI action failed. Open Studio on localhost, then retry the connection check.');
    } finally { setBusy(false); }
  }

  return <section aria-label="Higgsfield CLI authorization" style={{ padding: '16px', borderRadius: '10px',
    background: 'rgba(56,189,248,0.06)', border: '1px solid rgba(56,189,248,0.2)' }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
      {status?.authenticated ? <CheckCircle2 size={16} color="#4ade80" /> : <AlertCircle size={16} color="#facc15" />}
      <strong style={{ fontSize: '14px' }}>Higgsfield account</strong>
      {status?.version && <span style={{ fontSize: '11px', color: '#94a3b8' }}>CLI {status.version}</span>}
    </div>
    <div role="status" aria-live="polite" data-request-id={status?.request_id}
      style={{ fontSize: '12px', lineHeight: '1.6', color: '#cbd5e1' }}>
      {awaiting ? login.message : status?.message || 'Checking local CLI availability…'}
      {login && !awaiting && <p style={{ margin: '6px 0' }}>{login.message}</p>}
      {financeState === 'ready' && <p style={{ margin: '6px 0' }}>
        <label>Estimate route: <select value={selectedRoute} onChange={event => { setEstimate(null); setEstimateModel(null); setEstimateRoute(null); setFinanceState('unchecked'); setSelectedRoute(event.target.value); }} style={{ marginLeft: 6, background: '#111827', color: '#e2e8f0' }}>
          <option value="initial_image">New image — Soul 2 → Z Image</option>
          <option value="base_image_edit">Existing base — GPT Image 2.5 Flair → Nano Banana 2 Lite</option>
          <option value="video">Video — Seedance 2.5 480p standard → Grok Video 1.5</option>
        </select></label><br />
        Available credits: <strong>{credits?.toFixed(2)}</strong>. {estimateRoute === selectedRoute && estimate !== null ? <>Informational estimate for <strong>{estimateModel}</strong>: <strong>{estimate.toFixed(2)} credits</strong>.</> : <>Checking the selected route estimate…</>}
        {routes[selectedRoute]?.params?.resolution && <> Resolution: <strong>{routes[selectedRoute].params.resolution}</strong>.</>}
        {routes[selectedRoute]?.params?.bitrate_mode && <> Bitrate: <strong>{routes[selectedRoute].params.bitrate_mode}</strong>.</>}
        <br /><span style={{ color: '#94a3b8' }}>Checked from the official CLI; estimate is for the displayed model and fixed reference prompt and does not submit a job.</span>
      </p>}
      {financeState === 'unavailable' && <p style={{ margin: '6px 0', color: '#fca5a5' }}>Credit balance or cost estimate is unavailable from the official CLI.</p>}
    </div>
    {error && <p role="alert" style={{ fontSize: '12px', color: '#fca5a5' }}>{error}</p>}
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '12px' }}>
      <button type="button" style={buttonStyle} disabled={busy || awaiting || !status?.installed}
        onClick={() => void act('login')}>
        {awaiting ? <Loader2 size={14} className="btn-spinner" /> : <ExternalLink size={14} />}
        {awaiting ? 'Waiting for browser approval' : 'Sign in with Higgsfield'}
      </button>
      <button type="button" style={buttonStyle} disabled={busy || !status?.installed}
        onClick={() => void act('check')}><RefreshCw size={14} />Check account connection</button>
      {awaiting && <button type="button" style={buttonStyle} disabled={busy}
        onClick={() => void act('cancel')}>Cancel sign-in</button>}
    </div>
    <p style={{ margin: '12px 0 0', fontSize: '11px', color: '#94a3b8', lineHeight: '1.6' }}>
      Sign-in uses the official CLI and your browser. Credentials stay with the CLI.
      This check does not generate media, enable MCP, or authorize spending.
      Credits and estimates are informational only. Paid media submission is authorized by the project's agreed duration and scope; exceeding that agreement requires a new user decision.
    </p>
  </section>;
}
