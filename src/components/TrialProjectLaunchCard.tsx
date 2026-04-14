import { formatRoleLabel } from '../permissions';
import type { ViewerState } from '../types';

interface TrialProjectLaunchCardProps {
  viewer: ViewerState;
  projectForm: {
    title: string;
    slug: string;
    tagline: string;
    summary: string;
    coverFile: File | null;
  };
  busy: boolean;
  onProjectChange(field: 'title' | 'slug' | 'tagline' | 'summary', value: string): void;
  onProjectCoverChange(file: File | null): void;
  onSubmit(event: React.FormEvent<HTMLFormElement>): void;
}

export function TrialProjectLaunchCard({
  viewer,
  projectForm,
  busy,
  onProjectChange,
  onProjectCoverChange,
  onSubmit,
}: TrialProjectLaunchCardProps) {
  return (
    <section className="glass-card trial-project-card">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Demo token launch</p>
          <h3>Build a project with your {formatRoleLabel(viewer.role)} allowance.</h3>
        </div>
        <span className="role-pill">
          {viewer.demoProjectsRemaining} demo token
          {viewer.demoProjectsRemaining === 1 ? '' : 's'} left
        </span>
      </div>
      <p className="body-copy">
        Trial accounts start with one invisible demo token. Beta users keep one more demo token under
        heavy rate limits. The token stays internal; it is not displayed on the project card.
      </p>
      <form className="stack-form" onSubmit={onSubmit}>
        <div className="field-grid">
          <label className="field">
            <span>Project title</span>
            <input
              placeholder="Demo project"
              value={projectForm.title}
              onChange={(event) => onProjectChange('title', event.target.value)}
            />
          </label>
          <label className="field">
            <span>Slug</span>
            <input
              placeholder="demo-project"
              value={projectForm.slug}
              onChange={(event) => onProjectChange('slug', event.target.value)}
            />
          </label>
        </div>
        <label className="field">
          <span>Tagline</span>
          <input
            placeholder="What makes this demo worth reviewing?"
            value={projectForm.tagline}
            onChange={(event) => onProjectChange('tagline', event.target.value)}
          />
        </label>
        <label className="field">
          <span>Summary</span>
          <textarea
            placeholder="Short brief for the demo project."
            rows={3}
            value={projectForm.summary}
            onChange={(event) => onProjectChange('summary', event.target.value)}
          />
        </label>
        <label className="field">
          <span>Cover image</span>
          <input
            accept="image/*"
            type="file"
            onChange={(event) => onProjectCoverChange(event.target.files?.[0] ?? null)}
          />
        </label>
        <button className="primary-button" disabled={busy} type="submit">
          {busy ? 'Creating project...' : 'Create demo project'}
        </button>
      </form>
    </section>
  );
}
