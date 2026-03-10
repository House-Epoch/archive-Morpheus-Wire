import { useEffect } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { TopBar } from './TopBar';
import { LandingTopBar } from './LandingTopBar';
import { SaveWarningModal } from '../shared/SaveWarningModal';
import { MorpheusInlineModal } from '../writer/MorpheusInlineModal';
import { useUIStore } from '../../stores/ui-store';
import { api } from '../../ipc/renderer-api';

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const isLanding = !location.pathname.startsWith('/project/');
  const toggleLeftSidebar = useUIStore((s) => s.toggleLeftSidebar);

  // Global keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const ctrl = e.ctrlKey || e.metaKey;
      if (!ctrl) return;

      switch (e.key.toLowerCase()) {
        case 's':
          e.preventDefault();
          api.save.commit('keyboard');
          break;
        case 'b':
          e.preventDefault();
          toggleLeftSidebar();
          break;
        case ',':
          e.preventDefault();
          navigate('/settings');
          break;
      }
    };

    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [toggleLeftSidebar, navigate]);

  return (
    <div className="flex flex-col h-screen bg-bg-primary">
      {isLanding ? <LandingTopBar /> : <TopBar />}
      <main className="flex-1 overflow-hidden">
        <Outlet />
      </main>
      <SaveWarningModal />
      <MorpheusInlineModal />
    </div>
  );
}
