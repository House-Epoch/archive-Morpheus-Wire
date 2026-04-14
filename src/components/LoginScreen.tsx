import type { AuthEmailLookup } from '../types';

interface LoginScreenProps {
  email: string;
  busy: boolean;
  message: string | null;
  lookup: AuthEmailLookup | null;
  mode: 'lookup' | 'sign_in' | 'sign_up';
  onEmailChange(value: string): void;
  onLookupSubmit(event: React.FormEvent<HTMLFormElement>): void;
  onContinue(event: React.FormEvent<HTMLFormElement>): void;
  onReset(): void;
}

export function LoginScreen({
  email,
  busy,
  message,
  lookup,
  mode,
  onEmailChange,
  onLookupSubmit,
  onContinue,
  onReset,
}: LoginScreenProps) {
  return (
    <section className="screen login-screen">
      <div className="screen-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Morpheuse Wire background" />
      </div>
      <div className="screen-shell">
        <div className="hero-copy">
          <p className="eyebrow">Invite-only creative operations</p>
          <h1>Morpheuse Wire keeps project access on a hard whitelist.</h1>
          <p className="body-copy">
            Sign in with your work email. Approved members enter the project directory immediately.
            Everyone else lands in a locked review state with a request channel for admin follow-up.
          </p>
        </div>
        <div className="glass-card auth-modal">
          <div className="auth-modal-header">
            <p className="eyebrow">Access check</p>
            <h2>Start with your email address.</h2>
            <p className="meta-copy">
              We check whether this email already has a Morpheuse Wire account before choosing sign-in
              or sign-up.
            </p>
          </div>

          {mode === 'lookup' ? (
            <form className="auth-card auth-card-inner" onSubmit={onLookupSubmit}>
              <label className="field">
                <span>Email address</span>
                <input
                  autoComplete="email"
                  placeholder="you@company.com"
                  type="email"
                  value={email}
                  onChange={(event) => onEmailChange(event.target.value)}
                />
              </label>
              <button className="primary-button" disabled={busy} type="submit">
                {busy ? 'Checking account status...' : 'Continue'}
              </button>
            </form>
          ) : null}

          {mode === 'sign_in' ? (
            <form className="auth-card auth-card-inner" onSubmit={onContinue}>
              <div className="auth-outcome">
                <span className="role-pill">Existing account</span>
                <h3>We found an account for {email}.</h3>
                <p className="meta-copy">
                  Send a secure magic link to sign in on this device. Your whitelist tier still controls
                  which pages appear after login.
                </p>
                {lookup?.hasGrant ? (
                  <p className="inline-message">This email already has a tracked access grant.</p>
                ) : null}
              </div>
              <div className="auth-actions">
                <button className="primary-button" disabled={busy} type="submit">
                  {busy ? 'Sending sign-in link...' : 'Send sign-in link'}
                </button>
                <button className="secondary-button" type="button" onClick={onReset}>
                  Use a different email
                </button>
              </div>
            </form>
          ) : null}

          {mode === 'sign_up' ? (
            <form className="auth-card auth-card-inner auth-signup-board" onSubmit={onContinue}>
              <div className="auth-outcome">
                <span className="role-pill muted">New account</span>
                <h3>No account exists yet for {email}.</h3>
                <p className="meta-copy">
                  We can create the account and send the first secure link now. After the first login,
                  whitelist rules still determine whether the directory opens immediately or locks to review.
                </p>
              </div>
              <div className="device-hints-grid">
                <article className="auth-hint-card">
                  <h4>Desktop</h4>
                  <p>Request the link in the same browser you want to finish in.</p>
                  <p>Open the email in your mail client, then return to this browser if your OS prompts you.</p>
                </article>
                <article className="auth-hint-card">
                  <h4>Mobile and tablet</h4>
                  <p>Use the same device for the request and the tap.</p>
                  <p>If a mail scanner previews the link first, request a fresh one and tap it manually.</p>
                </article>
                <article className="auth-hint-card">
                  <h4>Delivery triggers</h4>
                  <p>Check spam, focused inbox, and company link filters.</p>
                  <p>Use the exact email your admin whitelisted, not a forwarding alias.</p>
                </article>
              </div>
              <div className="auth-actions">
                <button className="primary-button" disabled={busy} type="submit">
                  {busy ? 'Creating account...' : 'Create account and send link'}
                </button>
                <button className="secondary-button" type="button" onClick={onReset}>
                  Use a different email
                </button>
              </div>
            </form>
          ) : null}

          <p className="meta-copy">
            Supabase Auth handles email delivery. For production, switch to custom SMTP instead of the
            default mailer.
          </p>
          {message ? <p className="inline-message">{message}</p> : null}
        </div>
      </div>
    </section>
  );
}
