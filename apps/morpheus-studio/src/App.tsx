import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Session, SupabaseClient } from '@supabase/supabase-js';
import { useMorpheusStore } from './store';
import { Navigation } from './components/Navigation';
import { HomeScreen } from './components/HomeScreen';
import { OnboardingWizard } from './components/OnboardingWizard';
import { ProjectWorkspace } from './components/ProjectWorkspace';
import { GrainOverlay } from './components/GrainOverlay';
import { VideoExportWizard } from './components/VideoExportWizard';
import { AccessPortal } from './components/AccessPortal';
import { InvitationPage } from './components/InvitationPage';
import { desktopService } from './services';
import { createBrowserSupabaseClient, fetchAuthBootstrap, fetchAuthConfig, lookupWhitelistAccess } from './lib/auth';
import type { AuthBootstrapPayload, AuthEmailLookup, AuthRuntimeConfig } from './types/auth';
import './App.css';

type AccessMode = 'lookup' | 'magic_link' | 'invite';

function AccessLoadingScreen({ message }: { message: string }) {
  return (
    <section className="access-shell access-shell-loading">
      <div className="access-backdrop">
        <img src="/hero-lighthouse.jpg" alt="Loading access state" />
      </div>
      <div className="access-loading-card glass-panel">
        <p className="access-eyebrow">Access</p>
        <h1>Preparing the studio</h1>
        <p>{message}</p>
      </div>
    </section>
  );
}

function StudioRuntime() {
  const { currentView, setCurrentView, currentProject, selectProject, setProjects } = useMorpheusStore();
  const reconciledDesktopRef = useRef(false);
  const showNavigation = currentView !== 'onboarding';

  useEffect(() => {
    if (!desktopService.isAvailable() || reconciledDesktopRef.current) {
      return;
    }
    let cancelled = false;
    reconciledDesktopRef.current = true;

    async function reconcileDesktopState() {
      try {
        const [backendState, desktopProjects] = await Promise.all([
          desktopService.getBackendState().catch(() => null),
          desktopService.listProjects().catch(() => []),
        ]);
        if (cancelled) {
          return;
        }

        setProjects(desktopProjects);

        const activeProjectId = backendState?.currentProjectId || null;
        const activeProject = activeProjectId
          ? desktopProjects.find((project) => project.id === activeProjectId) || null
          : null;
        const persistedStillValid = currentProject
          ? desktopProjects.some((project) => project.id === currentProject.id)
          : false;

        if (activeProject) {
          selectProject(activeProject);
          return;
        }

        if (currentProject && !persistedStillValid) {
          selectProject(null);
          setCurrentView('home');
          return;
        }

        if (!currentProject && currentView !== 'home') {
          setCurrentView('home');
        }
      } catch {
        // leave current UI state alone if desktop reconciliation fails
      }
    }

    void reconcileDesktopState();
    return () => {
      cancelled = true;
    };
  }, [currentProject, currentView, selectProject, setCurrentView, setProjects]);

  useEffect(() => {
    if (!currentProject) {
      return;
    }
    if (currentView === 'project') {
      return;
    }
    if (currentProject.status === 'onboarding' || currentProject.status === 'draft') {
      setCurrentView('onboarding');
    } else {
      setCurrentView('project');
    }
  }, [currentProject, currentView, setCurrentView]);

  return (
    <div className="app">
      <GrainOverlay />
      {showNavigation ? <Navigation /> : null}

      <main className={`main-content ${showNavigation ? '' : 'without-navigation'}`.trim()}>
        {currentView === 'home' && <HomeScreen />}
        {currentView === 'onboarding' && <OnboardingWizard />}
        {currentView === 'project' && <ProjectWorkspace />}
      </main>
      <VideoExportWizard />
    </div>
  );
}

function App() {
  const [authConfig, setAuthConfig] = useState<AuthRuntimeConfig | null>(null);
  const [supabaseClient, setSupabaseClient] = useState<SupabaseClient | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [bootstrap, setBootstrap] = useState<AuthBootstrapPayload | null>(null);
  const [email, setEmail] = useState('');
  const [lookup, setLookup] = useState<AuthEmailLookup | null>(null);
  const [accessMode, setAccessMode] = useState<AccessMode>('lookup');
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [loadingBootstrap, setLoadingBootstrap] = useState(false);
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let subscription: { unsubscribe(): void } | null = null;

    async function initializeAuth() {
      try {
        const config = await fetchAuthConfig();
        if (cancelled) {
          return;
        }
        setAuthConfig(config);

        if (!config.authEnabled) {
          setAccessMode('invite');
          setStatusMessage(`Authentication is not configured. Please contact ${config.supportEmail}.`);
          return;
        }

        const client = createBrowserSupabaseClient(config);
        setSupabaseClient(client);
        const { data } = await client.auth.getSession();
        if (cancelled) {
          return;
        }
        setSession(data.session);

        const listener = client.auth.onAuthStateChange((_event, nextSession) => {
          setSession(nextSession);
        });
        subscription = listener.data.subscription;
      } catch (error) {
        if (!cancelled) {
          setStatusMessage(error instanceof Error ? error.message : 'Unable to initialize access control.');
          setAccessMode('invite');
        }
      } finally {
        if (!cancelled) {
          setLoadingConfig(false);
        }
      }
    }

    void initializeAuth();
    return () => {
      cancelled = true;
      subscription?.unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!authConfig?.authEnabled) {
      return;
    }

    const accessToken = session?.access_token;
    if (typeof accessToken !== 'string' || accessToken.length === 0) {
      setBootstrap(null);
      return;
    }
    const resolvedAccessToken: string = accessToken;

    let cancelled = false;
    setLoadingBootstrap(true);

    async function hydrateViewer() {
      try {
        const payload = await fetchAuthBootstrap(resolvedAccessToken);
        if (cancelled) {
          return;
        }
        setBootstrap(payload);
        if (!payload.viewer.allowed) {
          setAccessMode('invite');
        }
      } catch (error) {
        if (!cancelled) {
          setStatusMessage(error instanceof Error ? error.message : 'Unable to verify whitelist access.');
          setAccessMode('invite');
        }
      } finally {
        if (!cancelled) {
          setLoadingBootstrap(false);
        }
      }
    }

    void hydrateViewer();
    return () => {
      cancelled = true;
    };
  }, [authConfig?.authEnabled, session]);

  const supportEmail = bootstrap?.supportEmail || authConfig?.supportEmail || 'info@morpheuswire.io';

  const resetAccessFlow = async () => {
    if (supabaseClient) {
      await supabaseClient.auth.signOut().catch(() => undefined);
    }
    setSession(null);
    setBootstrap(null);
    setLookup(null);
    setEmail('');
    setStatusMessage(null);
    setAccessMode('lookup');
  };

  const handleLookupSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = email.trim().toLowerCase();
    if (!normalized || !authConfig?.authEnabled) {
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      const payload = await lookupWhitelistAccess(normalized);
      setLookup(payload);
      setEmail(payload.email);
      if (payload.recommendedFlow === 'invite_only') {
        setAccessMode('invite');
      } else {
        setAccessMode('magic_link');
      }
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to check whitelist access.');
    } finally {
      setBusy(false);
    }
  };

  const handleMagicLinkSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!supabaseClient || !authConfig?.authEnabled) {
      setStatusMessage(`Authentication is not configured. Please contact ${supportEmail}.`);
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      const { error } = await supabaseClient.auth.signInWithOtp({
        email,
        options: {
          shouldCreateUser: true,
          emailRedirectTo: window.location.origin,
        },
      });

      if (error) {
        throw error;
      }

      setStatusMessage(`Secure link sent to ${email}. Open it in this browser to continue.`);
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to send secure link.');
    } finally {
      setBusy(false);
    }
  };

  if (loadingConfig) {
    return <AccessLoadingScreen message="Checking authentication settings and whitelist configuration." />;
  }

  if (session?.access_token && loadingBootstrap) {
    return <AccessLoadingScreen message="Verifying whitelist access and restoring your studio session." />;
  }

  if (session?.access_token && bootstrap?.viewer.allowed) {
    return <StudioRuntime />;
  }

  if (accessMode === 'invite' || (session?.access_token && bootstrap && !bootstrap.viewer.allowed)) {
    return (
      <InvitationPage
        email={email || bootstrap?.viewer.email || lookup?.email || ''}
        supportEmail={supportEmail}
        onBack={() => {
          void resetAccessFlow();
        }}
      />
    );
  }

  return (
    <AccessPortal
      email={email}
      busy={busy}
      authEnabled={Boolean(authConfig?.authEnabled)}
      supportEmail={supportEmail}
      statusMessage={statusMessage}
      linkReady={accessMode === 'magic_link' && Boolean(lookup?.hasGrant)}
      onEmailChange={setEmail}
      onLookupSubmit={handleLookupSubmit}
      onMagicLinkSubmit={handleMagicLinkSubmit}
      onReset={() => {
        setLookup(null);
        setStatusMessage(null);
        setAccessMode('lookup');
      }}
    />
  );
}

export default App;
