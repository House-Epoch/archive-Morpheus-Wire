import { formatRoleLabel } from '../permissions';
import type { ViewerState } from '../types';

interface NewsMorePageProps {
  viewer: ViewerState;
  supportEmail: string;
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

const newsItems = [
  {
    label: 'Pipeline notes',
    title: 'Hermetic manifest work is becoming the default graph path.',
    body: 'Recent work is focused on cleaner parser language, stronger graph closure, and fewer failed gates between script approval and media generation.',
  },
  {
    label: 'Creative tools',
    title: 'Reference image handling is being tightened across cast, locations, and props.',
    body: 'The project image ladder is being tuned so uploaded references, generated references, covers, and frame outputs stay easier to audit.',
  },
  {
    label: 'Access',
    title: 'Beta access remains tiered while the production queue stabilizes.',
    body: 'Usage policy, project slots, and available controls will expand as the worker pipeline becomes more predictable under long jobs.',
  },
];

const moreItems = [
  {
    title: 'Getting started',
    body: 'Start with one clean source file, add only the references you want the system to obey, then approve each stage after the graph reads correctly.',
  },
  {
    title: 'Reference uploads',
    body: 'Cast, location, and prop images work best when the subject is clear, uncluttered, and named exactly as it appears in the story materials.',
  },
  {
    title: 'Support',
    body: 'Project issues, account access, and pipeline questions can go directly to House Epoch support.',
  },
];

export function NewsMorePage({
  viewer,
  supportEmail,
  state,
  busy,
  statusMessage,
  onChange,
  onSubmit,
}: NewsMorePageProps) {
  return (
    <section className="news-more-page" data-guide-id="news-more-page">
      <section className="news-landing-surface">
        <img src="/timeline-02.jpg" alt="Morpheuse Wire news" />
        <div className="news-landing-shade" />
        <div className="news-landing-copy">
          <span className="section-kicker">News &amp; More</span>
          <h2>Updates, release notes, and practical ways to keep projects moving.</h2>
          <p>
            Follow what changed, what is being tuned next, and where to get help before a build
            blocks your production flow.
          </p>
          <div className="news-landing-actions">
            <span className="role-pill">{formatRoleLabel(viewer.role)}</span>
            <a className="secondary-button news-support-link" href={`mailto:${supportEmail}`}>
              Contact support
            </a>
          </div>
        </div>
      </section>

      <section className="news-more-grid">
        <div className="news-list-panel glass-card">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Latest</p>
              <h3>Product notes</h3>
            </div>
            <span className="role-pill muted">
              {viewer.usagePolicy === 'unrestricted'
                ? 'Unlimited usage'
                : viewer.usagePolicy === 'heavy_rate_limited'
                  ? 'Beta queue'
                  : viewer.usagePolicy === 'trial'
                    ? 'Trial usage'
                    : 'Standard'}
            </span>
          </div>
          <div className="news-item-list">
            {newsItems.map((item) => (
              <article className="news-item" key={item.title}>
                <span>{item.label}</span>
                <h4>{item.title}</h4>
                <p>{item.body}</p>
              </article>
            ))}
          </div>
        </div>

        <div className="news-more-side">
          <div className="news-list-panel glass-card">
            <p className="eyebrow">More</p>
            <div className="news-item-list compact">
              {moreItems.map((item) => (
                <article className="news-item" key={item.title}>
                  <h4>{item.title}</h4>
                  <p>{item.body}</p>
                </article>
              ))}
            </div>
          </div>

          <div className="news-list-panel glass-card">
            <p className="eyebrow">Beta list</p>
            <h3>Get future access notes</h3>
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
                <span>What should the team know?</span>
                <textarea
                  placeholder="Tell the team what you want access to next."
                  rows={4}
                  value={state.interest}
                  onChange={(event) => onChange('interest', event.target.value)}
                />
              </label>
              <button className="primary-button" disabled={busy} type="submit">
                {busy ? 'Submitting...' : 'Join the update list'}
              </button>
              {statusMessage ? <p className="inline-message">{statusMessage}</p> : null}
            </form>
          </div>
        </div>
      </section>
    </section>
  );
}
