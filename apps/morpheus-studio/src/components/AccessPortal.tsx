import { useEffect, useMemo, useState, type FormEvent } from 'react';

type AccessPortalMode = 'lookup' | 'credentials' | 'forgot_password' | 'reset_password';
type CredentialTab = 'sign_in' | 'sign_up';

interface AccessPortalProps {
  mode: AccessPortalMode;
  email: string;
  busy: boolean;
  authEnabled: boolean;
  supportEmail: string;
  statusMessage: string | null;
  protectionMessage: string | null;
  onEmailChange(value: string): void;
  onLookupSubmit(event: FormEvent<HTMLFormElement>): void;
  onCredentialModeChange(mode: Exclude<AccessPortalMode, 'lookup'>): void;
  onReset(): void;
  onSignIn(password: string): void;
  onSignUp(password: string, confirmPassword: string): void;
  onForgotPassword(): void;
  onResetPassword(password: string, confirmPassword: string): void;
}

export function AccessPortal({
  mode,
  email,
  busy,
  authEnabled,
  supportEmail,
  statusMessage,
  protectionMessage,
  onEmailChange,
  onLookupSubmit,
  onCredentialModeChange,
  onReset,
  onSignIn,
  onSignUp,
  onForgotPassword,
  onResetPassword,
}: AccessPortalProps) {
  const [credentialTab, setCredentialTab] = useState<CredentialTab>('sign_in');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  useEffect(() => {
    setPassword('');
    setConfirmPassword('');
  }, [mode, credentialTab, email]);

  const title = useMemo(() => {
    if (mode === 'reset_password') {
      return 'Reset your password';
    }
    if (mode === 'forgot_password') {
      return 'Password recovery';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up' ? 'Create approved account' : 'Sign in';
    }
    return 'Enter your work email';
  }, [credentialTab, mode]);

  const copy = useMemo(() => {
    if (mode === 'reset_password') {
      return 'Set a new password for this session and return to the studio once the reset is complete.';
    }
    if (mode === 'forgot_password') {
      return 'Send password reset instructions to the approved email already cleared by the whitelist lookup.';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up'
        ? 'Approved emails can create a credentialed account directly in the browser. The whitelist stays in front of the app.'
        : 'Approved members sign in with email and password. Forgot password stays available without dropping back to magic links.';
    }
    return 'We verify the whitelist registry before exposing credential entry or the studio workspace.';
  }, [credentialTab, mode]);

  return (
    <section className="access-shell">
      <div className="access-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Morpheus Wire access background" />
      </div>
      <div className="access-grid">
        <div className="access-copy">
          <p className="access-eyebrow">Whitelist access</p>
          <h1 className="access-title">Morpheus Wire now uses controlled email authentication.</h1>
          <p className="access-body">
            Approved operators move through a normal email and password flow. Unregistered visitors still
            route into the invite-only walkthrough, and protected console tools stay permission-gated.
          </p>
          <div className="access-bullets">
            <div className="access-bullet">Whitelist check before account entry</div>
            <div className="access-bullet">Email + password sign-in with forgot password</div>
            <div className="access-bullet">Account protection guardrails and invite-only fallback</div>
          </div>
        </div>

        <div className="access-card glass-panel">
          <div className="access-card-header">
            <p className="access-eyebrow">Access control</p>
            <h2>{title}</h2>
            <p className="access-card-copy">{copy}</p>
          </div>

          {!authEnabled ? (
            <div className="access-inline-alert">
              Authentication is not configured on this environment yet. Contact {supportEmail}.
            </div>
          ) : null}

          {mode === 'lookup' ? (
            <form className="access-form" onSubmit={onLookupSubmit}>
              <label className="access-field">
                <span>Email address</span>
                <input
                  className="input-field"
                  type="email"
                  autoComplete="email"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(event) => onEmailChange(event.target.value)}
                />
              </label>
              <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                {busy ? 'Checking whitelist...' : 'Continue'}
              </button>
            </form>
          ) : null}

          {mode === 'credentials' ? (
            <div className="access-credential-shell">
              <div className="access-tab-row">
                <button
                  className={`access-tab ${credentialTab === 'sign_in' ? 'is-active' : ''}`.trim()}
                  type="button"
                  onClick={() => setCredentialTab('sign_in')}
                >
                  Sign in
                </button>
                <button
                  className={`access-tab ${credentialTab === 'sign_up' ? 'is-active' : ''}`.trim()}
                  type="button"
                  onClick={() => setCredentialTab('sign_up')}
                >
                  Create account
                </button>
              </div>

              <form
                className="access-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (credentialTab === 'sign_up') {
                    onSignUp(password, confirmPassword);
                    return;
                  }
                  onSignIn(password);
                }}
              >
                <label className="access-field">
                  <span>Approved email</span>
                  <input className="input-field" type="email" value={email} disabled readOnly />
                </label>
                <label className="access-field">
                  <span>Password</span>
                  <input
                    className="input-field"
                    type="password"
                    autoComplete={credentialTab === 'sign_up' ? 'new-password' : 'current-password'}
                    placeholder={credentialTab === 'sign_up' ? 'Create a strong password' : 'Enter your password'}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                  />
                </label>
                {credentialTab === 'sign_up' ? (
                  <label className="access-field">
                    <span>Confirm password</span>
                    <input
                      className="input-field"
                      type="password"
                      autoComplete="new-password"
                      placeholder="Repeat the password"
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                    />
                  </label>
                ) : null}
                <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                  {busy
                    ? credentialTab === 'sign_up'
                      ? 'Creating account...'
                      : 'Signing in...'
                    : credentialTab === 'sign_up'
                    ? 'Create account'
                    : 'Sign in'}
                </button>
              </form>

              <div className="access-credential-actions">
                <button
                  className="btn-secondary access-reset"
                  type="button"
                  onClick={() => onCredentialModeChange('forgot_password')}
                >
                  Forgot password
                </button>
                <button className="btn-secondary access-reset" type="button" onClick={onReset}>
                  Use a different email
                </button>
              </div>
            </div>
          ) : null}

          {mode === 'forgot_password' ? (
            <form
              className="access-form"
              onSubmit={(event) => {
                event.preventDefault();
                onForgotPassword();
              }}
            >
              <label className="access-field">
                <span>Approved email</span>
                <input className="input-field" type="email" value={email} disabled readOnly />
              </label>
              <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                {busy ? 'Sending reset...' : 'Send reset email'}
              </button>
              <button
                className="btn-secondary access-reset"
                type="button"
                onClick={() => onCredentialModeChange('credentials')}
              >
                Back to sign in
              </button>
            </form>
          ) : null}

          {mode === 'reset_password' ? (
            <form
              className="access-form"
              onSubmit={(event) => {
                event.preventDefault();
                onResetPassword(password, confirmPassword);
              }}
            >
              <label className="access-field">
                <span>New password</span>
                <input
                  className="input-field"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Set a strong replacement password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </label>
              <label className="access-field">
                <span>Confirm new password</span>
                <input
                  className="input-field"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Repeat the new password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                />
              </label>
              <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                {busy ? 'Updating password...' : 'Update password'}
              </button>
            </form>
          ) : null}

          <div className="access-security-note">
            <strong>Security posture</strong>
            <span>
              Passwords must be stronger, failed sign-in attempts temporarily lock the form, and support routes
              through {supportEmail}.
            </span>
          </div>

          <p className="access-meta">
            Invite requests and support are routed through {supportEmail}.
          </p>
          {protectionMessage && protectionMessage !== statusMessage ? (
            <p className="access-status-message">{protectionMessage}</p>
          ) : null}
          {statusMessage ? <p className="access-status-message">{statusMessage}</p> : null}
        </div>
      </div>
    </section>
  );
}
