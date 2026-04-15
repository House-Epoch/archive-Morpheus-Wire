import { ExternalLink, KeyRound } from 'lucide-react';

interface AuthActionPageProps {
  action: 'signup' | 'recovery' | 'invite' | 'email_change' | 'magiclink' | 'reauthentication' | 'unknown';
  continueUrl: string | null;
  supportEmail: string;
}

function getActionCopy(action: AuthActionPageProps['action']) {
  if (action === 'recovery') {
    return {
      eyebrow: 'Password reset',
      title: 'Confirm the reset in one controlled step.',
      body:
        'Your email opens a safe handoff page first. The actual reset token is only consumed when you choose to continue, which avoids scanners and link prefetch from burning the recovery session early.',
      button: 'Continue to reset password',
    };
  }

  if (action === 'signup') {
    return {
      eyebrow: 'Confirm account',
      title: 'Finish account confirmation before entering the studio.',
      body:
        'The confirmation token stays behind this intermediate step so automated link scanners do not consume it before you do.',
      button: 'Continue to confirm account',
    };
  }

  return {
    eyebrow: 'Confirm access',
    title: 'Continue the authentication step securely.',
    body:
      'The email link routes through this page so the final token-bearing URL is only opened by an intentional user action.',
    button: 'Continue',
  };
}

export function AuthActionPage({
  action,
  continueUrl,
  supportEmail,
}: AuthActionPageProps) {
  const copy = getActionCopy(action);

  return (
    <section className="access-shell">
      <div className="access-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Morpheus Wire access background" />
      </div>
      <div className="access-grid">
        <div className="access-copy">
          <p className="access-eyebrow">{copy.eyebrow}</p>
          <h1 className="access-title">{copy.title}</h1>
          <p className="access-body">{copy.body}</p>
        </div>

        <div className="access-card glass-panel auth-action-card">
          <div className="access-card-header">
            <p className="access-eyebrow">Verification gate</p>
            <h2>Open the secure verification step</h2>
            <p className="access-card-copy">
              This page intentionally separates the email click from the token verification request.
            </p>
          </div>

          {continueUrl ? (
            <div className="auth-action-stack">
              <button
                className="btn-accent access-submit"
                type="button"
                onClick={() => window.location.assign(continueUrl)}
              >
                <KeyRound size={16} />
                {copy.button}
              </button>
              <a className="btn-secondary auth-action-link" href={continueUrl}>
                <ExternalLink size={16} />
                Open direct verification link
              </a>
            </div>
          ) : (
            <div className="access-inline-alert">
              The email handoff link is missing the verification details needed to continue. Request a fresh email or
              contact {supportEmail}.
            </div>
          )}

          <div className="access-security-note">
            <strong>Need help?</strong>
            <span>
              Contact <a href={`mailto:${supportEmail}`}>{supportEmail}</a>.
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
