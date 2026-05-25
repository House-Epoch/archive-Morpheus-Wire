import { useEffect, useState } from 'react';
import {
  Activity,
  ArrowLeft,
  BriefcaseBusiness,
  DollarSign,
  
  Heart,
  LogOut,
  Newspaper,
  ScrollText,
  Search,
  ShieldCheck,
  TrendingUp,
  Users,
} from 'lucide-react';
import type { AuthViewerState } from '../types/auth';
import { SystemHealthTab } from './team-console/SystemHealthTab';
import { ProjectsTab } from './team-console/ProjectsTab';
import { StaffTab } from './team-console/StaffTab';
import { MembersTab } from './team-console/MembersTab';
import { CostsTab } from './team-console/CostsTab';
import { FinancialsTab } from './team-console/FinancialsTab';
import { NewsPostsTab } from './team-console/NewsPostsTab';
import { OperationsLogTab } from './team-console/OperationsLogTab';
import { listTeams } from '../lib/teamConsoleApi';

type ConsoleTabId =
  | 'system_health'
  | 'projects'
  | 'staff'
  | 'members'
  | 'costs'
  | 'financials'
  | 'news_posts'
  | 'operations_log';

interface ConsoleTabDef {
  id: ConsoleTabId;
  label: string;
  icon: typeof Activity;
  adminOnly?: boolean;
}

const TABS: ConsoleTabDef[] = [
  { id: 'system_health', label: 'System Health', icon: Heart },
  { id: 'projects', label: 'Projects', icon: BriefcaseBusiness },
  { id: 'staff', label: 'Staff', icon: ShieldCheck },
  { id: 'members', label: 'Members', icon: Users },
  { id: 'costs', label: 'Costs', icon: DollarSign },
  { id: 'financials', label: 'Financials', icon: TrendingUp, adminOnly: true },
  { id: 'news_posts', label: 'News & Posts', icon: Newspaper },
  { id: 'operations_log', label: 'Operations Log', icon: ScrollText },
];

interface TeamConsoleWorkspaceProps {
  viewer: AuthViewerState;
  supportEmail: string;
  accessToken?: string | null;
  onBack(): void;
  onOpenLanding(): void;
  onSignOut(): void;
}

export function TeamConsoleWorkspace({
  viewer,
  accessToken = null,
  onBack,
  onOpenLanding,
  onSignOut,
}: TeamConsoleWorkspaceProps) {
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

  const canSeeFinancials = viewer.isSuperAdmin || viewer.isAdmin;
  const visibleTabs = TABS.filter((t) => !t.adminOnly || canSeeFinancials);
  const currentTab = visibleTabs.find((t) => t.id === activeTab) ?? visibleTabs[0];


  return (
    <section className="team-console-shell">
      <aside className="team-console-sidebar">
        <div className="team-console-sidebar-top">
          <button
            className="team-console-brand team-console-brand-button"
            type="button"
            onClick={onOpenLanding}
            aria-label="Open Morpheus Wire landing page"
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
          {visibleTabs.map((tab) => {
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
            <strong>{viewer.role}</strong>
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
            <p className="team-console-eyebrow">Admin workspace</p>
            <h2>{currentTab.label}</h2>
          </div>
          <div className="team-console-header-actions">
            <div className="team-console-search">
              <Search size={16} />
              <span>Console search</span>
            </div>
            <div className="team-console-pill">
              <ShieldCheck size={14} />
              {viewer.isSuperAdmin ? 'Super admin session' : viewer.isAdmin ? 'Admin session' : 'Staff session'}
            </div>
          </div>
        </header>

        <main className="team-console-content">
          {teamError && (
            <div className="team-console-card" style={{ color: '#b91c1c', fontSize: 14 }}>
              {teamError}
            </div>
          )}
          {!teamId && !teamError ? (
            <div className="team-console-card">Loading team context…</div>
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
    return <div className="team-console-card">Waiting for team context…</div>;
  }

  switch (tab) {
    case 'system_health':
      return <SystemHealthTab teamId={teamId} accessToken={accessToken} />;
    case 'projects':
      return <ProjectsTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'staff':
      return <StaffTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'members':
      return <MembersTab teamId={teamId} accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
    case 'costs':
      return <CostsTab teamId={teamId} accessToken={accessToken} />;
    case 'financials':
      return <FinancialsTab teamId={teamId} accessToken={accessToken} />;
    case 'news_posts':
      return <NewsPostsTab teamId={teamId} accessToken={accessToken} />;
    case 'operations_log':
      return <OperationsLogTab teamId={teamId} accessToken={accessToken} />;
    default:
      return null;
  }
}
