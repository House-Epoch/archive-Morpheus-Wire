import { useEffect, useState } from 'react';
import {
  Activity,
  ArrowLeft,
  BriefcaseBusiness,
  DollarSign,
  Film,
  Heart,
  LogOut,
  Newspaper,
  ScrollText,
  Search,
  ShieldCheck,
  Users,
} from 'lucide-react';
import type { AuthViewerState } from '../types/auth';
import { SystemHealthTab } from './admin-console/SystemHealthTab';
import { ProjectsTab } from './admin-console/ProjectsTab';
import { StaffTab } from './admin-console/StaffTab';
import { MembersTab } from './admin-console/MembersTab';
import { CostsTab } from './admin-console/CostsTab';
import { NewsPostsTab } from './admin-console/NewsPostsTab';
import { OperationsLogTab } from './admin-console/OperationsLogTab';
import { WalkthroughMediaTab } from './admin-console/WalkthroughMediaTab';
import { listTeams } from '../lib/adminConsoleApi';

type ConsoleTabId =
  | 'system_health'
  | 'projects'
  | 'walkthrough_media'
  | 'staff'
  | 'members'
  | 'costs'
  | 'news_posts'
  | 'operations_log';

interface ConsoleTabDef {
  id: ConsoleTabId;
  label: string;
  icon: typeof Activity;
}

const TABS: ConsoleTabDef[] = [
  { id: 'system_health', label: 'System Health', icon: Heart },
  { id: 'projects', label: 'Projects', icon: BriefcaseBusiness },
  { id: 'walkthrough_media', label: 'Walkthrough Media', icon: Film },
  { id: 'staff', label: 'Staff', icon: ShieldCheck },
  { id: 'members', label: 'Members', icon: Users },
  { id: 'costs', label: 'Costs', icon: DollarSign },
  { id: 'news_posts', label: 'News & Posts', icon: Newspaper },
  { id: 'operations_log', label: 'Operations Log', icon: ScrollText },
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
  const [activeTab, setActiveTab] = useState<ConsoleTabId>('system_health');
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
        <div className="admin-console-internal-banner">
          <strong>Internal operations only</strong>
          <span>
            This console is for Morpheus Wire staff workflows. Member, beta, premium, basic, and trial
            users receive News & More updates from the studio, not Admin Console access.
          </span>
        </div>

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
}: {
  tab: ConsoleTabId;
  teamId: string | null;
  accessToken: string | null;
  isSuperAdmin: boolean;
}) {
  if (!teamId || !accessToken) {
    return <div className="admin-console-card">Waiting for team context…</div>;
  }

  switch (tab) {
    case 'system_health':
      return <SystemHealthTab teamId={teamId} accessToken={accessToken} />;
    case 'projects':
      return <ProjectsTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'walkthrough_media':
      return <WalkthroughMediaTab teamId={teamId} accessToken={accessToken} />;
    case 'staff':
      return <StaffTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'members':
      return <MembersTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'costs':
      return <CostsTab teamId={teamId} accessToken={accessToken} />;
    case 'news_posts':
      return <NewsPostsTab teamId={teamId} accessToken={accessToken} />;
    case 'operations_log':
      return <OperationsLogTab teamId={teamId} accessToken={accessToken} />;
    default:
      return null;
  }
}
