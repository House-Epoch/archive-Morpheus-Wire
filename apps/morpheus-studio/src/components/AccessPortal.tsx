import type { FormEvent } from 'react';

interface AccessPortalProps {
  email: string;
  busy: boolean;
  authEnabled: boolean;
  supportEmail: string;
  statusMessage: string | null;
  linkReady: boolean;
  onEmailChange(value: string): void;
  onLookupSubmit(event: FormEvent<HTMLFormElement>): void;
  onMagicLinkSubmit(event: FormEvent<HTMLFormElement>): void;
  onReset(): void;
}

export function AccessPortal({
  email,
  busy,
  authEnabled,
  supportEmail,
  statusMessage,
  linkReady,
  onEmailChange,
  onLookupSubmit,
  onMagicLinkSubmit,
  onReset,
}: AccessPortalProps) {
  return (
    <section className="access-shell">
      <div className="access-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Morpheus Wire access background" />
      </div>
      <div className="access-grid">
        <div className="access-copy">
          <p className="access-eyebrow">Whitelist login</p>
          <h1 className="access-title">Morpheus Wire only opens for approved members.</h1>
          <p className="access-body">
            Start with your work email. The system checks the whitelist registry first, sends a secure
            magic link for approved accounts, and routes everyone else into the invite-only demo path.
          </p>
          <div className="access-bullets">
            <div className="access-bullet">Whitelist check before entry</div>
            <div className="access-bullet">Passwordless secure sign-in</div>
            <div className="access-bullet">Invite-only demo onboarding for everyone else</div>
          </div>
        </div>

        <div className="access-card glass-panel">
          <div className="access-card-header">
            <p className="access-eyebrow">Access check</p>
            <h2>{linkReady ? 'Secure link ready' : 'Enter your work email'}</h2>
            <p className="access-card-copy">
              {linkReady
                ? 'This email is approved. Send a magic link to this browser and continue into the studio once the session resolves.'
                : 'We verify the whitelist registry before sending any auth link or exposing the studio.'}
            </p>
          </div>

          {!authEnabled ? (
            <div className="access-inline-alert">
              Authentication is not configured on this environment yet. Contact {supportEmail}.
            </div>
          ) : null}

          {linkReady ? (
            <form className="access-form" onSubmit={onMagicLinkSubmit}>
              <label className="access-field">
                <span>Approved email</span>
                <input
                  className="input-field"
                  type="email"
                  autoComplete="email"
                  value={email}
                  disabled
                  readOnly
                />
              </label>
              <button className="btn-accent access-submit" disabled={busy || !authEnabled} type="submit">
                {busy ? 'Sending secure link...' : 'Send secure link'}
              </button>
              <button className="btn-secondary access-reset" type="button" onClick={onReset}>
                Use a different email
              </button>
            </form>
          ) : (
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
          )}

          <p className="access-meta">
            Invite requests and support are routed through {supportEmail}.
          </p>
          {statusMessage ? <p className="access-status-message">{statusMessage}</p> : null}
        </div>
      </div>
    </section>
  );
}
