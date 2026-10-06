import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { getPasswordPolicyState } from '../lib/authSecurity';
import { Wordmark } from './MorpheusLogo';
import { MorpheusRibbonAnimation } from './MorpheusRibbonAnimation';
import { FeaturedDemoPreview } from './FeaturedDemoPreview';

type LandingPageMode = 'lookup' | 'credentials' | 'forgot_password' | 'reset_password';
type CredentialTab = 'sign_in' | 'sign_up';

interface LandingPageProps {
  mode: LandingPageMode;
  email: string;
  busy: boolean;
  authEnabled: boolean;
  supportEmail: string;
  statusMessage: string | null;
  protectionMessage: string | null;
  // When set, forces the credentials tab to a specific value on mount /
  // email change. Used by App.tsx to hint "this approved email has no
  // account yet, land them on sign-up" instead of the default sign-in.
  recommendedCredentialTab?: CredentialTab;
  onEmailChange(value: string): void;
  onLookupSubmit(event: FormEvent<HTMLFormElement>): void;
  onCredentialModeChange(mode: Exclude<LandingPageMode, 'lookup'>): void;
  onReset(): void;
  onSignIn(password: string): void;
  onSignUp(password: string, confirmPassword: string): void;
  onForgotPassword(): void;
  onResetPassword(password: string, confirmPassword: string): void;
  authenticatedEmail?: string | null;
  onEnterStudio?(): void;
}

export function LandingPage({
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
  authenticatedEmail,
  onEnterStudio,
}: LandingPageProps) {
  const landingContactEmail = supportEmail || 'info@houseepoch.com';
  const isAuthenticatedLanding = Boolean(onEnterStudio);
  const [credentialTab, setCredentialTab] = useState<CredentialTab>(
    recommendedCredentialTab ?? 'sign_in',
  );
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  // Render-time state adjustment (replaces useEffect setState).
  // React supports calling setState during render to derive state from
  // props — see https://react.dev/reference/react/useState#storing-information-from-previous-renders
  const [prevTabHint, setPrevTabHint] = useState({ tab: recommendedCredentialTab, email, mode });
  if (
    recommendedCredentialTab &&
    (prevTabHint.tab !== recommendedCredentialTab ||
      prevTabHint.email !== email ||
      prevTabHint.mode !== mode)
  ) {
    setPrevTabHint({ tab: recommendedCredentialTab, email, mode });
    setCredentialTab(recommendedCredentialTab);
  }

  const [prevResetKey, setPrevResetKey] = useState(`${mode}|${credentialTab}|${email}`);
  const resetKey = `${mode}|${credentialTab}|${email}`;
  if (prevResetKey !== resetKey) {
    setPrevResetKey(resetKey);
    setPassword('');
    setConfirmPassword('');
  }

  useEffect(() => {
    if (typeof window === 'undefined') {
      return undefined;
    }

    let frame = 0;
    const scrollToHashTarget = () => {
      const rawHash = window.location.hash.slice(1);
      if (!rawHash) {
        return;
      }
      let targetId = rawHash;
      try {
        targetId = decodeURIComponent(rawHash);
      } catch {
        targetId = rawHash;
      }
      document.getElementById(targetId)?.scrollIntoView({ block: 'start' });
    };
    const scheduleHashScroll = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(scrollToHashTarget);
    };

    scheduleHashScroll();
    window.addEventListener('hashchange', scheduleHashScroll);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener('hashchange', scheduleHashScroll);
    };
  }, []);

  const title = useMemo(() => {
    if (isAuthenticatedLanding) {
      return "You're signed in";
    }
    if (mode === 'reset_password') {
      return 'Set a new password';
    }
    if (mode === 'forgot_password') {
      return 'Forgot your password?';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up' ? 'Create your account' : 'Sign in to Morpheus';
    }
    return 'Sign in';
  }, [credentialTab, isAuthenticatedLanding, mode]);

  const copy = useMemo(() => {
    if (isAuthenticatedLanding) {
      return 'Pick up where you left off.';
    }
    if (mode === 'reset_password') {
      return 'Choose a new password and we will sign you straight in.';
    }
    if (mode === 'forgot_password') {
      return 'We will email you a link to set a new one.';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up'
        ? 'Pick a password and your studio is ready.'
        : 'Sign in with your email and password to open your studio.';
    }
    return 'Enter your email to sign in, or to start a new account.';
  }, [credentialTab, isAuthenticatedLanding, mode]);

  return (
    <section className="access-shell">
      <div className="access-bg-vignette" aria-hidden="true" />
      <div className="access-bg-grid" aria-hidden="true" />
      <div className="access-bg-noise" aria-hidden="true" />

      <nav className="access-top-nav" aria-label="Morpheus Wire landing navigation">
        {/* Use the same Wordmark as the studio nav (Navigation.tsx) so the
            landing surface and the rest of the app share one logo+text
            mark. The previous hand-rolled three-squiggle SVG + inline
            "Morpheus Wire" text drifted from the canonical toroidal
            ribbon + "MorpheusWire.io" word mark used everywhere else. */}
        <a className="access-mark" href="#top" aria-label="Morpheus Wire home">
          <Wordmark size={36} />
        </a>
        {isAuthenticatedLanding ? (
          <button className="access-nav-cta" type="button" onClick={onEnterStudio}>
            Open studio
          </button>
        ) : (
          <a className="access-nav-cta" href="#access-form">
            Sign in
          </a>
        )}
      </nav>

      <main className="access-page" id="top">
        <section className="access-hero">
          <div className="access-hero-inner">
            <div className="access-hero-copy">
              <p className="access-hero-kicker">
                <span aria-hidden="true" />
                Open beta
              </p>
              <h1 className="access-hero-title">
                Direct films the way you <em>dream</em> them.
              </h1>
              <div className="access-hero-ctas">
                {isAuthenticatedLanding ? (
                  <button
                    className="access-landing-btn access-landing-btn-primary"
                    type="button"
                    onClick={onEnterStudio}
                  >
                    Open studio <span aria-hidden="true">→</span>
                  </button>
                ) : (
                  <a className="access-landing-btn access-landing-btn-primary" href="#access-form">
                    Start creating <span aria-hidden="true">→</span>
                  </a>
                )}
                <a className="access-landing-btn access-landing-btn-ghost" href="#onboarding-walkthrough">
                  See the journey
                </a>
              </div>
              <div className="access-hero-meta" aria-label="Morpheus Wire capabilities">
                <span>Natural Language Directing</span>
                <span>Video Generation</span>
                <span>Asset Management</span>
              </div>
            </div>

            <div className="access-ribbon-visual" aria-hidden="true">
              <MorpheusRibbonAnimation className="access-ribbon-anim" auraClassName="access-ribbon-aura" />
            </div>
          </div>
        </section>

        <section className="access-block" id="pipeline">
          <div className="access-container">
            <FeaturedDemoPreview mode="cover" />
          </div>
        </section>

        <section className="access-block" id="studio">
          <div className="access-container">
            <div id="onboarding-walkthrough">
              <p className="access-section-eyebrow">Project timeline</p>
              <h2 className="access-section-title">
                Bring a <em>dream</em>.
              </h2>
              <p className="access-section-lede">
                <strong>Morpheus Wire</strong> gives directors a language-native way to make images,
                scenes and timelines move together. <em>Dream, prompt, see.</em>
              </p>

              <FeaturedDemoPreview mode="timeline" />
              <FeaturedDemoPreview mode="tour" />
            </div>
          </div>
        </section>

        <section className="access-waitlist" id="access-form">
          <div className="access-card glass-panel">
            <div className="access-card-header">
              <p className="access-eyebrow">Access</p>
              <h2>{title}</h2>
              <p className="access-card-copy">{copy}</p>
            </div>

            {!authEnabled ? (
              <div className="access-inline-alert">
                Sign-in is temporarily unavailable. Email {supportEmail} and we will help.
              </div>
            ) : null}

            {isAuthenticatedLanding ? (
              <div className="access-authenticated-panel">
                {authenticatedEmail ? (
                  <p className="access-authenticated-session">Signed in as {authenticatedEmail}</p>
                ) : null}
                <button className="btn-accent access-submit" type="button" onClick={onEnterStudio}>
                  Open studio
                </button>
              </div>
            ) : null}

            {!isAuthenticatedLanding && mode === 'lookup' ? (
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
                  {busy ? 'One moment…' : 'Continue'}
                </button>
              </form>
            ) : null}

            {!isAuthenticatedLanding && mode === 'credentials' ? (
              <div className="access-credential-shell">
                <div className="access-tab-row">
                  <button
                    className={`access-tab ${credentialTab === 'sign_in' ? 'is-active' : ''}`.trim()}
                    type="button"
                    onClick={() => setCredentialTab('sign_in')}
                    disabled={busy}
                  >
                    Sign in
                  </button>
                  <button
                    className={`access-tab ${credentialTab === 'sign_up' ? 'is-active' : ''}`.trim()}
                    type="button"
                    onClick={() => setCredentialTab('sign_up')}
                    disabled={busy}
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
                    <span>Email address</span>
                    <input
                      className="input-field"
                      type="email"
                      autoComplete="email"
                      placeholder="you@company.com"
                      value={email}
                      onChange={(event) => onEmailChange(event.target.value)}
                      disabled={busy}
                    />
                  </label>
                  <label className="access-field">
                    <span>Password</span>
                    <input
                      className="input-field"
                      type="password"
                      autoComplete={credentialTab === 'sign_up' ? 'new-password' : 'current-password'}
                      placeholder={credentialTab === 'sign_up' ? 'Choose a password' : 'Your password'}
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
                        placeholder="Type it again"
                        value={confirmPassword}
                        onChange={(event) => setConfirmPassword(event.target.value)}
                      />
                    </label>
                  ) : null}
                  <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                    {busy
                      ? credentialTab === 'sign_up'
                        ? 'Creating your account…'
                        : 'Signing you in…'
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
                    disabled={busy}
                  >
                    Forgot password
                  </button>
                  <button
                    className="btn-secondary access-reset"
                    type="button"
                    onClick={onReset}
                    disabled={busy}
                  >
                    Clear
                  </button>
                </div>
              </div>
            ) : null}

            {!isAuthenticatedLanding && mode === 'forgot_password' ? (
              <form
                className="access-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  onForgotPassword();
                }}
              >
                <label className="access-field">
                  <span>Email address</span>
                  <input
                    className="input-field"
                    type="email"
                    autoComplete="email"
                    placeholder="you@company.com"
                    value={email}
                    onChange={(event) => onEmailChange(event.target.value)}
                    disabled={busy}
                  />
                </label>
                <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                  {busy ? 'Sending…' : 'Email me a reset link'}
                </button>
                <button
                  className="btn-secondary access-reset"
                  type="button"
                  onClick={() => onCredentialModeChange('credentials')}
                  disabled={busy}
                >
                  Back to sign in
                </button>
              </form>
            ) : null}

            {!isAuthenticatedLanding && mode === 'reset_password' ? (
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
                    placeholder="Choose a new password"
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
                    placeholder="Type it again"
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                  />
                </label>
                {confirmPassword.length > 0 && confirmPassword !== password ? (
                  <p className="access-password-mismatch">These two do not match yet.</p>
                ) : null}
                <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                  {busy ? 'Saving…' : 'Save password'}
                </button>
              </form>
            ) : null}

            <div className="access-security-note">
              <strong>Free to join. You only pay for what you make.</strong>
              <span>
                Questions? Email <a href={`mailto:${landingContactEmail}`}>{landingContactEmail}</a>.
              </span>
            </div>

            {protectionMessage && protectionMessage !== statusMessage ? (
              <p className="access-status-message">{protectionMessage}</p>
            ) : null}
            {statusMessage ? <p className="access-status-message">{statusMessage}</p> : null}
          </div>
        </section>
      </main>
    </section>
  );
}
