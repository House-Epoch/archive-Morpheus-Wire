import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  ArrowLeft,
  BriefcaseBusiness,
  ChevronDown,
  ClipboardList,
  Coins,
  DollarSign,
  Eye,
  Film,
  FileText,
  Heart,
  Inbox,
  LogOut,
  Newspaper,
  Palette,
  ShieldCheck,
  TrendingUp,
  Users,
} from 'lucide-react';
import type { AuthViewerState } from '../types/auth';
import { SystemHealthHub } from './admin-console/SystemHealthHub';
import { OperationsHub } from './admin-console/OperationsHub';
import { ObservabilityHub } from './admin-console/ObservabilityHub';
import { UsageHub } from './admin-console/UsageHub';
import { ProjectsHub } from './admin-console/ProjectsHub';
import { StaffTab } from './admin-console/StaffTab';
import { MembersHub } from './admin-console/MembersHub';
import { RequestsHub } from './admin-console/RequestsHub';
import { ReportsHub } from './admin-console/ReportsHub';
import { TrialsHub } from './admin-console/TrialsHub';
import { FinancialsTab } from './admin-console/FinancialsTab';
import { AllowancesTab } from './admin-console/AllowancesTab';
import { NewsPostsTab } from './admin-console/NewsPostsTab';
import { WalkthroughMediaTab } from './admin-console/WalkthroughMediaTab';
import { BrandingTab } from './admin-console/BrandingTab';
import { listTeams } from '../lib/adminConsoleApi';

type ConsoleTabId =
  | 'operations'
  | 'system_health'
  | 'observability'
  | 'requests'
  | 'usage'
  | 'financials'
  | 'allowances'
  | 'reports'
  | 'trials'
  | 'members'
  | 'staff'
  | 'projects'
  | 'news_more'
  | 'walkthrough_media'
  | 'branding';

interface ConsoleTabDef {
  id: ConsoleTabId;
  label: string;
  icon: typeof Activity;
  /** Restrict to admin / super-admin viewers (hidden from staff sessions). */
  adminOnly?: boolean;
}

interface ConsoleGroupDef {
  id: 'live_ops' | 'business' | 'people' | 'content';
  label: string;
  tabs: ConsoleTabDef[];
}

const GROUPS: ConsoleGroupDef[] = [
  {
    id: 'live_ops',
    label: 'Live ops',
    tabs: [
      { id: 'operations', label: 'Operations', icon: Activity },
      { id: 'system_health', label: 'System Health', icon: Heart },
      { id: 'observability', label: 'Observability', icon: Eye },
      { id: 'requests', label: 'Requests', icon: Inbox },
    ],
  },
  {
    id: 'business',
    label: 'Business',
    tabs: [
      { id: 'usage', label: 'Usage & Costs', icon: DollarSign },
      { id: 'financials', label: 'Financials', icon: TrendingUp, adminOnly: true },
      { id: 'allowances', label: 'Token Allowance', icon: Coins, adminOnly: true },
      { id: 'reports', label: 'Reports', icon: FileText },
      { id: 'trials', label: 'Trial Invites', icon: ClipboardList },
    ],
  },
  {
    id: 'people',
    label: 'People',
    tabs: [
      { id: 'members', label: 'Members', icon: Users },
      { id: 'staff', label: 'Staff', icon: ShieldCheck },
      { id: 'projects', label: 'Projects', icon: BriefcaseBusiness },
    ],
  },
  {
    id: 'content',
    label: 'Content',
    tabs: [
      { id: 'news_more', label: 'News & More', icon: Newspaper },
      { id: 'walkthrough_media', label: 'Walkthrough Media', icon: Film },
      { id: 'branding', label: 'Branding', icon: Palette },
    ],
  },
];

const ALL_TABS: ConsoleTabDef[] = GROUPS.flatMap((group) => group.tabs);

const GROUP_COLLAPSE_KEY = 'morpheus.admin.collapsed-groups.v1';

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
  onBack(): void;
  onOpenLanding(): void;
  onSignOut(): void;
}

export function AdminConsoleWorkspace({
  viewer,
  supportEmail,
  accessToken = null,
  onBack,
  onOpenLanding,
  onSignOut,
}: AdminConsoleWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<ConsoleTabId>('operations');
  const [teamId, setTeamId] = useState<string | null>(null);
  const [teamError, setTeamError] = useState<string | null>(null);
  const [collapsedGroups, setCollapsedGroups] = useState<Set<ConsoleGroupDef['id']>>(() =>
    loadCollapsedGroups(),
  );

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    listTeams({ accessToken })
      .then((teams) => {
        if (!cancelled) setTeamId(teams[0]?.id ?? null);
      })
      .catch((err) => {
        if (!cancelled) setTeamError(err instanceof Error ? err.message : 'Failed to load team');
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
          {!teamId && !teamError && activeTab !== 'branding' ? (
            <div className="admin-console-card">Loading team context…</div>
          ) : (
            <TabContent
              tab={activeTab}
              teamId={teamId}
              accessToken={accessToken}
              isSuperAdmin={viewer.isSuperAdmin}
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

function TabContent({
  tab,
  teamId,
  accessToken,
  isSuperAdmin,
  viewer,
  supportEmail,
  onNavigate,
}: {
  tab: ConsoleTabId;
  teamId: string | null;
  accessToken: string | null;
  isSuperAdmin: boolean;
  viewer: AuthViewerState;
  supportEmail: string;
  onNavigate: (tabId: ConsoleTabId) => void;
}) {
  if (tab === 'branding') {
    return <BrandingTab supportEmail={supportEmail} />;
  }

  if (!teamId || !accessToken) {
    return <div className="admin-console-card">Waiting for team context…</div>;
  }

  switch (tab) {
    case 'operations':
      return <OperationsHub accessToken={accessToken} />;
    case 'system_health':
      return <SystemHealthHub accessToken={accessToken} />;
    case 'observability':
      return <ObservabilityHub accessToken={accessToken} onNavigate={onNavigate} />;
    case 'usage':
      return <UsageHub accessToken={accessToken} />;
    case 'financials':
      return <FinancialsTab teamId={teamId} accessToken={accessToken} />;
    case 'allowances':
      return <AllowancesTab accessToken={accessToken} />;
    case 'projects':
      return <ProjectsHub accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'requests':
      return <RequestsHub accessToken={accessToken} />;
    case 'reports':
      return <ReportsHub accessToken={accessToken} />;
    case 'trials':
      return (
        <TrialsHub
          accessToken={accessToken}
          canReviewTrials={viewer.canGrantTrialAccess || viewer.permissions.includes('advertising_trials')}
        />
      );
    case 'members':
      return <MembersHub accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'walkthrough_media':
      return <WalkthroughMediaTab teamId={teamId} accessToken={accessToken} />;
    case 'news_more':
      return <NewsPostsTab teamId={teamId} accessToken={accessToken} />;
    case 'staff':
      return <StaffTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    default:
      return null;
  }
}
