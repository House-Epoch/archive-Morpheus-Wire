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
  const awaiting = login?.state === 'awaiting_browser';

  async function readStatus(live: boolean) {
    const api = window.electronAPI;
    if (!api?.getHiggsfieldCLIStatus) throw new Error('Local CLI bridge unavailable');
    const next = await api.getHiggsfieldCLIStatus(live);
    if (typeof next.installed !== 'boolean') throw new Error('Invalid CLI status');
    setStatus(next); setLogin(next.login ?? null); setError('');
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
      Paid media submission remains a separate pipeline authorization.
    </p>
  </section>;
}
