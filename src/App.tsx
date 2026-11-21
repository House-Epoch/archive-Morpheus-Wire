import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import type { EmailOtpType, Session, SupabaseClient } from '@supabase/supabase-js';
import { AnimatedLogo } from './brand/MorpheusLogo';
import { api, formatBytes, formatDate, loadConfig, supabaseFor, type AccountStatus, type Me, type SiteConfig, type Terms } from './config';
import { Branding } from './Branding';
import { CloudConnectors, type Services } from './CloudConnectors';
import { useCloudToken } from './cloudToken';
import { Consent } from './Consent';
import { SiteMenu, type MenuItem } from './SiteMenu';
import { STUDIO_RETURN } from './studio/Balances';
import { StudioPage } from './studio/StudioPage';
import { ConnectionsVaultPanel } from './studio/v2/ConnectionsVaultPanel';
import { preserveReturnHash, resolveProjectLocation } from './studio/v2/resolveProjectLocation.mjs';
import { WaveApproval } from './WaveApproval';
import { Workspace } from './Workspace';

const Arrow = () => <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg>;

/** The app's launch splash, as a page: the mark, the name, one line, and whatever this step needs. */
export function Splash({ compact = false, wide = false, xwide = false, line, children, version, stage, aside }: {
  compact?: boolean; wide?: boolean; xwide?: boolean; line?: string; children?: ReactNode; version?: string; stage: string; aside?: ReactNode;
}) {
  return (
    <>
    <main className={`splash${compact ? ' is-compact' : ''}${wide ? ' is-wide' : ''}${xwide ? ' is-xwide' : ''}`} data-testid={`stage-${stage}`}>
      <div className="splash-glow" aria-hidden="true" />
      <div className="splash-mark" aria-hidden="true">
        <AnimatedLogo size={compact ? 84 : 168} density="high" strokeMul={1.25} />
      </div>
      <h1 className="splash-name"><span>MORPHEUS</span><em>WIRE</em></h1>
      {line ? <p className="splash-line" key={line}>{line}</p> : null}
      <div className="splash-body" key={stage}>{children}</div>
      <footer className="splash-foot">Experimental · Internal preview{version ? ` · v${version}` : ''}</footer>
    </main>
    {aside}
    </>
  );
}

/**
 * A provider sign-in started from the Studio's payer picker returns to #/connectors?tab=media&provider=…&status=…
 * (the one Morpheus sign-in return). If this tab started it in the Studio, go back to that Studio page with the result.
 */
function studioReturn() {
  const back = sessionStorage.getItem(STUDIO_RETURN);
  const [page, q] = window.location.hash.replace(/^#\/?/, '').split('?');
  if (!back || page !== 'connectors' || !q) return;
  const query = new URLSearchParams(q);
  if (!query.get('provider') || !query.get('status')) return;
  sessionStorage.removeItem(STUDIO_RETURN);
  const resolved = resolveProjectLocation(back);
  if (!resolved.ok || (resolved.kind !== 'project' && resolved.kind !== 'shelf')) return;
  query.delete('tab');
  const sep = back.includes('?') ? '&' : '?';
  history.replaceState(null, '', window.location.pathname + window.location.search + back + sep + query.toString());
}

/** Which view the card shows: the flow, the person's settings, or the team console. */
function useRoute() {
  const read = () => {
    studioReturn();
    // Deep links to Studio projects resolve deterministically across refresh & sign-in without an in-memory shelf pick.
    const hash = preserveReturnHash(window.location.hash);
    if (hash !== window.location.hash && window.location.hash.startsWith('#/studio')) {
      history.replaceState(null, '', window.location.pathname + window.location.search + hash);
    }
    return hash.replace(/^#\/?/, '');
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onHash = () => setRoute(read());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  const go = useCallback((to: string) => { window.location.hash = to ? `/${to}` : ''; }, []);
  return [route, go] as const;
}

type Step = 'email' | 'signin' | 'signup' | 'sent' | 'recover-code' | 'recover-password';
const CODE_DIGITS = 8;
// Local dev only: `vite --mode studio` with VITE_STUDIO_DEV_NO_AUTH=1, served on localhost. Never true in a production build.
const DEV_NO_AUTH = import.meta.env.DEV && import.meta.env.MODE === 'studio' && import.meta.env.VITE_STUDIO_DEV_NO_AUTH === '1'
  && ['localhost', '127.0.0.1'].includes(window.location.hostname);
const DEV_NO_AUTH_TOKEN = 'dev-no-auth';

/** The page's address after an email link: ?token_hash=…&type=email. */
function emailLinkParams() {
  const params = new URLSearchParams(window.location.search);
  const tokenHash = params.get('token_hash');
  const type = params.get('type');
  return tokenHash && type ? { tokenHash, type } : null;
}

function Studio({ config, supabase }: { config: SiteConfig; supabase: SupabaseClient }) {
  const [route, go] = useRoute();
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [email, setEmail] = useState('');
  const [step, setStep] = useState<Step>('email');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [terms, setTerms] = useState<Record<string, Terms>>({});
  const [agreed, setAgreed] = useState(false);
  const [started, setStarted] = useState(false);
  const [userCount, setUserCount] = useState<number | null>(null);
  const [openTerms, setOpenTerms] = useState<string | null>(null);
  const { release } = config;
  const token = session?.access_token ?? null;

  // The session: an email confirmation link first (it signs the person in), then whatever is stored.
  useEffect(() => {
    const link = emailLinkParams();
    const start = async () => {
      if (link) {
        window.history.replaceState(null, '', window.location.pathname + window.location.hash);
        const { error: failure } = await supabase.auth.verifyOtp({ token_hash: link.tokenHash, type: link.type as EmailOtpType });
        if (failure) setError('That link has expired or was already used. Sign in, or ask for a new one.');
        else setNotice('Email confirmed.');
      }
      const { data } = await supabase.auth.getSession();
      setSession(data.session);
    };
    void start();
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, [supabase]);

  const refresh = useCallback(async () => {
    if (!token) { setMe(null); return; }
    try { setMe(await api<Me>('/api/me', { token })); } catch (e) {
      if ((e as { status?: number }).status === 401) { await supabase.auth.signOut(); setMe(null); return; }
      setError(e instanceof Error ? e.message : String(e));
      setMe(null);
    }
  }, [supabase, token]);
  useEffect(() => { if (session !== undefined) void refresh(); }, [session, refresh]);

  const termsFor = useCallback((version: string) => {
    if (terms[version]) return;
    void api<Terms>(`/api/terms/${encodeURIComponent(version)}`).then((t) => setTerms((all) => ({ ...all, [t.version]: t }))).catch(() => undefined);
  }, [terms]);
  useEffect(() => { termsFor(config.termsVersion); }, [config.termsVersion, termsFor]);

  // The cloud services take a short-lived Story Atom token, exchanged for this session.
  const cloud = useCloudToken(token, Boolean(me?.accepted));
  const team = Boolean(me?.team);
  useEffect(() => {
    if (!team || !token) return;
    void api<{ users: number }>('/api/team/stats', { token }).then((s) => setUserCount(s.users)).catch(() => setUserCount(null));
  }, [team, token]);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await work(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };

  const address = email.trim().toLowerCase();
  const redirectTo = `${window.location.origin}/`;

  const checkEmail = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const { status } = await api<{ status: AccountStatus }>('/api/auth/check', { body: { email: address } });
      setPassword('');
      setNotice(null);
      setStep(status === 'none' ? 'signup' : 'signin');
    });
  };

  const usePassword = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      if (step === 'signup') {
        const { data, error: failure } = await supabase.auth.signUp({ email: address, password, options: { emailRedirectTo: redirectTo } });
        if (failure) throw failure;
        setPassword('');
        if (!data.session) setStep('sent');
        return;
      }
      const { error: failure } = await supabase.auth.signInWithPassword({ email: address, password });
      if (failure) {
        if (/confirm/i.test(failure.message)) { setPassword(''); setStep('sent'); return; }
        throw new Error(/invalid/i.test(failure.message) ? 'That email and password do not match.' : failure.message);
      }
      setPassword('');
    });
  };

  // Forgot password: an emailed 8-digit code (10 minutes), then a new password; then signed in.
  const sendCode = () => void run(async () => {
    await api('/api/auth/recover', { body: { email: address } });
    setCode(''); setPassword(''); setNotice(null);
    setStep('recover-code');
  });

  const useCode = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStep('recover-password');
  };

  const changePassword = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      try {
        await api('/api/auth/recover/verify', { body: { email: address, code, password } });
      } catch (failure) {
        if ((failure as { field?: string }).field === 'code') { setCode(''); setPassword(''); setStep('recover-code'); }
        throw failure;
      }
      const { error: signInFailure } = await supabase.auth.signInWithPassword({ email: address, password });
      setPassword(''); setCode('');
      if (signInFailure) { setStep('signin'); throw new Error('Password changed. Sign in with it.'); }
    });
  };

  const resend = () => void run(async () => {
    const { error: failure } = await supabase.auth.resend({ type: 'signup', email: address, options: { emailRedirectTo: redirectTo } });
    if (failure) throw failure;
    setNotice('Sent again.');
  });

  const current = terms[config.termsVersion] ?? null;

  const accept = () => void run(async () => {
    await api('/api/terms/accept', { body: { version: config.termsVersion }, token });
    await refresh();
  });

  const download = () => void run(async () => {
    const body = await api<{ url: string }>('/api/download', { body: {}, token });
    setStarted(true);
    window.location.assign(body.url);
    window.setTimeout(() => void refresh(), 1500);
  });

  const signOut = () => void run(async () => {
    await supabase.auth.signOut();
    setMe(null); setStep('email'); setPassword(''); setAgreed(false); setStarted(false); setUserCount(null); setNotice(null);
    go('');
  });

  const cloudWait = <p role={cloud.error ? 'alert' : 'status'} className={cloud.error ? 'splash-error' : 'splash-hint'}>
    {cloud.error || (me?.accepted ? 'Connecting to Morpheus Wire…' : 'Accept the beta terms to continue.')}</p>;
  const problem = error ? <p className="splash-error" role="alert">{error}</p> : null;
  // The account menu: floating text right of the card on wide screens, a top-bar dropdown on phones.
  // Team accounts also see the people count.
  const page = route.split('?')[0];
  const services: Services | null = config.cloud ? { mcp: config.cloud, sdk: config.sdk ?? null, storyAtom: config.storyAtom ?? null } : null;
  // Studio, Connectors, Download, Brand files, Settings, then Sign out (SiteMenu adds it last), for every account.
  const items: MenuItem[] = [
    { key: 'studio', label: 'Studio', testId: 'nav-studio' },
    ...(services ? [{ key: 'connectors', label: 'Connectors', testId: 'nav-cloud-connectors' }] : []),
    { key: '', label: 'Download', testId: 'nav-download' },
    { key: 'branding', label: 'Brand files', testId: 'nav-branding' },
    { key: 'settings', label: 'Settings', testId: 'nav-settings' },
  ];
  const aside = <SiteMenu items={items} page={page} onGo={go} onSignOut={signOut} stat={team ? userCount : undefined} />;

  // Local dev only (temporary, EJ 2026-10-25): the Studio opens with no sign-in; studio/server.mjs takes it only with
  // STUDIO_DEV_NO_AUTH=1 / cold loopback mode and a local Story Atom. Every other page stays behind the sign-in.
  const coldNoAuth =
    (DEV_NO_AUTH || Boolean(config.devNoAuth)) &&
    ['localhost', '127.0.0.1'].includes(window.location.hostname);
  if (coldNoAuth && (page === 'studio' || page.startsWith('studio/') || page === '')) {
    const resolvedDev = resolveProjectLocation('#' + route);
    return <StudioPage token={DEV_NO_AUTH_TOKEN} project={resolvedDev.ok && resolvedDev.kind === 'project' ? resolvedDev.location.projectId : null} onGo={go} />;
  }

  if (session === undefined || (session && me === undefined)) return <Splash stage="loading" version={release.version} />;

  // Signed out: the splash, one line, and the email field; then the password, to sign in or to make the
  // account; a new account confirms its email from a link, then signs in.
  if (!me) {
    if (step === 'sent') {
      return (
        <Splash stage="sent" line="Check your inbox." version={release.version}>
          <p className="splash-hint">We sent a link to <b>{address}</b>. Open it to confirm your email, then sign in here.</p>
          <div className="splash-actions">
            <button type="button" className="splash-link" onClick={() => { setStep('signin'); setNotice(null); setError(null); }} data-testid="sent-signin">Sign in</button>
            <button type="button" className="splash-link" onClick={resend} disabled={busy} data-testid="sent-resend">Send it again</button>
          </div>
          {notice ? <p className="splash-hint is-quiet">{notice}</p> : null}
          {problem}
        </Splash>
      );
    }
    if (step === 'recover-code') {
      return (
        <Splash stage="recover-code" line="Check your inbox." version={release.version}>
          <p className="splash-hint">Enter the {CODE_DIGITS}-digit code we sent to <b>{address}</b>. It works for 10 minutes.</p>
          <form className="splash-field" onSubmit={useCode}>
            <input className="is-code" inputMode="numeric" autoComplete="one-time-code" placeholder={'0'.repeat(CODE_DIGITS)} maxLength={CODE_DIGITS} autoFocus
              value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, CODE_DIGITS))} aria-label="Code from the email" data-testid="recover-code" />
            <button aria-label="Continue" disabled={busy || code.length !== CODE_DIGITS} data-testid="recover-code-next"><Arrow /></button>
          </form>
          <div className="splash-actions">
            <button type="button" className="splash-link" onClick={() => { setStep('signin'); setError(null); }}>Sign in</button>
            <button type="button" className="splash-link" onClick={sendCode} disabled={busy} data-testid="recover-resend">Send a new code</button>
          </div>
          {problem}
        </Splash>
      );
    }
    if (step === 'recover-password') {
      return (
        <Splash stage="recover-password" line="Choose a new password." version={release.version}>
          <p className="splash-hint">For <b>{address}</b>. At least 10 characters.</p>
          <form className="splash-field" onSubmit={changePassword}>
            <input type="email" autoComplete="username" value={address} readOnly hidden />
            <input type="password" required autoFocus minLength={10} maxLength={256} autoComplete="new-password"
              placeholder="New password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="New password" data-testid="recover-password" />
            <button aria-label="Change password" disabled={busy || password.length < 10} data-testid="recover-password-submit"><Arrow /></button>
          </form>
          <button type="button" className="splash-link" onClick={() => { setStep('recover-code'); setError(null); }}>Back to the code</button>
          {problem}
        </Splash>
      );
    }
    if (step !== 'email') {
      const creating = step === 'signup';
      return (
        <Splash stage={step} line={creating ? 'Make your account.' : 'Welcome back.'} version={release.version}>
          <p className="splash-hint">{creating ? <>Choose a password for <b>{address}</b>. At least 10 characters.</> : <>Enter the password for <b>{address}</b>.</>}</p>
          <form className="splash-field" onSubmit={usePassword}>
            <input type="email" autoComplete="username" value={address} readOnly hidden />
            <input type="password" required autoFocus minLength={creating ? 10 : 1} maxLength={256} autoComplete={creating ? 'new-password' : 'current-password'}
              placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Password" data-testid="password" />
            <button aria-label={creating ? 'Make account' : 'Sign in'} disabled={busy || password.length < (creating ? 10 : 1)} data-testid="password-submit"><Arrow /></button>
          </form>
          {creating ? null : (
            <p className="splash-suggest">
              Sign in, or forgot it? <button type="button" onClick={sendCode} disabled={busy} data-testid="forgot-password">Change your password</button>
            </p>
          )}
          <button type="button" className="splash-link" onClick={() => { setStep('email'); setPassword(''); setError(null); }}>Use a different email</button>
          {problem}
        </Splash>
      );
    }
    return (
      <Splash stage="signin" line={notice === 'Email confirmed.' ? 'Email confirmed. Sign in.' : 'Enter your story.'} version={release.version}>
        <form className="splash-field" onSubmit={checkEmail}>
          <input type="email" required autoComplete="email" placeholder="Email" autoFocus maxLength={254}
            value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email" data-testid="signin-email" />
          <button aria-label="Continue" disabled={busy || !email.includes('@')} data-testid="signin-send"><Arrow /></button>
        </form>
        {problem}
      </Splash>
    );
  }

  // Agents send people here to sign in (?request=…&service=…); the older #/chatgpt route lands here too.
  const query = new URLSearchParams(route.split('?')[1] || '');
  if ((page === 'connectors' || page === 'chatgpt') && services && token && (me.accepted || !query.has('review_terms'))) {
    const request = query.get('request');
    if (request) {
      return <Splash stage="consent" compact line="Connect your agent" version={release.version} aside={aside}>
        <Consent services={services} token={token} request={request} service={query.get('service')} canGrant={me.accepted} />
      </Splash>;
    }
    return <Splash stage="connectors" compact xwide version={release.version} aside={aside}>
      {cloud.error ? cloudWait : null}
      {cloud.token || cloud.error ? <CloudConnectors services={services} token={cloud.token ?? ''} initialTab={query.get('tab')}
        notice={{ provider: query.get('provider'), status: query.get('status'), reason: query.get('reason') }} /> : cloudWait}
    </Splash>;
  }

  // An agent sends people here to approve a generation wave's itemized estimate (?wave=…&service=…).
  if (page === 'approve' && services && token) {
    return <Splash stage="approve" compact xwide line="Approve the estimate" version={release.version} aside={aside}>
      {cloud.token ? <WaveApproval services={services} token={cloud.token} wave={query.get('wave')} service={query.get('service')} canGrant={me.accepted} /> : cloudWait}
    </Splash>;
  }

  if (page === 'workspace' && services && token) {
    return <Splash stage="workspace" compact xwide line="Your project" version={release.version} aside={aside}>
      {cloud.token ? <Workspace services={services} token={cloud.token} project={query.get('project')} service={query.get('service')} /> : cloudWait}
    </Splash>;
  }

  // Signed in, current terms not yet accepted: read them, as stored, and accept.
  if (!me.accepted) {
    return (
      <Splash stage="terms" compact line={current?.title ?? 'Beta terms'} version={release.version}>
        {current ? <ul className="splash-terms" data-testid="terms-text">{current.lines.map((t) => <li key={t}>{t}</li>)}</ul>
          : <p className="splash-hint">Loading the terms…</p>}
        <label className="splash-agree">
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} data-testid="terms-agree" />
          <span>{config.termsAgreement}</span>
        </label>
        <div className="splash-actions">
          <button type="button" className="splash-link" onClick={signOut}>Sign out</button>
          <button type="button" className="splash-button" disabled={!agreed || busy || !current} onClick={accept} data-testid="terms-accept">
            {busy ? 'Saving…' : 'Accept'} <Arrow />
          </button>
        </div>
        {problem}
      </Splash>
    );
  }

  // The Studio: the shelf (#/studio) or a deterministically deep-linked project room (#/studio/<project id>/<dest>), full window.
  if (page === 'studio' || page.startsWith('studio/')) {
    const resolvedStudio = resolveProjectLocation('#' + route);
    if (!resolvedStudio.ok) {
      return (
        <Splash stage="studio-error" compact line="Project unavailable" version={release.version} aside={aside}>
          <p className="splash-error" role="alert" data-testid="studio-location-error">{resolvedStudio.message}</p>
          <div className="splash-actions">
            <button type="button" className="splash-button" onClick={() => go('studio')}>Back to projects</button>
          </div>
        </Splash>
      );
    }
    return <StudioPage token={token!} project={resolvedStudio.kind === 'project' ? resolvedStudio.location.projectId : null} onGo={go} onSignOut={signOut} />;
  }

  // Settings: the account, Connections & Keys BYO vault, the terms accepted (as written), the downloads.
  if (route === 'settings') {
    return (
      <Splash stage="settings" compact wide line="Settings" version={release.version} aside={aside}>
        <dl className="splash-account" data-testid="account">
          <div><dt>Account</dt><dd>{me.email}</dd></div>
          <div><dt>Member since</dt><dd>{formatDate(me.createdAt)}</dd></div>
          <div><dt>Last sign-in</dt><dd>{formatDate(me.lastSignInAt)}</dd></div>
          <div><dt>Downloads</dt><dd>{me.downloads.length || 'None yet'}</dd></div>
        </dl>
        {token ? <ConnectionsVaultPanel token={token} /> : null}
        <section className="splash-panel" aria-label="Terms you accepted" data-testid="settings-terms">
          <h2>Terms you accepted</h2>
          {me.acceptances.map((a) => {
            const text = terms[a.version];
            const key = `${a.version}-${a.acceptedAt}`;
            return (
              <div key={key} className="splash-record">
                <button type="button" className="splash-record-head" onClick={() => { termsFor(a.version); setOpenTerms(openTerms === key ? null : key); }} aria-expanded={openTerms === key}>
                  <span>{text?.title ?? 'Beta terms'} · version {a.version}</span>
                  <span>{formatDate(a.acceptedAt)}</span>
                </button>
                {openTerms === key && text ? (
                  <div className="splash-record-body">
                    <ul>{text.lines.map((t) => <li key={t}>{t}</li>)}</ul>
                    <p>Accepted {formatDate(a.acceptedAt)}{a.ip ? ` from ${a.ip}` : ''}</p>
                  </div>
                ) : null}
              </div>
            );
          })}
        </section>
        {me.downloads.length ? (
          <section className="splash-panel" aria-label="Your downloads">
            <h2>Your downloads</h2>
            {me.downloads.map((d) => <p key={d.downloadedAt} className="splash-row"><span>Morpheus Wire {d.version}</span><span>{formatDate(d.downloadedAt)}</span></p>)}
          </section>
        ) : null}
        {problem}
      </Splash>
    );
  }

  // The brand files.
  if (route === 'branding') {
    return (
      <Splash stage="branding" compact wide line="Brand" version={release.version} aside={aside}>
        <Branding />
      </Splash>
    );
  }

  // Ready: the download.
  return (
    <Splash stage="download" compact line={`Morpheus Wire ${release.version} for Windows`} version={release.version} aside={aside}>
      <button type="button" className="splash-button is-wide" onClick={download} disabled={busy || !release.available} data-testid="download">
        {busy ? 'Preparing…' : release.available ? 'Download' : 'Coming soon'}
        {release.available && formatBytes(release.sizeBytes) ? <small>{formatBytes(release.sizeBytes)}</small> : null}
      </button>
      {started ? <p className="splash-hint">If Windows warns you, choose More info, then Run anyway.</p> : null}
      {problem}
      <p className="splash-hint is-quiet">Signed in as {me.email}</p>
    </Splash>
  );
}

export function App() {
  const [config, setConfig] = useState<SiteConfig | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => { loadConfig().then(setConfig).catch((e) => setFailed(e instanceof Error ? e.message : String(e))); }, []);
  const supabase = useMemo(() => (config ? supabaseFor(config) : null), [config]);

  if (failed) return <Splash stage="error"><p className="splash-error" role="alert">{failed}</p></Splash>;
  if (!config || !supabase) return <Splash stage="loading" />;
  return <Studio config={config} supabase={supabase} />;
}
