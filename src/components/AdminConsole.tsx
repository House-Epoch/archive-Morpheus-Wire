import type { AccessGrant, ContactRequest, ProjectSummary, ViewerRole } from '../types';

interface GrantFormState {
  email: string;
  role: ViewerRole | 'trial';
  hours: string;
  note: string;
}

interface ProjectFormState {
  title: string;
  slug: string;
  tagline: string;
  summary: string;
  featuredRank: string;
  coverFile: File | null;
}

interface AdminConsoleProps {
  role: ViewerRole;
  grants: AccessGrant[];
  contacts: ContactRequest[];
  projects: ProjectSummary[];
  grantForm: GrantFormState;
  projectForm: ProjectFormState;
  busyAction: string | null;
  message: string | null;
  onGrantChange(field: keyof GrantFormState, value: string): void;
  onProjectChange(field: keyof Omit<ProjectFormState, 'coverFile'>, value: string): void;
  onProjectCoverChange(file: File | null): void;
  onCreateGrant(event: React.FormEvent<HTMLFormElement>): void;
  onCreateProject(event: React.FormEvent<HTMLFormElement>): void;
  onRevokeGrant(grantId: string): void;
}

const roleOptions: Record<ViewerRole, Array<{ value: GrantFormState['role']; label: string }>> = {
  locked: [{ value: 'trial', label: 'Trial' }],
  trial: [{ value: 'trial', label: 'Trial' }],
  member: [{ value: 'trial', label: 'Trial' }],
  admin: [{ value: 'trial', label: '24h trial' }],
  super_admin: [
    { value: 'trial', label: '24h trial' },
    { value: 'member', label: 'Member' },
    { value: 'admin', label: 'Admin' },
  ],
};

export function AdminConsole({
  role,
  grants,
  contacts,
  projects,
  grantForm,
  projectForm,
  busyAction,
  message,
  onGrantChange,
  onProjectChange,
  onProjectCoverChange,
  onCreateGrant,
  onCreateProject,
  onRevokeGrant,
}: AdminConsoleProps) {
  const availableRoles = roleOptions[role] ?? roleOptions.admin;

  return (
    <section className="admin-console">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Admin console</p>
          <h3>Whitelist, trial, and project controls</h3>
        </div>
        <span className="role-pill">{role.replace('_', ' ')}</span>
      </div>
      {message ? <p className="inline-message">{message}</p> : null}
      <div className="admin-grid">
        <div className="glass-card admin-card">
          <h4>Create or refresh an access grant</h4>
          <form className="stack-form" onSubmit={onCreateGrant}>
            <label className="field">
              <span>Email</span>
              <input
                placeholder="new.operator@company.com"
                value={grantForm.email}
                onChange={(event) => onGrantChange('email', event.target.value)}
              />
            </label>
            <div className="field-grid">
              <label className="field">
                <span>Role</span>
                <select
                  value={grantForm.role}
                  onChange={(event) => onGrantChange('role', event.target.value)}
                >
                  {availableRoles.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Hours</span>
                <input
                  disabled={grantForm.role !== 'trial'}
                  max={24}
                  min={1}
                  type="number"
                  value={grantForm.hours}
                  onChange={(event) => onGrantChange('hours', event.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Note</span>
              <textarea
                placeholder="Internal note about this approval."
                rows={3}
                value={grantForm.note}
                onChange={(event) => onGrantChange('note', event.target.value)}
              />
            </label>
            <button className="primary-button" disabled={busyAction === 'grant'} type="submit">
              {busyAction === 'grant' ? 'Saving...' : 'Save grant'}
            </button>
          </form>
        </div>

        <div className="glass-card admin-card">
          <h4>Create a project directory entry</h4>
          <form className="stack-form" onSubmit={onCreateProject}>
            <label className="field">
              <span>Project title</span>
              <input
                placeholder="Project Atlas"
                value={projectForm.title}
                onChange={(event) => onProjectChange('title', event.target.value)}
              />
            </label>
            <div className="field-grid">
              <label className="field">
                <span>Slug</span>
                <input
                  placeholder="project-atlas"
                  value={projectForm.slug}
                  onChange={(event) => onProjectChange('slug', event.target.value)}
                />
              </label>
              <label className="field">
                <span>Featured rank</span>
                <input
                  min={1}
                  type="number"
                  value={projectForm.featuredRank}
                  onChange={(event) => onProjectChange('featuredRank', event.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Tagline</span>
              <input
                placeholder="High-priority studio initiative"
                value={projectForm.tagline}
                onChange={(event) => onProjectChange('tagline', event.target.value)}
              />
            </label>
            <label className="field">
              <span>Summary</span>
              <textarea
                placeholder="Short brief for the directory card."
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
            <button className="primary-button" disabled={busyAction === 'project'} type="submit">
              {busyAction === 'project' ? 'Publishing...' : 'Create project'}
            </button>
          </form>
        </div>
      </div>

      <div className="admin-grid">
        <div className="glass-card admin-card">
          <div className="section-heading">
            <h4>Access grants</h4>
            <span className="meta-copy">{grants.length} entries</span>
          </div>
          <div className="list-stack">
            {grants.map((grant) => (
              <div className="list-row" key={grant.id}>
                <div>
                  <strong>{grant.email}</strong>
                  <p>
                    {grant.role.replace('_', ' ')} · granted by {grant.grantedByEmail}
                  </p>
                  <p>
                    {grant.expiresAt
                      ? `Expires ${new Date(grant.expiresAt).toLocaleString()}`
                      : 'No expiry'}
                  </p>
                </div>
                <div className="list-row-actions">
                  <span className={`role-pill ${grant.active ? '' : 'muted'}`}>
                    {grant.active ? 'active' : 'revoked'}
                  </span>
                  {grant.active ? (
                    <button
                      className="secondary-button"
                      disabled={busyAction === `revoke:${grant.id}`}
                      type="button"
                      onClick={() => onRevokeGrant(grant.id)}
                    >
                      Revoke
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="glass-card admin-card">
          <div className="section-heading">
            <h4>Project directory</h4>
            <span className="meta-copy">{projects.length} published</span>
          </div>
          <div className="list-stack">
            {projects.map((project) => (
              <div className="list-row" key={project.id}>
                <div>
                  <strong>{project.title}</strong>
                  <p>{project.tagline || 'No tagline yet'}</p>
                  <p>{project.slug}</p>
                </div>
                <span className="role-pill muted">rank {project.featuredRank}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="glass-card admin-card">
        <div className="section-heading">
          <h4>Access requests</h4>
          <span className="meta-copy">{contacts.length} messages</span>
        </div>
        <div className="list-stack">
          {contacts.map((contact) => (
            <div className="list-row" key={contact.id}>
              <div>
                <strong>{contact.name}</strong>
                <p>
                  {contact.requesterEmail}
                  {contact.company ? ` · ${contact.company}` : ''}
                </p>
                <p>{contact.message}</p>
              </div>
              <span className="role-pill muted">{contact.viewerRole}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
