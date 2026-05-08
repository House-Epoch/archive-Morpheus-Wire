import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  BriefcaseBusiness,
  CheckCircle,
  Clock,
  FileText,
  Gauge,
  Globe2,
  Heart,
  Inbox,
  LayoutDashboard,
  LockKeyhole,
  LogOut,
  Megaphone,
  Newspaper,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  XCircle,
} from 'lucide-react';
import { formatRoleLabel, permissionCatalog } from '../lib/permissions';
import type { AuthViewerState } from '../types/auth';
import { UsageHub } from './team-console/UsageHub';
import { OperationsHub } from './team-console/OperationsHub';
import { MembersHub } from './team-console/MembersHub';
import { ProjectsHub } from './team-console/ProjectsHub';
import { RequestsHub } from './team-console/RequestsHub';
import { TrialsHub } from './team-console/TrialsHub';
import { SystemHealthHub } from './team-console/SystemHealthHub';
import { ObservabilityHub } from './team-console/ObservabilityHub';
import { NewsMoreHub } from './team-console/NewsMoreHub';
import {
  fetchOperationsSnapshot,
  fetchErrorReport,
  listTeams,
  type OperationsSnapshot,
} from '../lib/teamConsoleApi';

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
  | 'health'
  | 'members'
  | 'projects'
  | 'news_more'
  | 'requests'
  | 'trials'
  | 'permissions'
  | 'security'
  | 'web'
  | 'observability';

interface TeamConsoleWorkspaceProps {
  viewer: AuthViewerState;
  supportEmail: string;
  accessToken?: string | null;
  onBack(): void;
  onOpenLanding(): void;
  onSignOut(): void;
}

interface TeamConsoleTabDefinition {
  id: TeamConsoleTabId;
  label: string;
  description: string;
  capability?: ConsoleCapability;
  adminOnly?: boolean;
  superAdminOnly?: boolean;
  icon: typeof LayoutDashboard;
}

// Team Console is the morpheuswire.io operator dashboard for super_admin,
// admin, and promoter roles. Tab copy reads as platform-level operations
// (the website itself), not as per-customer-team telemetry.
const CONSOLE_TABS: TeamConsoleTabDefinition[] = [
  {
    id: 'overview',
    label: 'Overview',
    description: 'Operator status, accessible tools, and platform posture.',
    icon: LayoutDashboard,
  },
  {
    id: 'usage',
    label: 'Usage & cost',
    description: 'Per-model spend, Railway compute, and the morpheuswire.io operating bill.',
    adminOnly: true,
    icon: Gauge,
  },
  {
    id: 'reports',
    label: 'Operations',
    description: 'Live platform pipeline: projects in flight, worker jobs, events, and errors.',
    adminOnly: true,
    icon: FileText,
  },
  {
    id: 'health',
    label: 'System Health',
    description: 'Service health, circuit breakers, traffic, and worker observability across the site.',
    capability: 'canManageMembers',
    adminOnly: true,
    icon: Heart,
  },
  {
    id: 'members',
    label: 'Members',
    description: 'Whitelist member tiers and role grants. Admins handle member tiers; super admins handle staff roles.',
    capability: 'canManageMembers',
    adminOnly: true,
    icon: Users,
  },
  {
    id: 'projects',
    label: 'Projects',
    description: 'Every project on the platform — directory curation, publishing controls, and metadata.',
    capability: 'canManageProjects',
    adminOnly: true,
    icon: BriefcaseBusiness,
  },
  {
    id: 'news_more',
    label: 'News & More',
    description: 'Publish release notes, rich graphics, and live HTML/CSS update blocks.',
    capability: 'canManageProjects',
    adminOnly: true,
    icon: Newspaper,
  },
  {
    id: 'requests',
    label: 'Requests',
    description: 'Inbound access requests across the platform — review, approve, follow up.',
    capability: 'canReviewRequests',
    adminOnly: true,
    icon: Inbox,
  },
  {
    id: 'trials',
    label: 'Trials',
    description: 'Special trial invite creation for time-boxed one-time preview links.',
    capability: 'canGrantTrialAccess',
    icon: Megaphone,
  },
  {
    id: 'permissions',
    label: 'Permissions',
    description: 'Internal role checklist and console exposure across super_admin / admin / promoter.',
    adminOnly: true,
    icon: SlidersHorizontal,
  },
  {
    id: 'security',
    label: 'Security',
    description: 'Credential flow, recovery, and account protection posture for the operating org.',
    adminOnly: true,
    icon: LockKeyhole,
  },
  {
    id: 'web',
    label: 'Web Exposure',
    description: 'Public host visibility, certificate posture, and exposed routes for app.morpheuswire.io.',
    adminOnly: true,
    icon: Globe2,
  },
  {
    id: 'observability',
    label: 'Observability',
    description: 'Deep platform observability: health scoring, log explorer, anomaly detection, cost insights, and client error capture.',
    adminOnly: true,
    icon: Activity,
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
  onOpenLanding,
  onSignOut,
}: TeamConsoleWorkspaceProps) {
  const canViewSiteMetrics = viewer.isAdmin || viewer.isSuperAdmin;
  const availableTabs = useMemo(
    () =>
      CONSOLE_TABS.filter((tab) => {
        if (tab.superAdminOnly && !viewer.isSuperAdmin) {
          return false;
        }
        if (tab.adminOnly && !canViewSiteMetrics) {
          return false;
        }
        return !tab.capability || viewer[tab.capability];
      }),
    [canViewSiteMetrics, viewer],
  );
  const [activeTab, setActiveTab] = useState<TeamConsoleTabId>(availableTabs[0]?.id ?? 'overview');
  const [overviewSnapshot, setOverviewSnapshot] = useState<OperationsSnapshot | null>(null);
  const [overviewOpenErrors, setOverviewOpenErrors] = useState<number | null>(null);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  // Render-time correction: reset tab when viewer permissions change.
  if (!availableTabs.some((tab) => tab.id === activeTab)) {
    setActiveTab(availableTabs[0]?.id ?? 'overview');
  }

  // Pull a single live snapshot for the overview card. We don't poll here —
  // the dedicated Operations and Health hubs do that. This card just shows a
  // current count so the operator sees the platform pulse on entry.
  useEffect(() => {
    if (activeTab !== 'overview' || !accessToken || !canViewSiteMetrics) return;
    let cancelled = false;
    (async () => {
      try {
        const teams = await listTeams({ accessToken });
        const teamId = teams[0]?.id;
        if (!teamId || cancelled) return;
        const [snap, errReport] = await Promise.all([
          fetchOperationsSnapshot(teamId, { accessToken, limitJobs: 50, limitEvents: 100 }),
          fetchErrorReport(teamId, { accessToken, hours: 24, limit: 100, unresolvedOnly: true }),
        ]);
        if (cancelled) return;
        setOverviewSnapshot(snap.snapshot);
        setOverviewOpenErrors(errReport.open_errors ?? errReport.recent_errors.length);
        setOverviewError(null);
      } catch (err) {
        if (!cancelled) {
          setOverviewError(err instanceof Error ? err.message : 'Failed to load overview snapshot');
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeTab, accessToken, canViewSiteMetrics]);

  const hostname = typeof window !== 'undefined' ? window.location.host : 'app.morpheuswire.io';
  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://app.morpheuswire.io';
  const certificateStatus = hostname === 'app.morpheuswire.io' ? 'Issued and active' : 'Preview host or pending DNS cutover';
  const currentTab = availableTabs.find((tab) => tab.id === activeTab) ?? availableTabs[0];
  const permissionRows = permissionCatalog.map((permission) => ({
    ...permission,
    enabled: viewer.permissions.includes(permission.id),
  }));
  const isPromoterMode = viewer.role === 'promoter' && !canViewSiteMetrics;
  const sessionLabel = viewer.isSuperAdmin
    ? 'Super admin session'
    : canViewSiteMetrics
      ? 'Admin metrics session'
      : 'Promoter invite session';
  const roleAccessRows = [
    {
      role: 'Member tiers',
      console: 'No console',
      access: 'News & More updates, studio access when whitelisted.',
    },
    {
      role: 'Promoter',
      console: 'Trials only',
      access: 'Create special trial invite links. No metrics, projects, requests, members, or analytics.',
    },
    {
      role: 'Admin',
      console: 'Ops + members',
      access: 'Full site analytics, project activity, errors, requests, member roles, and whitelist permissions.',
    },
    {
      role: 'Super admin',
      console: 'Full control',
      access: 'Everything admins see, plus promoter/admin/super-admin assignment and elevated permission edits.',
    },
  ];
  const overviewSummary = overviewSnapshot?.summary;
  const overviewProjectCount = overviewSnapshot?.projects.length ?? 0;
  const overviewActiveJobs = overviewSummary?.active_jobs ?? 0;
  const overviewQueuedJobs = overviewSummary?.queued_jobs ?? 0;
  const overviewErrorJobs = overviewSummary?.error_jobs ?? 0;
  const overviewOpenErrorCount = overviewOpenErrors ?? 0;

  return (
    <section className="team-console-shell">
      <aside className="team-console-sidebar">
        <div className="team-console-sidebar-top">
          <button
            className="team-console-brand team-console-brand-button"
            type="button"
            onClick={onOpenLanding}
            aria-label="Open Morpheus Wire Access Portal"
          >
            <div className="team-console-brand-mark">MW</div>
            <div>
              <p className="team-console-eyebrow">Team console</p>
              <h1>Morpheus Wire</h1>
            </div>
          </button>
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
        <div className="team-console-internal-banner">
          <strong>Internal operations only</strong>
          <span>
            This console is for Morpheus Wire staff workflows. Member, beta, premium, basic, and trial
            users receive News & More updates from the studio, not Team Console access.
          </span>
        </div>

        <header className="team-console-header">
          <div>
            <p className="team-console-eyebrow">{isPromoterMode ? 'Promoter lane' : 'Admin workspace'}</p>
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
              {sessionLabel}
            </div>
          </div>
        </header>

        <main className="team-console-content">
          {activeTab === 'overview' ? (
            <>
              <div className="team-console-card-grid">
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Access boundary</p>
                  <h3>{isPromoterMode ? 'Trial invite console' : 'Internal operations console'}</h3>
                  <p>
                    {isPromoterMode
                      ? 'Promoter sessions expose only the trial invite lane. Analytics, project activity, requests, members, and site metrics stay hidden.'
                      : 'Admins and super admins use this workspace for full website operations, all user project activity, and live platform metrics.'}
                  </p>
                </article>
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Live platform pulse</p>
                  <h3>
                    {canViewSiteMetrics
                      ? overviewSnapshot
                        ? `${overviewProjectCount} projects · ${overviewActiveJobs} active`
                        : 'Loading…'
                      : 'Hidden for promoter sessions'}
                  </h3>
                  {canViewSiteMetrics && overviewSnapshot && (
                    <p style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                      <span className="team-console-pill" style={{ background: 'rgba(14,165,233,0.12)', color: '#0369a1' }}>
                        <Activity size={12} /> Active {overviewActiveJobs}
                      </span>
                      <span className="team-console-pill" style={{ background: 'rgba(100,116,139,0.12)', color: '#334155' }}>
                        <Clock size={12} /> Queued {overviewQueuedJobs}
                      </span>
                      <span className="team-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#b91c1c' }}>
                        <XCircle size={12} /> Error jobs {overviewErrorJobs}
                      </span>
                      <span className="team-console-pill" style={{ background: 'rgba(245,158,11,0.14)', color: '#92400e' }}>
                        <AlertTriangle size={12} /> Open errors {overviewOpenErrorCount}
                      </span>
                    </p>
                  )}
                  {overviewError && canViewSiteMetrics && (
                    <p style={{ color: '#b91c1c', fontSize: 12 }}>{overviewError}</p>
                  )}
                </article>
                <article className="team-console-card">
                  <p className="team-console-eyebrow">Current host</p>
                  <h3>{hostname}</h3>
                  <p>
                    Public edge traffic lands on {origin}. Team Console tools stay hidden unless the matching
                    role and permission booleans are true on both client and API routes.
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

              <section className="team-console-card">
                <div className="team-console-section-heading">
                  <div>
                    <p className="team-console-eyebrow">Role visibility</p>
                    <h3>Internal permission ladder</h3>
                  </div>
                </div>
                <div className="team-console-permission-table">
                  {roleAccessRows.map((row) => (
                    <div className="team-console-permission-row" key={row.role}>
                      <div>
                        <strong>{row.role}</strong>
                        <span>{row.access}</span>
                      </div>
                      <div className="team-console-badge is-enabled">{row.console}</div>
                    </div>
                  ))}
                </div>
              </section>

              {!isPromoterMode ? (
                <section className="team-console-card">
                  <div className="team-console-section-heading">
                    <div>
                      <p className="team-console-eyebrow">Operational coverage</p>
                      <h3>Live reporting surfaces</h3>
                    </div>
                    <span className="team-console-badge is-enabled">
                      {overviewSnapshot ? 'Live' : 'Loading'}
                    </span>
                  </div>
                  <div className="team-console-permission-table">
                    <div className="team-console-permission-row">
                      <div>
                        <strong>All user projects</strong>
                        <span>
                          {overviewSnapshot
                            ? `${overviewProjectCount} projects across the platform · open the Operations tab for the full list.`
                            : 'Loading project roster…'}
                        </span>
                      </div>
                      <div className="team-console-badge is-enabled">{overviewProjectCount}</div>
                    </div>
                    <div className="team-console-permission-row">
                      <div>
                        <strong>Pipeline jobs</strong>
                        <span>
                          {overviewSnapshot
                            ? `${overviewActiveJobs} running · ${overviewQueuedJobs} queued · ${overviewErrorJobs} in error.`
                            : 'Loading job stats…'}
                        </span>
                      </div>
                      <div className="team-console-badge is-enabled">
                        {overviewActiveJobs + overviewQueuedJobs}
                      </div>
                    </div>
                    <div className="team-console-permission-row">
                      <div>
                        <strong>Open errors (24h)</strong>
                        <span>
                          {overviewOpenErrors == null
                            ? 'Loading error report…'
                            : overviewOpenErrorCount === 0
                              ? 'No unresolved errors. Compress + dedup is on for warning+ events.'
                              : `${overviewOpenErrorCount} unresolved · use Operations → Errors to mark resolved or reopen.`}
                        </span>
                      </div>
                      <div
                        className="team-console-badge is-enabled"
                        style={overviewOpenErrorCount > 0 ? { background: 'rgba(239,68,68,0.12)', color: '#b91c1c' } : undefined}
                      >
                        {overviewOpenErrorCount === 0 ? <CheckCircle size={12} /> : overviewOpenErrorCount}
                      </div>
                    </div>
                  </div>
                </section>
              ) : null}
            </>
          ) : null}

          {activeTab === 'usage' ? <UsageHub accessToken={accessToken} /> : null}

          {activeTab === 'reports' ? <OperationsHub accessToken={accessToken} /> : null}

          {activeTab === 'health' ? (
            <SystemHealthHub accessToken={accessToken} />
          ) : null}

          {activeTab === 'members' ? (
            <MembersHub accessToken={accessToken} isSuperAdmin={viewer.isSuperAdmin} />
          ) : null}

          {activeTab === 'projects' ? (
            <ProjectsHub accessToken={accessToken} isSuperAdmin={viewer.isSuperAdmin} />
          ) : null}

          {activeTab === 'news_more' ? (
            <NewsMoreHub accessToken={accessToken} />
          ) : null}

          {activeTab === 'requests' ? (
            <RequestsHub accessToken={accessToken} />
          ) : null}

          {activeTab === 'observability' ? (
            <ObservabilityHub accessToken={accessToken} />
          ) : null}

          {activeTab === 'trials' ? (
            <TrialsHub accessToken={accessToken} canReviewTrials={canViewSiteMetrics} />
          ) : null}

          {activeTab === 'permissions' ? (
            <section className="team-console-card">
              <div className="team-console-section-heading">
                <div>
                  <p className="team-console-eyebrow">Permission checklist</p>
                  <h3>Booleans mapped into internal console exposure</h3>
                </div>
                <span className={`team-console-badge ${viewer.canEditPermissions ? 'is-enabled' : 'is-disabled'}`.trim()}>
                  {viewer.canEditPermissions ? 'Editable by role' : 'Read only'}
                </span>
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
