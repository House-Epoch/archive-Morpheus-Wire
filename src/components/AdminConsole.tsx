import { useEffect, useMemo, useState } from 'react';
import {
  formatRoleLabel,
  permissionCatalog,
  type PermissionId,
  type ViewerRole,
} from '../permissions';
import type {
  AccessGrant,
  BetaSignup,
  ContactRequest,
  JobRecord,
  ProjectSummary,
  ViewerState,
} from '../types';

interface GrantFormState {
  email: string;
  role: Exclude<ViewerRole, 'locked'>;
  hours: string;
  note: string;
  permissions: PermissionId[];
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
  viewer: ViewerState;
  grants: AccessGrant[];
  contacts: ContactRequest[];
  jobs: JobRecord[];
  betaSignups: BetaSignup[];
  projects: ProjectSummary[];
  grantForm: GrantFormState;
  projectForm: ProjectFormState;
  busyAction: string | null;
  message: string | null;
  onGrantChange(field: keyof GrantFormState, value: string | PermissionId[]): void;
  onGrantPermissionToggle(permission: PermissionId): void;
  onProjectChange(field: keyof Omit<ProjectFormState, 'coverFile'>, value: string): void;
  onProjectCoverChange(file: File | null): void;
  onCreateGrant(event: React.FormEvent<HTMLFormElement>): void;
  onCreateProject(event: React.FormEvent<HTMLFormElement>): void;
  onRevokeGrant(grantId: string): void;
  onUpdateGrantPermissions(grantId: string, permissions: PermissionId[]): void;
}

type AdminTab = 'members' | 'projects' | 'requests';

function roleOptionsForViewer(viewer: ViewerState) {
  if (viewer.isSuperAdmin) {
    return [
      { value: 'trial' as const, label: 'Trial' },
      { value: 'beta_user' as const, label: 'BETA' },
      { value: 'basic' as const, label: 'Basic' },
      { value: 'premium' as const, label: 'Premium' },
      { value: 'admin' as const, label: 'Admin' },
    ];
  }

  const options = [];
  if (viewer.canGrantTrialAccess) {
    options.push({ value: 'trial' as const, label: 'Trial' });
  }
  if (viewer.canWhitelistMemberTiers) {
    options.push(
      { value: 'beta_user' as const, label: 'BETA' },
      { value: 'basic' as const, label: 'Basic' },
      { value: 'premium' as const, label: 'Premium' },
    );
  }
  return options;
}

function canSetUnregistered(viewer: ViewerState, grantRole: AccessGrant['role']) {
  if (viewer.isSuperAdmin) {
    return grantRole !== 'super_admin';
  }
  if (grantRole === 'trial') {
    return viewer.canGrantTrialAccess;
  }
  if (['beta_user', 'basic', 'premium', 'member'].includes(grantRole)) {
    return viewer.canWhitelistMemberTiers;
  }
  return false;
}

export function AdminConsole({
  viewer,
  grants,
  contacts,
  jobs,
  betaSignups,
  projects,
  grantForm,
  projectForm,
  busyAction,
  message,
  onGrantChange,
  onGrantPermissionToggle,
  onProjectChange,
  onProjectCoverChange,
  onCreateGrant,
  onCreateProject,
  onRevokeGrant,
  onUpdateGrantPermissions,
}: AdminConsoleProps) {
  const availableTabs = useMemo(() => {
    const tabs: Array<{ id: AdminTab; label: string }> = [];
    if (viewer.canManageMembers) tabs.push({ id: 'members', label: 'Manage members' });
    if (viewer.canManageProjects) tabs.push({ id: 'projects', label: 'Projects' });
    if (viewer.canReviewRequests) tabs.push({ id: 'requests', label: 'Requests' });
    return tabs;
  }, [viewer.canManageMembers, viewer.canManageProjects, viewer.canReviewRequests]);

  const [activeTab, setActiveTab] = useState<AdminTab>(availableTabs[0]?.id ?? 'members');
  const [permissionDrafts, setPermissionDrafts] = useState<Record<string, PermissionId[]>>({});

  useEffect(() => {
    if (!availableTabs.some((tab) => tab.id === activeTab)) {
      setActiveTab(availableTabs[0]?.id ?? 'members');
    }
  }, [activeTab, availableTabs]);

  useEffect(() => {
    setPermissionDrafts(
      Object.fromEntries(grants.map((grant) => [grant.id, [...grant.permissions]])),
    );
  }, [grants]);

  const roleOptions = roleOptionsForViewer(viewer);

  return (
    <section className="admin-console" data-guide-id="admin-console">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Admin console</p>
          <h3>Promotion tiers, whitelist controls, and member permissions</h3>
        </div>
        <span className="role-pill">{formatRoleLabel(viewer.role)}</span>
      </div>
      {message ? <p className="inline-message">{message}</p> : null}

      <div className="subtab-row">
        {availableTabs.map((tab) => (
          <button
            key={tab.id}
            className={`subtab-button ${activeTab === tab.id ? 'is-active' : ''}`}
            data-guide-id={tab.id === 'members' ? 'admin-members-tab' : undefined}
            type="button"
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {activeTab === 'members' ? (
        <>
          <div className="admin-grid">
            <div className="glass-card admin-card">
              <h4>Grant or refresh member access</h4>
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
                    <span>Tier</span>
                    <select
                      value={grantForm.role}
                      onChange={(event) => onGrantChange('role', event.target.value)}
                    >
                      {roleOptions.map((option) => (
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
                {viewer.canEditPermissions ? (
                  <div className="permission-checklist">
                    <p className="meta-copy">Permission checklist</p>
                    <div className="permission-grid">
                      {permissionCatalog.map((permission) => (
                        <label className="permission-item" key={permission.id}>
                          <input
                            checked={grantForm.permissions.includes(permission.id)}
                            type="checkbox"
                            onChange={() => onGrantPermissionToggle(permission.id)}
                          />
                          <span>
                            <strong>{permission.label}</strong>
                            <small>{permission.description}</small>
                          </span>
                        </label>
                      ))}
                    </div>
                  </div>
                ) : null}
                <button className="primary-button" disabled={busyAction === 'grant'} type="submit">
                  {busyAction === 'grant' ? 'Saving...' : 'Save grant'}
                </button>
              </form>
            </div>

            <div className="glass-card admin-card">
              <div className="section-heading">
                <h4>Member tiers</h4>
                <span className="meta-copy">{grants.length} grant records</span>
              </div>
              <div className="list-stack">
                {grants.map((grant) => (
                  <div className="list-row" key={grant.id}>
                    <div className="grant-row">
                      <div>
                        <strong>{grant.email}</strong>
                        <p>
                          {formatRoleLabel(grant.role)} · granted by {grant.grantedByEmail}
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
                        {grant.active && canSetUnregistered(viewer, grant.role) ? (
                          <button
                            className="secondary-button"
                            disabled={busyAction === `revoke:${grant.id}`}
                            type="button"
                            onClick={() => onRevokeGrant(grant.id)}
                          >
                            Set unregistered
                          </button>
                        ) : null}
                      </div>
                    </div>
                    <div className="permission-pill-row">
                      {grant.permissions.map((permission) => (
                        <span className="role-pill muted" key={permission}>
                          {permissionCatalog.find((item) => item.id === permission)?.label ?? permission}
                        </span>
                      ))}
                    </div>
                    {viewer.canEditPermissions && grant.role !== 'super_admin' ? (
                      <div className="permission-grid live-grant-grid">
                        {permissionCatalog.map((permission) => (
                          <label className="permission-item" key={permission.id}>
                            <input
                              checked={(permissionDrafts[grant.id] ?? []).includes(permission.id)}
                              type="checkbox"
                              onChange={() => {
                                setPermissionDrafts((current) => {
                                  const next = new Set(current[grant.id] ?? []);
                                  if (next.has(permission.id)) {
                                    next.delete(permission.id);
                                  } else {
                                    next.add(permission.id);
                                  }
                                  return {
                                    ...current,
                                    [grant.id]: [...next],
                                  };
                                });
                              }}
                            />
                            <span>
                              <strong>{permission.label}</strong>
                              <small>{permission.description}</small>
                            </span>
                          </label>
                        ))}
                        <button
                          className="secondary-button"
                          disabled={busyAction === `permissions:${grant.id}`}
                          type="button"
                          onClick={() => onUpdateGrantPermissions(grant.id, permissionDrafts[grant.id] ?? [])}
                        >
                          {busyAction === `permissions:${grant.id}` ? 'Saving...' : 'Save checklist'}
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      ) : null}

      {activeTab === 'projects' ? (
        <div className="admin-grid">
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
      ) : null}

      {activeTab === 'requests' ? (
        <div className="admin-grid">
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
          <div className="glass-card admin-card">
            <div className="section-heading">
              <h4>Beta and news signups</h4>
              <span className="meta-copy">{betaSignups.length} messages</span>
            </div>
            <div className="list-stack">
              {betaSignups.map((signup) => (
                <div className="list-row" key={signup.id}>
                  <div>
                    <strong>{signup.name}</strong>
                    <p>
                      {signup.requesterEmail}
                      {signup.company ? ` · ${signup.company}` : ''}
                    </p>
                    <p>{signup.interest}</p>
                  </div>
                  <span className="role-pill muted">{signup.sourceRole}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="glass-card admin-card">
            <div className="section-heading">
              <h4>Background jobs</h4>
              <span className="meta-copy">{jobs.length} recent jobs</span>
            </div>
            <div className="list-stack">
              {jobs.map((job) => (
                <div className="list-row" key={job.id}>
                  <div>
                    <strong>{job.jobType}</strong>
                    <p>
                      {job.sourceTable || 'system'}
                      {job.sourceId ? ` · ${job.sourceId}` : ''}
                    </p>
                    <p>
                      attempt {job.attempts} of {job.maxAttempts}
                      {job.lastError ? ` · ${job.lastError}` : ''}
                    </p>
                  </div>
                  <span className="role-pill muted">{job.status}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
