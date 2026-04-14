import { formatRoleLabel } from '../permissions';
import type { ViewerState } from '../types';

interface BetaNewsPanelProps {
  viewer: ViewerState;
  state: {
    name: string;
    email: string;
    company: string;
    interest: string;
  };
  busy: boolean;
  statusMessage: string | null;
  onChange(field: 'name' | 'email' | 'company' | 'interest', value: string): void;
  onSubmit(event: React.FormEvent<HTMLFormElement>): void;
}

const feedItems = [
  'Weekly release notes for access changes, usage ceilings, and new creative tooling.',
  'Early beta calls for experimental operators before they hit the main directory.',
  'Announcements when additional demo tokens or broader tiers become available.',
];

export function BetaNewsPanel({
  viewer,
  state,
  busy,
  statusMessage,
  onChange,
  onSubmit,
}: BetaNewsPanelProps) {
  return (
    <section className="glass-card beta-panel" data-guide-id="beta-panel">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Beta access</p>
          <h3>Stay in the loop while the product tier evolves.</h3>
        </div>
        <span className="role-pill">{formatRoleLabel(viewer.role)}</span>
      </div>
      <div className="admin-grid">
        <div className="glass-card beta-card">
          <h4>Current usage policy</h4>
          <div className="list-stack">
            <div className="list-row">
              <div>
                <strong>Rate policy</strong>
                <p>
                  {viewer.usagePolicy === 'unrestricted'
                    ? 'No token restrictions for admins.'
                    : viewer.usagePolicy === 'heavy_rate_limited'
                      ? 'Heavy rate limiting is active for beta users.'
                      : viewer.usagePolicy === 'trial'
                        ? 'Trial usage is limited and temporary.'
                        : viewer.usagePolicy === 'standard'
                          ? 'Standard project access.'
                          : 'No active usage quota.'}
                </p>
              </div>
            </div>
            <div className="list-row">
              <div>
                <strong>Demo tokens</strong>
                <p>
                  {viewer.demoProjectLimit === null
                    ? 'Unlimited project creation for your current tier.'
                    : `${viewer.demoProjectsRemaining} of ${viewer.demoProjectLimit} demo token project slots remaining.`}
                </p>
              </div>
            </div>
          </div>
        </div>

        <div className="glass-card beta-card">
          <h4>News feed</h4>
          <div className="list-stack">
            {feedItems.map((item) => (
              <div className="list-row" key={item}>
                <div>
                  <strong>House Epoch update</strong>
                  <p>{item}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="glass-card beta-card beta-signup-card">
        <h4>Join the beta access and news list</h4>
        <form className="stack-form" onSubmit={onSubmit}>
          <div className="field-grid">
            <label className="field">
              <span>Name</span>
              <input
                placeholder="Your name"
                value={state.name}
                onChange={(event) => onChange('name', event.target.value)}
              />
            </label>
            <label className="field">
              <span>Email</span>
              <input
                placeholder="you@company.com"
                type="email"
                value={state.email}
                onChange={(event) => onChange('email', event.target.value)}
              />
            </label>
          </div>
          <label className="field">
            <span>Company</span>
            <input
              placeholder="Optional"
              value={state.company}
              onChange={(event) => onChange('company', event.target.value)}
            />
          </label>
          <label className="field">
            <span>What do you want from the beta?</span>
            <textarea
              placeholder="Tell the team what you want access to next."
              rows={4}
              value={state.interest}
              onChange={(event) => onChange('interest', event.target.value)}
            />
          </label>
          <button className="primary-button" disabled={busy} type="submit">
            {busy ? 'Submitting...' : 'Join beta access and news'}
          </button>
          {statusMessage ? <p className="inline-message">{statusMessage}</p> : null}
        </form>
      </div>
    </section>
  );
}
