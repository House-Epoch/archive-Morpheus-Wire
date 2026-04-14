import { useEffect, useMemo, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import { supabase } from './lib/supabase';
import { apiFetch } from './lib/api';
import type { AdminSnapshot, BootstrapPayload } from './types';
import { LoginScreen } from './components/LoginScreen';
import { LockedScreen } from './components/LockedScreen';
import { ProjectDirectory } from './components/ProjectDirectory';
import { AdminConsole } from './components/AdminConsole';

const lastProjectStorageKey = 'morpheuse-wire:last-project-id';

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [bootstrap, setBootstrap] = useState<BootstrapPayload | null>(null);
  const [adminSnapshot, setAdminSnapshot] = useState<AdminSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [authBusy, setAuthBusy] = useState(false);
  const [authEmail, setAuthEmail] = useState('');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(() => {
    return window.localStorage.getItem(lastProjectStorageKey);
  });
  const [grantForm, setGrantForm] = useState({
    email: '',
    role: 'trial' as const,
    hours: '24',
    note: '',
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
    let ignore = false;

    async function loadBootstrap() {
      if (!session) {
        setBootstrap(null);
        setAdminSnapshot(null);
        setLoading(false);
        return;
      }

      setLoading(true);
      try {
        const payload = await apiFetch<BootstrapPayload>('/api/bootstrap', session);
        if (!ignore) {
          setBootstrap(payload);
          setContactState((current) => ({
            ...current,
            email: current.email || payload.viewer.email,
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
      if (!session || !bootstrap?.viewer.isAdmin) {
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
  }, [bootstrap?.viewer.isAdmin, session]);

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

  async function refreshBootstrap() {
    if (!session) return;
    const payload = await apiFetch<BootstrapPayload>('/api/bootstrap', session);
    setBootstrap(payload);
  }

  async function refreshAdminSnapshot() {
    if (!session || !bootstrap?.viewer.isAdmin) return;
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
      },
    });

    setAuthBusy(false);
    if (error) {
      setStatusMessage(error.message);
      return;
    }

    setStatusMessage('Check your email for the secure sign-in link.');
  }

  async function handleSignOut() {
    await supabase.auth.signOut();
    setStatusMessage(null);
    setBootstrap(null);
    setAdminSnapshot(null);
  }

  async function handleContactSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!session) {
      setStatusMessage('Sign in first so the system can attach your request to your email address.');
      return;
    }

    setBusyAction('contact');
    setStatusMessage(null);
    try {
      await apiFetch('/api/contact', session, {
        method: 'POST',
        body: JSON.stringify(contactState),
      });
      setStatusMessage('Request recorded. House Epoch can review it from the admin console.');
      setContactState((current) => ({ ...current, company: '', message: '' }));
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to send the request.');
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
      setGrantForm({
        email: '',
        role: bootstrap?.viewer.isSuperAdmin ? 'member' : 'trial',
        hours: '24',
        note: '',
      });
      await Promise.all([refreshAdminSnapshot(), refreshBootstrap()]);
      setStatusMessage('Access grant saved.');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to save the grant.');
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
      setStatusMessage('Access grant revoked.');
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
      setStatusMessage('Project directory entry created.');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Unable to create the project.');
    } finally {
      setBusyAction(null);
    }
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
          message={statusMessage}
          onEmailChange={setAuthEmail}
          onSubmit={handleLogin}
        />
      </main>
    );
  }

  if (!bootstrap || !bootstrap.viewer.allowed) {
    return (
      <main className="app-root">
        <LockedScreen
          busy={busyAction === 'contact'}
          contactState={contactState}
          lockoutMessage={bootstrap?.lockoutMessage ?? 'Access is currently locked.'}
          onChange={(field, value) => setContactState((current) => ({ ...current, [field]: value }))}
          onSubmit={handleContactSubmit}
          statusMessage={statusMessage}
          supportEmail={bootstrap?.app.supportEmail ?? 'info@houseepoch.com'}
          viewer={
            bootstrap?.viewer ?? {
              email: '',
              role: 'locked',
              effectiveRole: 'locked',
              grantExpiresAt: null,
              allowed: false,
              isAdmin: false,
              isSuperAdmin: false,
            }
          }
        />
      </main>
    );
  }

  return (
    <main className="app-root">
      <section className="shell-chrome">
        <div className="topbar">
          <div>
            <p className="eyebrow">Morpheuse Wire</p>
            <h1>Private project directory</h1>
          </div>
          <div className="topbar-actions">
            <span className="role-pill">{bootstrap.viewer.role.replace('_', ' ')}</span>
            <button className="secondary-button" type="button" onClick={handleSignOut}>
              Sign out
            </button>
          </div>
        </div>

        {statusMessage ? <p className="inline-message shell-message">{statusMessage}</p> : null}

        <ProjectDirectory
          projects={bootstrap.projects}
          selectedProjectId={selectedProject?.id ?? null}
          supportEmail={bootstrap.app.supportEmail}
          viewer={bootstrap.viewer}
          onSelectProject={(projectId) => {
            setSelectedProjectId(projectId);
            window.localStorage.setItem(lastProjectStorageKey, projectId);
          }}
        />

        {bootstrap.viewer.isAdmin && adminSnapshot ? (
          <AdminConsole
            busyAction={busyAction}
            contacts={adminSnapshot.contacts}
            grantForm={grantForm}
            grants={adminSnapshot.grants}
            message={null}
            projectForm={projectForm}
            projects={adminSnapshot.projects}
            role={bootstrap.viewer.role}
            onCreateGrant={handleGrantSubmit}
            onCreateProject={handleProjectSubmit}
            onGrantChange={(field, value) => {
              setGrantForm((current) => ({ ...current, [field]: value }));
            }}
            onProjectChange={(field, value) => {
              setProjectForm((current) => ({ ...current, [field]: value }));
            }}
            onProjectCoverChange={(file) => {
              setProjectForm((current) => ({ ...current, coverFile: file }));
            }}
            onRevokeGrant={handleRevokeGrant}
          />
        ) : null}
      </section>
    </main>
  );
}
