import { useMemo, useState } from 'react';
import {
  ArrowLeft,
  BriefcaseBusiness,
  FileText,
  Gauge,
  Globe2,
  Inbox,
  LayoutDashboard,
  LockKeyhole,
  LogOut,
  Megaphone,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import { formatRoleLabel, permissionCatalog } from '../lib/permissions';
import type { AuthViewerState } from '../types/auth';
import { UsageHub } from './team-console/UsageHub';
import { OperationsHub } from './team-console/OperationsHub';

type ConsoleCapability =
  | 'canManageMembers'
  | 'canManageProjects'
  | 'canReviewRequests'
  | 'canGrantTrialAccess'
  | 'canEditPermissions';

type TeamConsoleTabId =
  | 'overview'
  | 'usage'
  | 'reports'
  | 'members'
  | 'projects'
  | 'requests'
  | 'trials'
  | 'permissions'
  | 'security'
  | 'web';

interface TeamConsoleWorkspaceProps {
  viewer: AuthViewerState;
  supportEmail: string;
  accessToken?: string | null;
  onBack(): void;
  onSignOut(): void;
}

interface TeamConsoleTabDefinition {
  id: TeamConsoleTabId;
  label: string;
  description: string;
  capability?: ConsoleCapability;
  icon: typeof LayoutDashboard;
}

const CONSOLE_TABS: TeamConsoleTabDefinition[] = [
  {
    id: 'overview',
    label: 'Overview',
    description: 'Surface status, accessible tools, and access posture.',
    icon: LayoutDashboard,
  },
  {
    id: 'usage',
    label: 'Usage & cost',
    description: 'Jobs, tokens, estimated spend, and tier quotas for every project.',
    icon: Gauge,
  },
  {
    id: 'reports',
    label: 'Operations',
    description: 'Live pipeline operations: projects, jobs, events, errors, and audit reports.',
    icon: FileText,
  },
  {
    id: 'members',
    label: 'Members',
    description: 'Whitelist lanes, operator controls, and member tiers.',
    capability: 'canManageMembers',
    icon: Users,
  },
  {
    id: 'projects',
    label: 'Projects',
    description: 'Directory curation, publishing controls, and project metadata.',
    capability: 'canManageProjects',
    icon: BriefcaseBusiness,
  },
  {
    id: 'requests',
    label: 'Requests',
    description: 'Access reviews, inbound requests, and operator follow-up.',
    capability: 'canReviewRequests',
    icon: Inbox,
  },
  {
    id: 'trials',
    label: 'Trials',
    description: 'Promotional previews and 24-hour whitelist trial handling.',
    capability: 'canGrantTrialAccess',
    icon: Megaphone,
  },
  {
    id: 'permissions',
    label: 'Permissions',
    description: 'Super-admin checklist and console tool exposure.',
    capability: 'canEditPermissions',
    icon: SlidersHorizontal,
  },
  {
    id: 'security',
    label: 'Security',
    description: 'Credential flow, recovery, and account protection posture.',
    icon: LockKeyhole,
  },
  {
    id: 'web',
    label: 'Web Exposure',
    description: 'Public host visibility, certificate posture, and exposed routes.',
    icon: Globe2,
  },
];

function formatBooleanLabel(value: boolean) {
  return value ? 'Enabled' : 'Hidden';
}

export function TeamConsoleWorkspace({
  viewer,
  supportEmail,
  accessToken = null,
  onBack,
  onSignOut,
}: TeamConsoleWorkspaceProps) {
  const availableTabs = useMemo(
    () =>
      CONSOLE_TABS.filter((tab) => !tab.capability || viewer[tab.capability]),
    [viewer],
  );
  const [activeTab, setActiveTab] = useState<TeamConsoleTabId>(availableTabs[0]?.id ?? 'overview');

  // Render-time correction: reset tab when viewer permissions change.
  if (!availableTabs.some((tab) => tab.id === activeTab)) {
    setActiveTab(availableTabs[0]?.id ?? 'overview');
  }

  const hostname = typeof window !== 'undefined' ? window.location.host : 'app.morpheuswire.io';
  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://app.morpheuswire.io';
  const certificateStatus = hostname === 'app.morpheuswire.io' ? 'Issued and active' : 'Preview host or pending DNS cutover';
  const currentTab = availableTabs.find((tab) => tab.id === activeTab) ?? availableTabs[0];
  const permissionRows = permissionCatalog.map((permission) => ({
    ...permission,
    enabled: viewer.permissions.includes(permission.id),
  }));

  return (
    <section className="team-console-shell">
      <aside className="team-console-sidebar">
        <div className="team-console-sidebar-top">
          <div className="team-console-brand">
            <div className="team-console-brand-mark">MW</div>
            <div>
              <p className="team-console-eyebrow">Team console</p>
              <h1>Morpheus Wire</h1>
            </div>
          </div>
          <button className="team-console-back" type="button" onClick={onBack}>
            <ArrowLeft size={16} />
            Back to studio
          </button>
        </div>

        <nav className="team-console-nav">
          {availableTabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                className={`team-console-nav-item ${isActive ? 'is-active' : ''}`.trim()}
                type="button"
                onClick={() => setActiveTab(tab.id)}
              >
                <Icon size={16} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="team-console-sidebar-footer">
          <div className="team-console-role-card">
            <p className="team-console-eyebrow">Viewer role</p>
            <strong>{formatRoleLabel(viewer.role)}</strong>
            <span>{viewer.email}</span>
          </div>
          <button className="team-console-signout" type="button" onClick={onSignOut}>
            <LogOut size={16} />
            Sign out
          </button>
        </div>
      </aside>

      <div className="team-console-main">
        <header className="team-console-header">
          <div>
            <p className="team-console-eyebrow">Admin workspace</p>
            <h2>{currentTab?.label ?? 'Overview'}</h2>
            <p>{currentTab?.description}</p>
          </div>
          <div className="team-console-header-actions">
            <div className="team-console-search">
              <Search size={16} />
              <span>Console search</span>
            </div>
            <div className="team-console-pill">
              <ShieldCheck size={14} />
              {viewer.isSuperAdmin ? 'Super admin session' : 'Admin-controlled session'}
            </div>
          </div>
        </header>

        <main className="team-console-content">
          {activeTab === 'overview' ? (
            <>
              <div className="team-console-card-grid">
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Access model</p>
                  <h3>Email and password</h3>
                  <p>
                    Approved operators now use a standard credential flow with forgot-password recovery instead
                    of passwordless magic links.
                  </p>
                </article>
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Whitelist posture</p>
                  <h3>{viewer.allowed ? 'Approved member' : 'Invite only'}</h3>
                  <p>
                    The whitelist still gates access before the console or studio loads. Unregistered visitors
                    continue into the invitation walkthrough.
                  </p>
                </article>
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Web surface</p>
                  <h3>{hostname}</h3>
                  <p>
                    Public edge traffic lands on {origin}. Team console tools stay hidden unless the matching
                    permission booleans are true.
                  </p>
                </article>
              </div>

              <section className="team-console-card">
                <div className="team-console-section-heading">
                  <div>
                    <p className="team-console-eyebrow">Available tools</p>
                    <h3>Console sections unlocked for this session</h3>
                  </div>
                </div>
                <div className="team-console-capability-grid">
                  {availableTabs.map((tab) => (
                    <div className="team-console-capability" key={tab.id}>
                      <strong>{tab.label}</strong>
                      <span>{tab.description}</span>
                    </div>
                  ))}
                </div>
              </section>
            </>
          ) : null}

          {activeTab === 'usage' ? <UsageHub accessToken={accessToken} /> : null}

          {activeTab === 'reports' ? <OperationsHub accessToken={accessToken} /> : null}

          {activeTab === 'members' ? (
            <div className="team-console-card-grid">
              <article className="team-console-card">
                <p className="team-console-eyebrow">Member controls</p>
                <h3>Whitelist lanes</h3>
                <ul className="team-console-list">
                  <li>Approve or refresh member access by email.</li>
                  <li>Route operator tiers through front-house permissions.</li>
                  <li>Keep beta, basic, premium, and trial lanes distinct.</li>
                </ul>
              </article>
              <article className="team-console-card">
                <p className="team-console-eyebrow">Operator notes</p>
                <h3>Admin workflow</h3>
                <ul className="team-console-list">
                  <li>Use member grants for internal teams and demo operators.</li>
                  <li>Keep expired trial paths separate from permanent member access.</li>
                  <li>Expose the permission checklist only to super admins.</li>
                </ul>
              </article>
            </div>
          ) : null}

          {activeTab === 'projects' ? (
            <div className="team-console-card-grid">
              <article className="team-console-card">
                <p className="team-console-eyebrow">Project curation</p>
                <h3>Directory controls</h3>
                <ul className="team-console-list">
                  <li>Manage project card ordering, copy, and cover discipline.</li>
                  <li>Keep public-facing directory summaries consistent with current studio state.</li>
                  <li>Separate project metadata operations from creative workspace execution.</li>
                </ul>
              </article>
              <article className="team-console-card">
                <p className="team-console-eyebrow">Publishing posture</p>
                <h3>Static admin shell</h3>
                <ul className="team-console-list">
                  <li>This console surface is intentionally static and safe to expose internally on web.</li>
                  <li>Operational project actions stay permission-gated by backend capability booleans.</li>
                  <li>Google-admin-style layout keeps curation tasks distinct from production work.</li>
                </ul>
              </article>
            </div>
          ) : null}

          {activeTab === 'requests' ? (
            <div className="team-console-card-grid">
              <article className="team-console-card">
                <p className="team-console-eyebrow">Review queue</p>
                <h3>Inbound requests</h3>
                <ul className="team-console-list">
                  <li>Access requests, beta interest, and contact follow-up can live in one review lane.</li>
                  <li>Surface only to viewers with request-review capability.</li>
                  <li>Keep approvals separate from direct role-edit tools.</li>
                </ul>
              </article>
              <article className="team-console-card">
                <p className="team-console-eyebrow">Exposure notes</p>
                <h3>Operator handoff</h3>
                <ul className="team-console-list">
                  <li>Public visitors should never see this queue.</li>
                  <li>Support escalation remains routed through {supportEmail}.</li>
                  <li>Invite-only traffic should resolve through the static invitation page instead.</li>
                </ul>
              </article>
            </div>
          ) : null}

          {activeTab === 'trials' ? (
            <div className="team-console-card-grid">
              <article className="team-console-card">
                <p className="team-console-eyebrow">Promotional access</p>
                <h3>Trial lane</h3>
                <ul className="team-console-list">
                  <li>Use this lane for time-boxed demos and external previews.</li>
                  <li>Keep trial access capped and separate from member tiers.</li>
                  <li>Advertising trial permission should not imply broader admin control.</li>
                </ul>
              </article>
              <article className="team-console-card">
                <p className="team-console-eyebrow">Guardrails</p>
                <h3>Expiration discipline</h3>
                <ul className="team-console-list">
                  <li>Expired trial users should fall back to locked or invitation-only handling.</li>
                  <li>Permanent access should always use the member or admin lanes instead.</li>
                  <li>Keep every trial traceable to a responsible operator note.</li>
                </ul>
              </article>
            </div>
          ) : null}

          {activeTab === 'permissions' ? (
            <section className="team-console-card">
              <div className="team-console-section-heading">
                <div>
                  <p className="team-console-eyebrow">Super admin checklist</p>
                  <h3>Permission booleans mapped into console exposure</h3>
                </div>
              </div>
              <div className="team-console-permission-table">
                {permissionRows.map((permission) => (
                  <div className="team-console-permission-row" key={permission.id}>
                    <div>
                      <strong>{permission.label}</strong>
                      <span>{permission.description}</span>
                    </div>
                    <div className={`team-console-badge ${permission.enabled ? 'is-enabled' : 'is-disabled'}`.trim()}>
                      {formatBooleanLabel(permission.enabled)}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {activeTab === 'security' ? (
            <div className="team-console-card-grid">
              <article className="team-console-card">
                <p className="team-console-eyebrow">Authentication</p>
                <h3>Email + password flow</h3>
                <ul className="team-console-list">
                  <li>Magic-link sign-in is removed from the approved-member path.</li>
                  <li>Forgot-password recovery sends users into a dedicated password-reset state.</li>
                  <li>Whitelist checks still happen before an account can reach the studio.</li>
                </ul>
              </article>
              <article className="team-console-card">
                <p className="team-console-eyebrow">Account protection</p>
                <h3>Credential guardrails</h3>
                <ul className="team-console-list">
                  <li>Failed password attempts now trigger a temporary client-side lockout window.</li>
                  <li>Password creation and reset enforce a stronger composition policy.</li>
                  <li>Auth error copy stays generic to avoid unnecessary account exposure.</li>
                </ul>
              </article>
            </div>
          ) : null}

          {activeTab === 'web' ? (
            <>
              <div className="team-console-card-grid">
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Public host</p>
                  <h3>{hostname}</h3>
                  <p>Current certificate posture: {certificateStatus}.</p>
                </article>
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Support contact</p>
                  <h3>{supportEmail}</h3>
                  <p>Expose this address on invite-only and recovery surfaces, not on secured admin tools.</p>
                </article>
              </div>

              <section className="team-console-card">
                <div className="team-console-section-heading">
                  <div>
                    <p className="team-console-eyebrow">Surface matrix</p>
                    <h3>Web exposure by route type</h3>
                  </div>
                </div>
                <div className="team-console-permission-table">
                  {[
                    ['Login portal', 'Public', 'Visible to all visitors before whitelist resolution.'],
                    ['Invitation page', 'Public', 'Static five-step walkthrough for unregistered traffic.'],
                    ['Studio workspace', 'Protected', 'Visible only to authenticated and approved members.'],
                    ['Team console', 'Protected', 'Visible only to viewers with admin capability booleans.'],
                  ].map(([label, exposure, detail]) => (
                    <div className="team-console-permission-row" key={label}>
                      <div>
                        <strong>{label}</strong>
                        <span>{detail}</span>
                      </div>
                      <div className={`team-console-badge ${exposure === 'Public' ? 'is-public' : 'is-enabled'}`.trim()}>
                        {exposure}
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </>
          ) : null}
        </main>
      </div>
    </section>
  );
}
