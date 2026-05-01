import { useMemo, useState, type FormEvent } from 'react';
import { getPasswordPolicyState } from '../lib/authSecurity';
import { AnimatedLogo } from './MorpheusLogo';
import { useTime } from '../hooks/useTime';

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
  // email change. Used by App.tsx to hint "this approved email has no
  // account yet, land them on sign-up" instead of the default sign-in.
  recommendedCredentialTab?: CredentialTab;
  onEmailChange(value: string): void;
  onLookupSubmit(event: FormEvent<HTMLFormElement>): void;
  onCredentialModeChange(mode: Exclude<AccessPortalMode, 'lookup'>): void;
  onReset(): void;
  onSignIn(password: string): void;
  onSignUp(password: string, confirmPassword: string): void;
  onForgotPassword(): void;
  onResetPassword(password: string, confirmPassword: string): void;
  authenticatedEmail?: string | null;
  onEnterStudio?(): void;
}

const valueProps = [
  {
    number: '01',
    title: 'Dream in plain language.',
    body: 'Describe the film you want. Morpheus Wire turns intent, references and story material into a production-ready visual plan.',
  },
  {
    number: '02',
    title: 'Build with your references.',
    body: 'Upload character looks, locations and mood images so generated boards keep continuity with the world you are directing.',
  },
  {
    number: '03',
    title: 'See the cut form.',
    body: 'Move from script to storyboard to timeline in one web studio, with every approved frame connected to the project.',
  },
];

const pipelineSteps = [
  {
    label: 'Upload',
    body: 'Bring a script, treatment or outline. Morpheus ingests pages, dialogue and scene headings.',
  },
  {
    label: 'Extract',
    body: 'The agent produces a structured brief with cast, locations, scenes and beats ready to audit.',
  },
  {
    label: 'Reference',
    body: 'Characters and settings become reference packs you can approve, revise or regenerate.',
  },
  {
    label: 'Storyboard',
    body: 'Approved references become shot-by-shot boards with framing, action and mood.',
  },
  {
    label: 'Timeline',
    body: 'Panels land on a timeline with pacing and story beats preserved for review.',
  },
  {
    label: 'Export',
    body: 'Render video, prepare a lookbook or hand the project to production with context intact.',
  },
];

const scenes = ['Opening image', 'First encounter', 'Reveal', 'Final beat'];
const frameStates = ['gen', 'gen', 'working', 'gen', 'empty', 'gen', 'empty', 'gen'];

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
  authenticatedEmail,
  onEnterStudio,
}: AccessPortalProps) {
  const landingContactEmail = supportEmail || 'info@houseepoch.com';
  const isAuthenticatedLanding = Boolean(onEnterStudio);
  // rAF clock that drives the landing hero ribbon animation. Mirrors the
  // pattern Wordmark + LoadingScreen use so the brand motion stays in
  // sync wherever the AnimatedLogo is rendered.
  const animatedLogoTime = useTime(true);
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

  const title = useMemo(() => {
    if (isAuthenticatedLanding) {
      return 'Studio access active';
    }
    if (mode === 'reset_password') {
      return 'Reset your password';
    }
    if (mode === 'forgot_password') {
      return 'Recover access';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up' ? 'Create your studio login' : 'Welcome back';
    }
    return 'Request access';
  }, [credentialTab, isAuthenticatedLanding, mode]);

  const copy = useMemo(() => {
    if (isAuthenticatedLanding) {
      return 'You are signed in. Open the studio when you are ready to continue building.';
    }
    if (mode === 'reset_password') {
      return 'Set a new password, then return to the studio with the same approved email.';
    }
    if (mode === 'forgot_password') {
      return 'We will send reset instructions to the email already cleared for studio access.';
    }
    if (mode === 'credentials') {
      return credentialTab === 'sign_up'
        ? 'Your email is approved. Create a password to activate the studio account.'
        : 'Use the password connected to this approved email to enter the studio.';
    }
    return 'Enter your email first. If you already have access, Morpheus opens sign in or account creation automatically.';
  }, [credentialTab, isAuthenticatedLanding, mode]);

  return (
    <section className="access-shell">
      <div className="access-bg-vignette" aria-hidden="true" />
      <div className="access-bg-grid" aria-hidden="true" />
      <div className="access-bg-noise" aria-hidden="true" />

      <nav className="access-top-nav" aria-label="Morpheus Wire landing navigation">
        <a className="access-mark" href="#top" aria-label="Morpheus Wire home">
          <span className="access-mark-glyph" aria-hidden="true">
            <svg viewBox="0 0 64 64" role="img">
              <path d="M6 32c7-21 16-21 26 0s19 21 26 0" />
              <path d="M6 40c8-17 16-17 26 0s18 17 26 0" />
              <path d="M6 24c8-17 16-17 26 0s18 17 26 0" />
            </svg>
          </span>
          <span className="access-mark-word">
            <span>Morpheus</span> Wire
          </span>
        </a>
        <div className="access-nav-links" aria-label="Landing sections">
          <a href="#pipeline">Pipeline</a>
          <a href="#studio">Studio</a>
          <a href="#manifesto">Manifesto</a>
        </div>
        {isAuthenticatedLanding ? (
          <button className="access-nav-cta" type="button" onClick={onEnterStudio}>
            Open studio
          </button>
        ) : (
          <a className="access-nav-cta" href="#access-form">
            Request access
          </a>
        )}
      </nav>

      <main className="access-page" id="top">
        <section className="access-hero">
          <div className="access-hero-inner">
            <div className="access-hero-copy">
              <p className="access-hero-kicker">
                <span aria-hidden="true" />
                Private beta
              </p>
              <h1 className="access-hero-title">
                Direct films the way you <em>dream</em> them.
              </h1>
              <p className="access-hero-sub">
                MorpheusWire is a continuity-aware pipeline for AI filmmaking.
              </p>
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
                    Request access <span aria-hidden="true">→</span>
                  </a>
                )}
                <a className="access-landing-btn access-landing-btn-ghost" href="#pipeline">
                  See the journey
                </a>
              </div>
              <div className="access-hero-meta" aria-label="Morpheus Wire capabilities">
                <span>Prompt to film</span>
                <span>Script to visuals</span>
                <span>Reference aware</span>
              </div>
            </div>

            <div className="access-ribbon-visual" aria-hidden="true">
              <div className="access-ribbon-aura" />
              {/* Brand graphic: the same React-driven AnimatedLogo
                  component used on the project workspace nav, scaled up
                  to fill the landing hero. It runs a rAF-driven torus
                  ribbon math at high density per frame, so the artwork
                  actually moves (the prior <img src="…icon-animated.svg">
                  was a still export from the brand kit — the file has
                  zero <animate> / <style> tags and only renders one
                  pose). Reusing the same component everywhere keeps the
                  brand motion consistent. */}
              <div className="access-ribbon-anim">
                <AnimatedLogo
                  time={animatedLogoTime}
                  density="high"
                  glow
                  perspective
                  size="100%"
                />
              </div>
              <div className="access-visual-card access-visual-card-top">
                <span>Dream</span>
                <strong>A woman enters a neon conservatory.</strong>
              </div>
              <div className="access-visual-card access-visual-card-bottom">
                <span>See</span>
                <strong>Boards, references and timeline stay connected.</strong>
              </div>
            </div>
          </div>
        </section>

        <section className="access-block" id="pipeline">
          <div className="access-container">
            <p className="access-section-eyebrow">Dream · Connect · Build</p>
            <h2 className="access-section-title">
              Bring a script. Leave with a <em>production</em>.
            </h2>
            <p className="access-section-lede">
              The studio turns creative direction into a clean web workflow: ingest, extract,
              reference, storyboard, timeline and export.
            </p>

            <div className="access-valueprops">
              {valueProps.map((item) => (
                <article className="access-value-card" key={item.number}>
                  <span>{item.number}</span>
                  <h3>{item.title}</h3>
                  <p>{item.body}</p>
                </article>
              ))}
            </div>

            <div className="access-pipeline-wrap">
              <div className="access-pipeline-line" aria-hidden="true" />
              <div className="access-pipeline-grid">
                {pipelineSteps.map((step, index) => (
                  <article className="access-phase" key={step.label}>
                    <div className="access-phase-node">{String(index + 1).padStart(2, '0')}</div>
                    <p className="access-phase-label">Step {String(index + 1).padStart(2, '0')}</p>
                    <h3>{step.label}</h3>
                    <p>{step.body}</p>
                  </article>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="access-block" id="studio">
          <div className="access-container">
            <p className="access-section-eyebrow">Studio</p>
            <h2 className="access-section-title">
              Prompt to film and <em>script to visuals</em> in one room.
            </h2>
            <p className="access-section-lede">
              Build with references, audit the agent output and watch boards populate into a
              production timeline without losing the project connection.
            </p>

            <div className="access-studio-preview" aria-label="Morpheus Wire studio preview">
              <div className="access-studio-chrome">
                <span />
                <span />
                <span />
                <p>
                  project / <strong>dream</strong> / storyboard
                </p>
              </div>
              <div className="access-studio-body">
                <aside className="access-studio-side">
                  <p>Scenes</p>
                  {scenes.map((scene, index) => (
                    <div className={`access-scene-item ${index === 1 ? 'active' : ''}`.trim()} key={scene}>
                      <span>{String(index + 1).padStart(2, '0')}</span>
                      <i aria-hidden="true" />
                      {scene}
                    </div>
                  ))}
                </aside>
                <div className="access-storyboard-grid">
                  {frameStates.map((state, index) => (
                    <div className={`access-frame ${state}`} key={`${state}-${index}`}>
                      <span>{String(index + 1).padStart(3, '0')}</span>
                    </div>
                  ))}
                </div>
                <aside className="access-studio-notes">
                  <p>Director notes</p>
                  <div className="access-chat-msg user">Keep the lead centered. Use the uploaded orchid reference.</div>
                  <div className="access-chat-msg ai">
                    <span>Visual plan</span>
                    Frames now preserve cast, setting and mood continuity.
                  </div>
                  <div className="access-chat-msg ai">
                    <span>Timeline</span>
                    Story beats are ready for review before export.
                  </div>
                </aside>
              </div>
            </div>
          </div>
        </section>

        <section className="access-manifesto" id="manifesto">
          <p>
            <strong>Morpheus Wire</strong> gives directors a language-native way to make images,
            scenes and timelines move together. <em>Dream, prompt, see.</em>
          </p>
          <span>Private beta for production builders</span>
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
                Authentication is not configured on this environment yet. Contact {supportEmail}.
              </div>
            ) : null}

            {isAuthenticatedLanding ? (
              <div className="access-authenticated-panel">
                {authenticatedEmail ? (
                  <p className="access-authenticated-session">Signed in as {authenticatedEmail}</p>
                ) : null}
                <button className="btn-accent access-submit" type="button" onClick={onEnterStudio}>
                  Enter studio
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
                  {busy ? 'Checking access...' : 'Continue'}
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
                    Use a different email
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
              <strong>Morpheus Wire is in private beta.</strong>
              <span>
                Request access with your production email or contact{' '}
                <a href={`mailto:${landingContactEmail}`}>{landingContactEmail}</a>.
              </span>
            </div>

            <p className="access-meta">
              Approved emails continue to sign in or account creation after the access check.
            </p>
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
