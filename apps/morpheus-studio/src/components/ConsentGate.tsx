import { useState } from 'react';
import { recordConsent } from '../lib/auth';
import type { ConsentStatus } from '../types/auth';

interface ConsentGateProps {
  accessToken: string;
  supportEmail: string;
  onAccepted: (consent: ConsentStatus) => void;
  onSignOut: () => void;
}

/**
 * Full-screen blocking gate shown to an authenticated user who has not yet
 * accepted the current legal-document versions. The studio does not render
 * until acceptance is recorded server-side.
 */
export function ConsentGate({ accessToken, supportEmail, onAccepted, onSignOut }: ConsentGateProps) {
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!agreed || busy) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await recordConsent(accessToken);
      onAccepted(result.consent);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record your acceptance. Please try again.');
      setBusy(false);
    }
  };

  return (
    <div className="consent-gate">
      <div className="consent-card">
        <h1>Before you continue</h1>
        <p>
          Morpheus Wire is in beta. To use the service, please review and accept the documents below.
          Generating content sends your prompts and uploaded media to third-party AI providers, as
          described in our AI &amp; data processing notice.
        </p>
        <ul className="consent-doc-list">
          <li>
            <a href="/legal/terms-of-service" target="_blank" rel="noreferrer">
              Terms of Service
            </a>
          </li>
          <li>
            <a href="/legal/privacy-policy" target="_blank" rel="noreferrer">
              Privacy Policy
            </a>
          </li>
          <li>
            <a href="/legal/cookie-and-ai-notice" target="_blank" rel="noreferrer">
              AI &amp; data processing notice
            </a>
          </li>
          <li>
            <a href="/legal/acceptable-use-policy" target="_blank" rel="noreferrer">
              Acceptable Use Policy
            </a>
          </li>
        </ul>
        <label className="consent-check">
          <input type="checkbox" checked={agreed} onChange={(event) => setAgreed(event.target.checked)} />
          <span>
            I have read and agree to the Terms of Service, Privacy Policy, and Acceptable Use Policy, and
            I understand that my prompts and uploads are processed by third-party AI providers as described.
          </span>
        </label>
        {error ? <p className="consent-error">{error}</p> : null}
        <div className="consent-actions">
          <button
            type="button"
            className="consent-accept"
            disabled={!agreed || busy}
            onClick={() => void submit()}
          >
            {busy ? 'Saving…' : 'Agree and continue'}
          </button>
          <button type="button" className="consent-decline" onClick={onSignOut}>
            Sign out
          </button>
        </div>
        <p className="consent-support">Questions? Contact {supportEmail}.</p>
      </div>
    </div>
  );
}
