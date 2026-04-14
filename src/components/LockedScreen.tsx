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
  busy: boolean;
  statusMessage: string | null;
  onChange(field: 'name' | 'email' | 'company' | 'message', value: string): void;
  onSubmit(event: React.FormEvent<HTMLFormElement>): void;
}

export function LockedScreen({
  supportEmail,
  lockoutMessage,
  viewer,
  contactState,
  busy,
  statusMessage,
  onChange,
  onSubmit,
}: LockedScreenProps) {
  return (
    <section className="screen locked-screen">
      <div className="screen-backdrop">
        <img src="/closing-bg.jpg" alt="Locked directory backdrop" />
      </div>
      <div className="screen-shell narrow">
        <div className="glass-card locked-card">
          <p className="eyebrow">Directory locked</p>
          <h1>Project access is currently restricted.</h1>
          <p className="body-copy">{lockoutMessage}</p>
          <div className="status-row">
            <span className="role-pill">Status: {viewer.role.replace('_', ' ')}</span>
            {viewer.grantExpiresAt ? (
              <span className="role-pill muted">
                Trial ends {new Date(viewer.grantExpiresAt).toLocaleString()}
              </span>
            ) : null}
          </div>
          <p className="meta-copy">
            Need access now? Submit a request below or email{' '}
            <a href={`mailto:${supportEmail}`}>{supportEmail}</a>.
          </p>
          <form className="contact-form" onSubmit={onSubmit}>
            <div className="field-grid">
              <label className="field">
                <span>Name</span>
                <input
                  placeholder="Your name"
                  value={contactState.name}
                  onChange={(event) => onChange('name', event.target.value)}
                />
              </label>
              <label className="field">
                <span>Email</span>
                <input
                  placeholder="you@company.com"
                  type="email"
                  value={contactState.email}
                  onChange={(event) => onChange('email', event.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Company or team</span>
              <input
                placeholder="Optional"
                value={contactState.company}
                onChange={(event) => onChange('company', event.target.value)}
              />
            </label>
            <label className="field">
              <span>Why you need access</span>
              <textarea
                placeholder="Tell the team what you need, which project you’re trying to access, and your timeline."
                rows={5}
                value={contactState.message}
                onChange={(event) => onChange('message', event.target.value)}
              />
            </label>
            <button className="primary-button" disabled={busy} type="submit">
              {busy ? 'Sending request...' : 'Request review access'}
            </button>
            {statusMessage ? <p className="inline-message">{statusMessage}</p> : null}
          </form>
        </div>
      </div>
    </section>
  );
}
