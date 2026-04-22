import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { getPasswordPolicyState } from '../lib/authSecurity';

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
  // When set, forces the credentials tab to a specific value on mount /
  // email change. Used by App.tsx to hint "this whitelisted email has no
  // account yet — land them on sign-up" instead of the default sign-in.
  recommendedCredentialTab?: CredentialTab;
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
  recommendedCredentialTab,
  onEmailChange,
  onLookupSubmit,
  onCredentialModeChange,
  onReset,
  onSignIn,
  onSignUp,
  onForgotPassword,
  onResetPassword,
}: AccessPortalProps) {
  const landingContactEmail = 'info@houseepoch.com';
  const [credentialTab, setCredentialTab] = useState<CredentialTab>(
    recommendedCredentialTab ?? 'sign_in',
  );
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  useEffect(() => {
    // Sync the recommended tab whenever the parent signals a new hint
    // (e.g. the whitelist lookup just resolved for a new email) AND
    // whenever the outer mode changes back to credentials from
    // forgot_password / reset_password. Without the mode dep, a user
    // who routed credentials → forgot_password → credentials (via the
    // "No account exists for this email yet" redirect in
    // handleForgotPassword) kept whatever tab they'd last toggled
    // manually — so they landed on Sign in when the banner was telling
    // them to Create account below. Re-firing on mode change forces the
    // tab back to the recommendation whenever the auth surface itself
    // transitions, while in-surface manual tab toggles still stick
    // because mode doesn't change during them.
    if (recommendedCredentialTab) {
      setCredentialTab(recommendedCredentialTab);
    }
  }, [recommendedCredentialTab, email, mode]);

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
    return 'Enter Email to login in or register.';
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
          <p className="access-eyebrow">Invite Only:</p>
          <h1 className="access-title">Natural Language Production Suite.</h1>
          <p className="access-body">
            Longform Video Generation with natural language.
          </p>
          <p className="access-body">
            To stay up to date with roadmap and developer note releases subscribe to our newsletter and be
            the first to know.
          </p>
          <p className="access-body access-body-strong">Apply to be a Beta Tester.</p>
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
              {password.length > 0 ? (
                <ul className="access-password-rules" aria-label="Password requirements">
                  {getPasswordPolicyState(password, email).map((rule) => (
                    <li
                      key={rule.label}
                      data-satisfied={rule.satisfied}
                      className={rule.satisfied ? 'is-met' : 'is-unmet'}
                    >
                      <span aria-hidden="true">{rule.satisfied ? '✓' : '•'}</span>
                      {rule.label}
                    </li>
                  ))}
                </ul>
              ) : null}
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
              {confirmPassword.length > 0 && confirmPassword !== password ? (
                <p className="access-password-mismatch">Passwords do not match yet.</p>
              ) : null}
              <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                {busy ? 'Updating password...' : 'Update password'}
              </button>
            </form>
          ) : null}

          <div className="access-security-note">
            <strong>Want to learn more? Contact us.</strong>
            <span>
              <a href={`mailto:${landingContactEmail}`}>{landingContactEmail}</a>
            </span>
          </div>

          <p className="access-meta">
            Approved members continue into sign in or account creation after the whitelist check clears.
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
