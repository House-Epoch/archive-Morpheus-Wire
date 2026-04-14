import { formatRoleLabel } from '../permissions';
import type { ViewerState } from '../types';

interface LockedScreenProps {
  supportEmail: string;
  lockoutMessage: string;
  viewer: ViewerState;
  contactState: {
    name: string;
    email: string;
    company: string;
    message: string;
  };
  betaState: {
    name: string;
    email: string;
    company: string;
    interest: string;
  };
  contactBusy: boolean;
  betaBusy: boolean;
  contactStatusMessage: string | null;
  betaStatusMessage: string | null;
  onContactChange(field: 'name' | 'email' | 'company' | 'message', value: string): void;
  onContactSubmit(event: React.FormEvent<HTMLFormElement>): void;
  onBetaChange(field: 'name' | 'email' | 'company' | 'interest', value: string): void;
  onBetaSubmit(event: React.FormEvent<HTMLFormElement>): void;
}

export function LockedScreen({
  supportEmail,
  lockoutMessage,
  viewer,
  contactState,
  betaState,
  contactBusy,
  betaBusy,
  contactStatusMessage,
  betaStatusMessage,
  onContactChange,
  onContactSubmit,
  onBetaChange,
  onBetaSubmit,
}: LockedScreenProps) {
  const showBetaSignup = viewer.trialExpired || viewer.lockedReason === 'trial_expired';

  return (
    <section className="screen locked-screen">
      <div className="screen-backdrop">
        <img src="/closing-bg.jpg" alt="Locked directory backdrop" />
      </div>
      <div className="screen-shell narrow">
        <div className="glass-card locked-card">
          <p className="eyebrow">{showBetaSignup ? 'Trial expired' : 'Directory locked'}</p>
          <h1>
            {showBetaSignup
              ? 'Your 24-hour trial window has ended.'
              : 'Project access is currently restricted.'}
          </h1>
          <p className="body-copy">
            {showBetaSignup
              ? 'You have been moved back to the unregistered state. Join beta access below to continue under the beta_user tier with one additional demo token and heavy rate limiting.'
              : lockoutMessage}
          </p>
          <div className="status-row">
            <span className="role-pill">Status: {formatRoleLabel(viewer.role)}</span>
            {viewer.trialExpiredAt ? (
              <span className="role-pill muted">
                Trial ended {new Date(viewer.trialExpiredAt).toLocaleString()}
              </span>
            ) : null}
          </div>
          <p className="meta-copy">
            Need access now? Submit a request below or email{' '}
            <a href={`mailto:${supportEmail}`}>{supportEmail}</a>.
          </p>
          <form className="contact-form" onSubmit={onContactSubmit}>
            <div className="field-grid">
              <label className="field">
                <span>Name</span>
                <input
                  placeholder="Your name"
                  value={contactState.name}
                  onChange={(event) => onContactChange('name', event.target.value)}
                />
              </label>
              <label className="field">
                <span>Email</span>
                <input
                  placeholder="you@company.com"
                  type="email"
                  value={contactState.email}
                  onChange={(event) => onContactChange('email', event.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Company or team</span>
              <input
                placeholder="Optional"
                value={contactState.company}
                onChange={(event) => onContactChange('company', event.target.value)}
              />
            </label>
            <label className="field">
              <span>Why you need access</span>
              <textarea
                placeholder="Tell the team what you need, which project you’re trying to access, and your timeline."
                rows={5}
                value={contactState.message}
                onChange={(event) => onContactChange('message', event.target.value)}
              />
            </label>
            <button className="primary-button" disabled={contactBusy} type="submit">
              {contactBusy ? 'Sending request...' : 'Request review access'}
            </button>
            {contactStatusMessage ? <p className="inline-message">{contactStatusMessage}</p> : null}
          </form>

          {showBetaSignup ? (
            <div className="glass-card beta-inline-card">
              <h3>Join beta access and the news feed</h3>
              <p className="body-copy">
                Beta users receive one more demo token project slot under heavy rate limits and stay on the product update list.
              </p>
              <form className="stack-form" onSubmit={onBetaSubmit}>
                <div className="field-grid">
                  <label className="field">
                    <span>Name</span>
                    <input
                      placeholder="Your name"
                      value={betaState.name}
                      onChange={(event) => onBetaChange('name', event.target.value)}
                    />
                  </label>
                  <label className="field">
                    <span>Email</span>
                    <input
                      placeholder="you@company.com"
                      type="email"
                      value={betaState.email}
                      onChange={(event) => onBetaChange('email', event.target.value)}
                    />
                  </label>
                </div>
                <label className="field">
                  <span>Company</span>
                  <input
                    placeholder="Optional"
                    value={betaState.company}
                    onChange={(event) => onBetaChange('company', event.target.value)}
                  />
                </label>
                <label className="field">
                  <span>What should beta unlock next?</span>
                  <textarea
                    placeholder="Tell the team what you want after the trial."
                    rows={4}
                    value={betaState.interest}
                    onChange={(event) => onBetaChange('interest', event.target.value)}
                  />
                </label>
                <button className="primary-button" disabled={betaBusy} type="submit">
                  {betaBusy ? 'Joining beta...' : 'Join beta access'}
                </button>
                {betaStatusMessage ? <p className="inline-message">{betaStatusMessage}</p> : null}
              </form>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}
