import { useEffect, useMemo, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import { supabase } from './lib/supabase';
import { apiFetch } from './lib/api';
import {
  formatRoleLabel,
  getDefaultPermissionsForRole,
  type PermissionId,
  type ViewerRole,
} from './permissions';
import type { AdminSnapshot, AuthEmailLookup, BootstrapPayload } from './types';
import { LoginScreen } from './components/LoginScreen';
import { LockedScreen } from './components/LockedScreen';
import { ProjectDirectory } from './components/ProjectDirectory';
import { AdminConsole } from './components/AdminConsole';
import { FeaturesGuide } from './components/FeaturesGuide';
import { TrialProjectLaunchCard } from './components/TrialProjectLaunchCard';
import { LandingSplash } from './components/LandingSplash';
import { NewsMorePage } from './components/NewsMorePage';

const lastProjectStorageKey = 'morpheuse-wire:last-project-id';
const landingSplashDurationMs = 3500;

type MainTab = 'directory' | 'news' | 'admin';

const lockedViewerFallback: BootstrapPayload['viewer'] = {
  email: '',
  role: 'locked',
  effectiveRole: 'locked',
  grantExpiresAt: null,
  trialExpired: false,
  trialExpiredAt: null,
  lockedReason: 'awaiting_whitelist',
  allowed: false,
  isAdmin: false,
  isSuperAdmin: false,
  permissions: [],
  canAccessDirectory: false,
  canAccessBetaNews: false,
  canManageMembers: false,
  canManageProjects: false,
  canReviewRequests: false,
  canGrantTrialAccess: false,
  canWhitelistMemberTiers: false,
  canSeeAdminPanel: false,
  canEditPermissions: false,
  usagePolicy: 'blocked',
  demoProjectLimit: null,
  demoProjectsUsed: 0,
  demoProjectsRemaining: 0,
  canCreateSelfServeProject: false,
};

function getDefaultGrantRole(
  viewer: Pick<
    BootstrapPayload['viewer'],
    'isSuperAdmin' | 'canWhitelistMemberTiers' | 'canGrantTrialAccess'
  >,
) {
  if (viewer.isSuperAdmin) {
    return 'basic' as const;
  }
  if (viewer.canWhitelistMemberTiers) {
    return 'beta_user' as const;
  }
  return 'trial' as const;
}

function buildGuideSteps(viewer: BootstrapPayload['viewer']) {
  const steps = [
    {
      id: 'directory',
      target: 'main-tab-directory',
      title: 'Project directory',
      description: 'This tab is the private directory view. It shows the featured project, recent work, and the current access tier.',
    },
    {
      id: 'featured-project',
      target: 'featured-project',
      title: 'Featured project card',
      description: 'The top card is the primary project focus. Use it to orient yourself, then drill into the recent project cards underneath it.',
    },
    {
      id: 'browse',
      target: 'browse-all-projects',
      title: 'Browse all',
      description: 'Expand this button when you need the full project directory instead of just the recent stack.',
    },
  ];

  if (viewer.canAccessDirectory || viewer.canAccessBetaNews) {
    steps.push({
      id: 'news',
      target: 'main-tab-news',
      title: 'News and more',
      description: 'This page collects release notes, access updates, and practical project help.',
    });
  }

  if (viewer.canSeeAdminPanel) {
    steps.push({
      id: 'admin',
      target: 'directory-admin-console',
      title: 'Internal team console',
      description: 'Only granted accounts see this control. It opens the internal team console for member tiers, project publication, and request review.',
    });
  }

  return steps;
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [bootstrap, setBootstrap] = useState<BootstrapPayload | null>(null);
  const [adminSnapshot, setAdminSnapshot] = useState<AdminSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [authBusy, setAuthBusy] = useState(false);
  const [authEmail, setAuthEmail] = useState('');
  const [authLookup, setAuthLookup] = useState<AuthEmailLookup | null>(null);
  const [authMode, setAuthMode] = useState<'lookup' | 'sign_in' | 'sign_up'>('lookup');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [contactStatusMessage, setContactStatusMessage] = useState<string | null>(null);
  const [betaStatusMessage, setBetaStatusMessage] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<MainTab>('directory');
  const [guideOpen, setGuideOpen] = useState(false);
  const [showLandingSplash, setShowLandingSplash] = useState(false);
  const [hasShownLandingSplash, setHasShownLandingSplash] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(() =>
    window.localStorage.getItem(lastProjectStorageKey),
  );
  const [grantForm, setGrantForm] = useState({
    email: '',
    role: 'trial' as Exclude<ViewerRole, 'locked'>,
    hours: '24',
    note: '',
    permissions: getDefaultPermissionsForRole('trial') as PermissionId[],
  });
  const [projectForm, setProjectForm] = useState({
    title: '',
    slug: '',
    tagline: '',
    summary: '',
    featuredRank: '10',
    coverFile: null as File | null,
  });
  const [contactState, setContactState] = useState({
    name: '',
    email: '',
    company: '',
    message: '',
  });
  const [betaState, setBetaState] = useState({
    name: '',
    email: '',
    company: '',
    interest: '',
  });

  useEffect(() => {
    let active = true;
    supabase.auth.getSession().then(({ data }) => {
      if (active) {
        setSession(data.session);
      }
    });

    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
    });

    return () => {
      active = false;
      data.subscription.unsubscribe();
    };
  }, []);

  useEffect(() => {
    setShowLandingSplash(false);
    setHasShownLandingSplash(false);
    setActiveTab('directory');
  }, [session?.user.id]);

  useEffect(() => {
    if (!session || !bootstrap?.viewer.allowed || hasShownLandingSplash) {
      return;
    }

    setShowLandingSplash(true);
    const timeoutId = window.setTimeout(() => {
      setShowLandingSplash(false);
      setHasShownLandingSplash(true);
    }, landingSplashDurationMs);

    return () => window.clearTimeout(timeoutId);
  }, [bootstrap?.viewer.allowed, hasShownLandingSplash, session]);

  useEffect(() => {
    let ignore = false;

    async function loadBootstrap() {
      if (!session) {
        setBootstrap(null);
        setAdminSnapshot(null);
        setGuideOpen(false);
        setLoading(false);
        return;
      }

      setLoading(true);
      try {
        const payload = await apiFetch<BootstrapPayload>('/api/bootstrap', session);
        if (!ignore) {
          setBootstrap(payload);
          setGuideOpen(payload.featuresGuide.shouldShow);
          setContactState((current) => ({
            ...current,
            email: current.email || payload.viewer.email,
          }));
          setBetaState((current) => ({
            ...current,
            email: current.email || payload.viewer.email,
          }));
          setGrantForm((current) => ({
            ...current,
            role: getDefaultGrantRole(payload.viewer),
            permissions: getDefaultPermissionsForRole(getDefaultGrantRole(payload.viewer)),
          }));
        }
      } catch (error) {
        if (!ignore) {
          setStatusMessage(error instanceof Error ? error.message : 'Unable to load the directory.');
        }
      } finally {
        if (!ignore) {
          setLoading(false);
        }
      }
    }

    void loadBootstrap();
    return () => {
      ignore = true;
    };
  }, [session]);

  useEffect(() => {
    let ignore = false;

    async function loadAdminSnapshot() {
      if (!session || !bootstrap?.viewer.canSeeAdminPanel) {
        setAdminSnapshot(null);
        return;
      }

      try {
        const snapshot = await apiFetch<AdminSnapshot>('/api/admin/snapshot', session);
        if (!ignore) {
          setAdminSnapshot(snapshot);
        }
      } catch (error) {
        if (!ignore) {
          setStatusMessage(error instanceof Error ? error.message : 'Unable to load admin data.');
        }
      }
    }

    void loadAdminSnapshot();
    return () => {
      ignore = true;
    };
  }, [bootstrap?.viewer.canSeeAdminPanel, session]);

  useEffect(() => {
    if (!bootstrap?.projects.length) {
      return;
    }

    if (!selectedProjectId || !bootstrap.projects.some((project) => project.id === selectedProjectId)) {
      const nextProjectId = bootstrap.projects[0].id;
      setSelectedProjectId(nextProjectId);
      window.localStorage.setItem(lastProjectStorageKey, nextProjectId);
    }
  }, [bootstrap?.projects, selectedProjectId]);

  const selectedProject = useMemo(() => {
    return bootstrap?.projects.find((project) => project.id === selectedProjectId) ?? null;
  }, [bootstrap?.projects, selectedProjectId]);

  const visibleTabs = useMemo<Array<{ id: MainTab; label: string }>>(() => {
    if (!bootstrap) return [];
    const tabs: Array<{ id: MainTab; label: string }> = [];
    if (bootstrap.viewer.canAccessDirectory) tabs.push({ id: 'directory', label: 'Directory' });
    if (bootstrap.viewer.canAccessDirectory || bootstrap.viewer.canAccessBetaNews) {
      tabs.push({ id: 'news', label: 'News & More' });
    }
    return tabs;
  }, [bootstrap]);

  useEffect(() => {
    if (activeTab === 'admin' && bootstrap?.viewer.canSeeAdminPanel) {
      return;
    }
    if (!visibleTabs.some((tab) => tab.id === activeTab)) {
      setActiveTab(visibleTabs[0]?.id ?? 'directory');
    }
  }, [activeTab, bootstrap?.viewer.canSeeAdminPanel, visibleTabs]);

  async function refreshBootstrap() {
    if (!session) return;
    const payload = await apiFetch<BootstrapPayload>('/api/bootstrap', session);
    setBootstrap(payload);
  }

  async function refreshAdminSnapshot() {
    if (!session || !bootstrap?.viewer.canSeeAdminPanel) return;
    const snapshot = await apiFetch<AdminSnapshot>('/api/admin/snapshot', session);
    setAdminSnapshot(snapshot);
  }

  async function handleLogin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true);
    setStatusMessage(null);

    const { error } = await supabase.auth.signInWithOtp({
      email: authEmail,
      options: {
        emailRedirectTo: window.location.origin,
        shouldCreateUser: authMode === 'sign_up',
      },
    });

    setAuthBusy(false);
    if (error) {
      setStatusMessage(error.message);
      return;
    }

    setStatusMessage(
      authMode === 'sign_up'
        ? 'Check your email for the account setup link.'
        : 'Check your email for the secure sign-in link.',
    );
  }

  async function handleAuthLookup(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true);
    setStatusMessage(null);

    try {
      const result = await apiFetch<AuthEmailLookup>(
        `/api/auth/email-status?email=${encodeURIComponent(authEmail)}`,
        null,
      );
      setAuthLookup(result);
      setAuthMode(result.recommendedFlow);
      setStatusMessage(
        result.recommendedFlow === 'sign_in'
          ? 'Account found. Send a sign-in link when ready.'
          : 'No account found yet. Review the signup guidance and send the first link.',
      );
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to check this email.');
    } finally {
      setAuthBusy(false);
    }
  }

  function resetAuthFlow() {
    setAuthLookup(null);
    setAuthMode('lookup');
    setStatusMessage(null);
  }

  function handleAuthEmailChange(value: string) {
    setAuthEmail(value);
    if (authMode !== 'lookup' || authLookup) {
      setAuthLookup(null);
      setAuthMode('lookup');
      setStatusMessage(null);
    }
  }

  async function handleSignOut() {
    await supabase.auth.signOut();
    setStatusMessage(null);
    setContactStatusMessage(null);
    setBetaStatusMessage(null);
    setBootstrap(null);
    setAdminSnapshot(null);
    setGuideOpen(false);
  }

  async function handleContactSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) {
      setContactStatusMessage('Sign in first so the system can attach your request to your email address.');
      return;
    }

    setBusyAction('contact');
    setContactStatusMessage(null);
    try {
      await apiFetch('/api/contact', session, {
        method: 'POST',
        body: JSON.stringify(contactState),
      });
      setContactStatusMessage('Request recorded. House Epoch can review it from the admin console.');
      setContactState((current) => ({ ...current, company: '', message: '' }));
      await refreshAdminSnapshot();
    } catch (error) {
      setContactStatusMessage(error instanceof Error ? error.message : 'Unable to send the request.');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleBetaSignupSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) {
      setBetaStatusMessage('Sign in before joining the beta list.');
      return;
    }

    setBusyAction('beta');
    setBetaStatusMessage(null);
    try {
      await apiFetch('/api/beta-signups', session, {
        method: 'POST',
        body: JSON.stringify(betaState),
      });
      setBetaStatusMessage('You are now on the beta list. Refreshing your beta_user tier...');
      await Promise.all([refreshBootstrap(), refreshAdminSnapshot()]);
      setActiveTab('news');
    } catch (error) {
      setBetaStatusMessage(error instanceof Error ? error.message : 'Unable to join the beta list.');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleGrantSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) return;

    setBusyAction('grant');
    setStatusMessage(null);
    try {
      await apiFetch('/api/admin/access-grants', session, {
        method: 'POST',
        body: JSON.stringify(grantForm),
      });
      const nextRole = bootstrap?.viewer ? getDefaultGrantRole(bootstrap.viewer) : 'trial';
      setGrantForm({
        email: '',
        role: nextRole,
        hours: '24',
        note: '',
        permissions: getDefaultPermissionsForRole(nextRole),
      });
      await Promise.all([refreshAdminSnapshot(), refreshBootstrap()]);
      setStatusMessage('Access grant saved.');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to save the grant.');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUpdateGrantPermissions(grantId: string, permissions: PermissionId[]) {
    if (!session) return;

    setBusyAction(`permissions:${grantId}`);
    setStatusMessage(null);
    try {
      await apiFetch(`/api/admin/access-grants/${grantId}/permissions`, session, {
        method: 'POST',
        body: JSON.stringify({ permissions }),
      });
      await refreshAdminSnapshot();
      setStatusMessage('Permission checklist updated.');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to update permissions.');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRevokeGrant(grantId: string) {
    if (!session) return;

    setBusyAction(`revoke:${grantId}`);
    setStatusMessage(null);
    try {
      await apiFetch(`/api/admin/access-grants/${grantId}/revoke`, session, {
        method: 'POST',
      });
      await refreshAdminSnapshot();
      setStatusMessage('Access grant revoked. The account is back to unregistered.');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to revoke the grant.');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleProjectSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) return;

    setBusyAction('project');
    setStatusMessage(null);
    try {
      const created = await apiFetch<{ project: { id: string } }>('/api/admin/projects', session, {
        method: 'POST',
        body: JSON.stringify({
          title: projectForm.title,
          slug: projectForm.slug,
          tagline: projectForm.tagline,
          summary: projectForm.summary,
          featuredRank: projectForm.featuredRank,
        }),
      });

      if (projectForm.coverFile) {
        const formData = new FormData();
        formData.append('cover', projectForm.coverFile);
        await apiFetch(`/api/admin/projects/${created.project.id}/cover`, session, {
          method: 'POST',
          body: formData,
        });
      }

      setProjectForm({
        title: '',
        slug: '',
        tagline: '',
        summary: '',
        featuredRank: '10',
        coverFile: null,
      });
      await Promise.all([refreshBootstrap(), refreshAdminSnapshot()]);
      setStatusMessage(
        bootstrap?.viewer.canManageProjects
          ? 'Project directory entry created.'
          : 'Demo project created with an internal demo token.',
      );
      setActiveTab('directory');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to create the project.');
    } finally {
      setBusyAction(null);
    }
  }

  async function completeFeaturesGuide() {
    if (!session) return;
    await apiFetch('/api/features-guide/complete', session, { method: 'POST' });
    setGuideOpen(false);
    setBootstrap((current) =>
      current
        ? {
            ...current,
            featuresGuide: {
              ...current.featuresGuide,
              shouldShow: false,
              completedAt: new Date().toISOString(),
            },
          }
        : current,
    );
  }

  if (loading) {
    return (
      <main className="app-root loading-state">
        <div className="glass-card loading-card">
          <p className="eyebrow">Morpheuse Wire</p>
          <h1>Loading the access-controlled directory...</h1>
        </div>
      </main>
    );
  }

  if (!session) {
    return (
      <main className="app-root">
        <LoginScreen
          busy={authBusy}
          email={authEmail}
          lookup={authLookup}
          message={statusMessage}
          mode={authMode}
          onEmailChange={handleAuthEmailChange}
          onContinue={handleLogin}
          onLookupSubmit={handleAuthLookup}
          onReset={resetAuthFlow}
        />
      </main>
    );
  }

  if (!bootstrap || !bootstrap.viewer.allowed) {
    return (
      <main className="app-root">
        <LockedScreen
          betaBusy={busyAction === 'beta'}
          betaState={betaState}
          betaStatusMessage={betaStatusMessage}
          contactBusy={busyAction === 'contact'}
          contactState={contactState}
          contactStatusMessage={contactStatusMessage}
          lockoutMessage={bootstrap?.lockoutMessage ?? 'Access is currently locked.'}
          onBetaChange={(field, value) => setBetaState((current) => ({ ...current, [field]: value }))}
          onBetaSubmit={handleBetaSignupSubmit}
          onContactChange={(field, value) => setContactState((current) => ({ ...current, [field]: value }))}
          onContactSubmit={handleContactSubmit}
          supportEmail={bootstrap?.app.supportEmail ?? 'info@houseepoch.com'}
          viewer={bootstrap?.viewer ?? lockedViewerFallback}
        />
      </main>
    );
  }

  if (showLandingSplash) {
    return (
      <main className="app-root">
        <LandingSplash projectCount={bootstrap.projects.length} viewer={bootstrap.viewer} />
      </main>
    );
  }

  const shellTitle =
    activeTab === 'admin'
      ? 'Internal team console'
      : activeTab === 'news'
        ? 'News and more'
        : 'Private project directory';

  const shellSubtitle =
    activeTab === 'admin'
      ? 'Granted controls for members, projects, requests, and queue operations.'
      : activeTab === 'news'
        ? 'Release notes, access updates, and project help.'
        : 'Featured projects, recent work, and the private selection surface.';

  return (
    <main className="app-root">
      <section className="shell-chrome">
        <div className="topbar">
          <div>
            <p className="eyebrow">Morpheuse Wire</p>
            <h1>{shellTitle}</h1>
            <p className="meta-copy">{shellSubtitle}</p>
          </div>
          <div className="topbar-actions">
            <span className="role-pill">{formatRoleLabel(bootstrap.viewer.role)}</span>
            {activeTab === 'admin' ? (
              <button className="secondary-button" type="button" onClick={() => setActiveTab('directory')}>
                Back to project selection
              </button>
            ) : null}
            <button className="secondary-button" type="button" onClick={handleSignOut}>
              Sign out
            </button>
          </div>
        </div>

        <div className="main-tab-row">
          {visibleTabs.map((tab) => (
            <button
              key={tab.id}
              className={`main-tab-button ${activeTab === tab.id ? 'is-active' : ''}`}
              data-guide-id={
                tab.id === 'directory'
                  ? 'main-tab-directory'
                  : tab.id === 'news'
                    ? 'main-tab-news'
                    : 'main-tab-admin'
              }
              type="button"
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {statusMessage ? <p className="inline-message shell-message">{statusMessage}</p> : null}

        {activeTab === 'directory' ? (
          <>
            {bootstrap.viewer.canCreateSelfServeProject ? (
              <TrialProjectLaunchCard
                busy={busyAction === 'project'}
                projectForm={projectForm}
                viewer={bootstrap.viewer}
                onProjectChange={(field, value) => {
                  setProjectForm((current) => ({ ...current, [field]: value }));
                }}
                onProjectCoverChange={(file) => {
                  setProjectForm((current) => ({ ...current, coverFile: file }));
                }}
                onSubmit={handleProjectSubmit}
              />
            ) : null}
            <ProjectDirectory
              projects={bootstrap.projects}
              selectedProjectId={selectedProject?.id ?? null}
              supportEmail={bootstrap.app.supportEmail}
              viewer={bootstrap.viewer}
              onOpenAdminConsole={() => setActiveTab('admin')}
              onOpenNewsMore={() => setActiveTab('news')}
              onSelectProject={(projectId) => {
                setSelectedProjectId(projectId);
                window.localStorage.setItem(lastProjectStorageKey, projectId);
              }}
            />
          </>
        ) : null}

        {activeTab === 'news' ? (
          <NewsMorePage
            busy={busyAction === 'beta'}
            state={betaState}
            statusMessage={betaStatusMessage}
            supportEmail={bootstrap.app.supportEmail}
            viewer={bootstrap.viewer}
            onChange={(field, value) => setBetaState((current) => ({ ...current, [field]: value }))}
            onSubmit={handleBetaSignupSubmit}
          />
        ) : null}

        {activeTab === 'admin' && bootstrap.viewer.canSeeAdminPanel && adminSnapshot ? (
          <AdminConsole
            betaSignups={adminSnapshot.betaSignups}
            busyAction={busyAction}
            contacts={adminSnapshot.contacts}
            grantForm={grantForm}
            grants={adminSnapshot.grants}
            jobs={adminSnapshot.jobs}
            message={null}
            projectForm={projectForm}
            projects={adminSnapshot.projects}
            viewer={bootstrap.viewer}
            onCreateGrant={handleGrantSubmit}
            onCreateProject={handleProjectSubmit}
            onGrantChange={(field, value) => {
              setGrantForm((current) => {
                if (field === 'role' && typeof value === 'string') {
                  const nextRole = value as Exclude<ViewerRole, 'locked'>;
                  return {
                    ...current,
                    role: nextRole,
                    permissions: getDefaultPermissionsForRole(nextRole),
                  };
                }

                return {
                  ...current,
                  [field]: value,
                };
              });
            }}
            onGrantPermissionToggle={(permission) => {
              setGrantForm((current) => {
                const next = new Set(current.permissions);
                if (next.has(permission)) {
                  next.delete(permission);
                } else {
                  next.add(permission);
                }
                return {
                  ...current,
                  permissions: [...next],
                };
              });
            }}
            onProjectChange={(field, value) => {
              setProjectForm((current) => ({ ...current, [field]: value }));
            }}
            onProjectCoverChange={(file) => {
              setProjectForm((current) => ({ ...current, coverFile: file }));
            }}
            onRevokeGrant={handleRevokeGrant}
            onUpdateGrantPermissions={handleUpdateGrantPermissions}
          />
        ) : null}
      </section>

      <FeaturesGuide
        open={guideOpen}
        steps={buildGuideSteps(bootstrap.viewer)}
        onComplete={() => {
          void completeFeaturesGuide();
        }}
        onSkip={() => {
          void completeFeaturesGuide();
        }}
      />
    </main>
  );
}
