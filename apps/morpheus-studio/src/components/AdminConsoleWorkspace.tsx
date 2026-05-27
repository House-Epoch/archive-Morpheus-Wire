import { useEffect, useState } from 'react';
import {
  Activity,
  ArrowLeft,
  BriefcaseBusiness,
  ClipboardList,
  DollarSign,
  Eye,
  Film,
  FileText,
  Heart,
  Inbox,
  LogOut,
  Newspaper,
  ScrollText,
  Search,
  ShieldCheck,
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
import { NewsMoreHub } from './admin-console/NewsMoreHub';
import { WalkthroughMediaTab } from './admin-console/WalkthroughMediaTab';
import { listTeams } from '../lib/adminConsoleApi';

type ConsoleTabId =
  | 'operations'
  | 'system_health'
  | 'observability'
  | 'usage'
  | 'projects'
  | 'requests'
  | 'reports'
  | 'trials'
  | 'members'
  | 'walkthrough_media'
  | 'news_more'
  | 'staff'
  | 'legacy_operations_log';

interface ConsoleTabDef {
  id: ConsoleTabId;
  label: string;
  icon: typeof Activity;
}

const TABS: ConsoleTabDef[] = [
  { id: 'operations', label: 'Operations', icon: Activity },
  { id: 'system_health', label: 'System Health', icon: Heart },
  { id: 'observability', label: 'Observability', icon: Eye },
  { id: 'usage', label: 'Usage & Costs', icon: DollarSign },
  { id: 'projects', label: 'Projects', icon: BriefcaseBusiness },
  { id: 'requests', label: 'Requests', icon: Inbox },
  { id: 'reports', label: 'Reports', icon: FileText },
  { id: 'trials', label: 'Trial Invites', icon: ClipboardList },
  { id: 'members', label: 'Members', icon: Users },
  { id: 'walkthrough_media', label: 'Walkthrough Media', icon: Film },
  { id: 'news_more', label: 'News & More', icon: Newspaper },
  { id: 'staff', label: 'Staff', icon: ShieldCheck },
  { id: 'legacy_operations_log', label: 'Legacy Log', icon: ScrollText },
];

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
  accessToken = null,
  onBack,
  onOpenLanding,
  onSignOut,
}: AdminConsoleWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<ConsoleTabId>('operations');
  const [teamId, setTeamId] = useState<string | null>(null);
  const [teamError, setTeamError] = useState<string | null>(null);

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

  const currentTab = TABS.find((t) => t.id === activeTab) ?? TABS[0];
  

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

        <nav className="admin-console-nav">
          {TABS.map((tab) => {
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
            <div className="admin-console-search">
              <Search size={16} />
              <span>Console search</span>
            </div>
            <div className="admin-console-pill">
              <ShieldCheck size={14} />
              {viewer.isSuperAdmin ? 'Super admin session' : viewer.isAdmin ? 'Admin session' : 'Staff session'}
            </div>
          </div>
        </header>

        <main className="admin-console-content">
          {teamError && (
            <div className="admin-console-card" style={{ color: '#b91c1c', fontSize: 14 }}>
              {teamError}
            </div>
          )}
          {!teamId && !teamError ? (
            <div className="admin-console-card">Loading team context…</div>
          ) : (
            <TabContent
              tab={activeTab}
              teamId={teamId}
              accessToken={accessToken}
              isSuperAdmin={viewer.isSuperAdmin}
              viewer={viewer}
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
  onNavigate,
}: {
  tab: ConsoleTabId;
  teamId: string | null;
  accessToken: string | null;
  isSuperAdmin: boolean;
  viewer: AuthViewerState;
  onNavigate: (tabId: ConsoleTabId) => void;
}) {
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
      return <NewsMoreHub accessToken={accessToken} />;
    case 'staff':
      return <StaffTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'legacy_operations_log':
      return <div className="admin-console-card">The legacy operations log has moved into Operations.</div>;
    default:
      return null;
  }
}
