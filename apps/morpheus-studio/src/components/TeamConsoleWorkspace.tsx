import { useMemo, useState } from 'react';
import {
  ArrowLeft,
  BriefcaseBusiness,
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
import { NewsMoreHub } from './team-console/NewsMoreHub';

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
  | 'web';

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
    icon: Gauge,
  },
  {
    id: 'reports',
    label: 'Operations',
    description: 'Live platform pipeline: projects in flight, worker jobs, events, and errors.',
    icon: FileText,
  },
  {
    id: 'health',
    label: 'System Health',
    description: 'Service health, circuit breakers, traffic, and worker observability across the site.',
    capability: 'canManageMembers',
    icon: Heart,
  },
  {
    id: 'members',
    label: 'Members',
    description: 'Whitelisted accounts and role grants — super_admin · admin · promoter · premium · basic · member · beta_user · trial.',
    capability: 'canManageMembers',
    icon: Users,
  },
  {
    id: 'projects',
    label: 'Projects',
    description: 'Every project on the platform — directory curation, publishing controls, and metadata.',
    capability: 'canManageProjects',
    icon: BriefcaseBusiness,
  },
  {
    id: 'news_more',
    label: 'News & More',
    description: 'Publish release notes, rich graphics, and live HTML/CSS update blocks.',
    capability: 'canManageProjects',
    icon: Newspaper,
  },
  {
    id: 'requests',
    label: 'Requests',
    description: 'Inbound access requests across the platform — review, approve, follow up.',
    capability: 'canReviewRequests',
    icon: Inbox,
  },
  {
    id: 'trials',
    label: 'Trials',
    description: 'Time-boxed trial grants and promoter-issued previews.',
    capability: 'canGrantTrialAccess',
    icon: Megaphone,
  },
  {
    id: 'permissions',
    label: 'Permissions',
    description: 'Operator role checklist and console tool exposure across super_admin / admin / promoter.',
    capability: 'canEditPermissions',
    icon: SlidersHorizontal,
  },
  {
    id: 'security',
    label: 'Security',
    description: 'Credential flow, recovery, and account protection posture for the operating org.',
    icon: LockKeyhole,
  },
  {
    id: 'web',
    label: 'Web Exposure',
    description: 'Public host visibility, certificate posture, and exposed routes for app.morpheuswire.io.',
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
  onOpenLanding,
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

          {activeTab === 'trials' ? (
            <TrialsHub accessToken={accessToken} />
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
