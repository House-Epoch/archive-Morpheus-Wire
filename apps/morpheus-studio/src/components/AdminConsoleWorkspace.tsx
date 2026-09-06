import { useEffect, useMemo, useState } from 'react';
import type { SupabaseClient } from '@supabase/supabase-js';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  BriefcaseBusiness,
  ChevronDown,
  DollarSign,
  LayoutDashboard,
  LogOut,
  Newspaper,
  ShieldCheck,
  Users,
} from 'lucide-react';
import type { AuthViewerState } from '../types/auth';
import { OverviewHub } from './admin-console/OverviewHub';
import { ProjectsSection } from './admin-console/ProjectsSection';
import { LiveOpsHub } from './admin-console/LiveOpsHub';
import { ObservabilityHub } from './admin-console/ObservabilityHub';
import { UsersWalletsHub } from './admin-console/UsersWalletsHub';
import { FinanceHub } from './admin-console/FinanceHub';
import { ContentHub } from './admin-console/ContentHub';
import { listTeams } from '../lib/adminConsoleApi';

// Admin console redesign: 15 tabs -> 7 sections (plan §2).
type ConsoleTabId =
  | 'overview'
  | 'pipeline'
  | 'health_it'
  | 'costs_finance'
  | 'users_access'
  | 'analytics'
  | 'administration';

interface ConsoleTabDef {
  id: ConsoleTabId;
  label: string;
  icon: typeof Activity;
  /** Restrict to admin / super-admin viewers (hidden from promoter sessions). */
  adminOnly?: boolean;
}

interface ConsoleGroupDef {
  id: 'operate' | 'business' | 'content';
  label: string;
  tabs: ConsoleTabDef[];
}

const GROUPS: ConsoleGroupDef[] = [
  {
    id: 'operate',
    label: 'Operate',
    tabs: [
      { id: 'overview', label: 'Overview', icon: LayoutDashboard },
      { id: 'pipeline', label: 'Pipeline', icon: BriefcaseBusiness },
      { id: 'health_it', label: 'Health & IT', icon: Activity },
    ],
  },
  {
    id: 'business',
    label: 'Manage',
    tabs: [
      { id: 'costs_finance', label: 'Costs & Finance', icon: DollarSign },
      { id: 'users_access', label: 'Users & Access', icon: Users },
      { id: 'analytics', label: 'Analytics', icon: AlertTriangle },
    ],
  },
  {
    id: 'content',
    label: 'Govern',
    tabs: [
      { id: 'administration', label: 'Administration', icon: Newspaper },
    ],
  },
];

const ALL_TABS: ConsoleTabDef[] = GROUPS.flatMap((group) => group.tabs);

const GROUP_COLLAPSE_KEY = 'morpheus.admin.collapsed-groups.v2';

function loadCollapsedGroups(): Set<ConsoleGroupDef['id']> {
  if (typeof window === 'undefined') return new Set();
  try {
    const raw = window.localStorage.getItem(GROUP_COLLAPSE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return new Set();
    return new Set(parsed.filter((value): value is ConsoleGroupDef['id'] =>
      typeof value === 'string' && GROUPS.some((group) => group.id === value),
    ));
  } catch {
    return new Set();
  }
}

function persistCollapsedGroups(collapsed: Set<ConsoleGroupDef['id']>): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(GROUP_COLLAPSE_KEY, JSON.stringify([...collapsed]));
  } catch {
    // best-effort
  }
}

interface AdminConsoleWorkspaceProps {
  viewer: AuthViewerState;
  supportEmail: string;
  accessToken?: string | null;
  supabaseClient?: SupabaseClient | null;
  onBack(): void;
  onOpenLanding(): void;
  onSignOut(): void;
}

export function AdminConsoleWorkspace({
  viewer,
  supportEmail,
  accessToken = null,
  supabaseClient = null,
  onBack,
  onOpenLanding,
  onSignOut,
}: AdminConsoleWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<ConsoleTabId>('overview');
  const [teamResult, setTeamResult] = useState<{
    token: string; id: string | null; error: string | null;
  } | null>(null);
  const teamLoading = Boolean(accessToken) && teamResult?.token !== accessToken;
  const teamId = teamResult?.token === accessToken ? teamResult.id : null;
  const teamError = teamResult?.token === accessToken ? teamResult.error : null;
  const [collapsedGroups, setCollapsedGroups] = useState<Set<ConsoleGroupDef['id']>>(() =>
    loadCollapsedGroups(),
  );

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    listTeams({ accessToken })
      .then((teams) => {
        if (!cancelled) setTeamResult({ token: accessToken, id: teams[0]?.id ?? null, error: null });
      })
      .catch((err) => {
        if (!cancelled) setTeamResult({ token: accessToken, id: null,
          error: err instanceof Error ? err.message : 'Failed to load team' });
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken]);

  const canSeeAdminOnly = viewer.isSuperAdmin || viewer.isAdmin;
  const visibleGroups = useMemo(
    () =>
      GROUPS.map((group) => ({
        ...group,
        tabs: group.tabs.filter((tab) => !tab.adminOnly || canSeeAdminOnly),
      })).filter((group) => group.tabs.length > 0),
    [canSeeAdminOnly],
  );
  const visibleTabs = useMemo(() => visibleGroups.flatMap((group) => group.tabs), [visibleGroups]);
  const currentTab = useMemo(
    () => visibleTabs.find((tab) => tab.id === activeTab) ?? visibleTabs[0] ?? ALL_TABS[0],
    [activeTab, visibleTabs],
  );

  const toggleGroup = (groupId: ConsoleGroupDef['id']) => {
    setCollapsedGroups((current) => {
      const next = new Set(current);
      if (next.has(groupId)) {
        next.delete(groupId);
      } else {
        next.add(groupId);
      }
      persistCollapsedGroups(next);
      return next;
    });
  };

  return (
    <section className="admin-console-shell">
      <aside className="admin-console-sidebar">
        <div className="admin-console-sidebar-top">
          <button
            className="admin-console-brand admin-console-brand-button"
            type="button"
            onClick={onOpenLanding}
            aria-label="Open Morpheus Wire landing page"
          >
            <div className="admin-console-brand-mark">MW</div>
            <div>
              <p className="admin-console-eyebrow">Admin console</p>
              <h1>Morpheus Wire</h1>
            </div>
          </button>
          <button className="admin-console-back" type="button" onClick={onBack}>
            <ArrowLeft size={16} />
            Back to studio
          </button>
        </div>

        <nav className="admin-console-nav" aria-label="Admin console sections">
          {visibleGroups.map((group) => {
            const isCollapsed = collapsedGroups.has(group.id);
            const hasActive = group.tabs.some((tab) => tab.id === activeTab);
            return (
              <div
                key={group.id}
                className={`admin-console-nav-group ${isCollapsed && !hasActive ? 'is-collapsed' : ''}`.trim()}
              >
                <button
                  type="button"
                  className="admin-console-nav-group-header"
                  onClick={() => toggleGroup(group.id)}
                  aria-expanded={!isCollapsed || hasActive}
                >
                  <span>{group.label}</span>
                  <ChevronDown size={14} className="admin-console-nav-group-chevron" />
                </button>
                {(!isCollapsed || hasActive) ? (
                  <div className="admin-console-nav-group-items">
                    {group.tabs.map((tab) => {
                      const Icon = tab.icon;
                      const isActive = tab.id === activeTab;
                      return (
                        <button
                          key={tab.id}
                          className={`admin-console-nav-item ${isActive ? 'is-active' : ''}`.trim()}
                          type="button"
                          onClick={() => setActiveTab(tab.id)}
                        >
                          <Icon size={16} />
                          <span>{tab.label}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : null}
              </div>
            );
          })}
        </nav>

        <div className="admin-console-sidebar-footer">
          <div className="admin-console-role-card">
            <p className="admin-console-eyebrow">Viewer role</p>
            <strong>{viewer.role}</strong>
            <span>{viewer.email}</span>
          </div>
          <button className="admin-console-signout" type="button" onClick={onSignOut}>
            <LogOut size={16} />
            Sign out
          </button>
        </div>
      </aside>

      <div className="admin-console-main">
        <header className="admin-console-header">
          <div>
            <p className="admin-console-eyebrow">Admin workspace</p>
            <h2>{currentTab.label}</h2>
          </div>
          <div className="admin-console-header-actions">
            <div className="admin-console-pill">
              <ShieldCheck size={14} />
              {viewer.isSuperAdmin ? 'Super admin session' : viewer.isAdmin ? 'Admin session' : 'Staff session'}
            </div>
          </div>
        </header>

        <main className="admin-console-content">
          {teamError && (
            <div className="admin-console-card admin-console-card-error">
              {teamError}
            </div>
          )}
          {teamLoading ? (
            <div className="admin-console-card">Loading team context…</div>
          ) : (
            <TabContent
              tab={currentTab.id}
              teamId={teamId}
              accessToken={accessToken}
              supabaseClient={supabaseClient}
              canSeeAdminOnly={canSeeAdminOnly}
              viewer={viewer}
              supportEmail={supportEmail}
              onNavigate={setActiveTab}
            />
          )}
        </main>
      </div>
    </section>
  );
}

/** Map legacy cross-tab destinations (still emitted by ObservabilityHub's
 * command center) onto the new 7-section layout. */
function mapLegacyDestination(destination: string): ConsoleTabId {
  switch (destination) {
    case 'operations':
    case 'system_health':
    case 'reports':
      return 'health_it';
    case 'usage':
      return 'costs_finance';
    case 'members':
      return 'users_access';
    case 'projects':
      return 'pipeline';
    default:
      return 'overview';
  }
}

function TabContent({
  tab,
  teamId,
  accessToken,
  supabaseClient,
  canSeeAdminOnly,
  viewer,
  supportEmail,
  onNavigate,
}: {
  tab: ConsoleTabId;
  teamId: string | null;
  accessToken: string | null;
  supabaseClient: SupabaseClient | null;
  canSeeAdminOnly: boolean;
  viewer: AuthViewerState;
  supportEmail: string;
  onNavigate: (tabId: ConsoleTabId) => void;
}) {
  if (tab === 'administration') {
    return <ContentHub teamId={teamId} accessToken={accessToken} supportEmail={supportEmail} />;
  }

  if (!accessToken) {
    return <div className="admin-console-card">Sign in again to open admin tools.</div>;
  }
  if (tab === 'users_access') {
    return <UsersWalletsHub teamId={teamId} accessToken={accessToken}
      isSuperAdmin={viewer.isSuperAdmin} canSeeAdminOnly={canSeeAdminOnly}
      canReviewTrials={viewer.canGrantTrialAccess || viewer.permissions.includes('advertising_trials')} />;
  }
  if (tab === 'health_it') {
    return <LiveOpsHub accessToken={accessToken} supabaseClient={supabaseClient} />;
  }
  if (tab === 'analytics') {
    return <ObservabilityHub accessToken={accessToken}
      onNavigate={(destination) => onNavigate(mapLegacyDestination(destination))} />;
  }
  if (!teamId) {
    return <div className="admin-console-card">No team is available for this account. Account-wide tools are available in Users &amp; Access and Health &amp; IT.</div>;
  }

  switch (tab) {
    case 'overview':
      return (
        <OverviewHub
          teamId={teamId}
          accessToken={accessToken}
          canSeeAdminOnly={canSeeAdminOnly}
          onNavigate={(destination) => onNavigate(mapLegacyDestination(destination))}
        />
      );
    case 'pipeline':
      return (
        <ProjectsSection
          teamId={teamId}
          accessToken={accessToken}
          isSuperAdmin={viewer.isSuperAdmin}
        />
      );
    case 'costs_finance':
      return (
        <FinanceHub
          teamId={teamId}
          accessToken={accessToken}
          canSeeAdminOnly={canSeeAdminOnly}
          isSuperAdmin={viewer.isSuperAdmin}
        />
      );
    default:
      return null;
  }
}
