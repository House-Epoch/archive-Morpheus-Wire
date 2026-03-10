import { Outlet, useParams } from 'react-router-dom';
import { useEffect } from 'react';
import { LeftSidebar } from './LeftSidebar';
import { RightSidebar } from './RightSidebar';
import { useAppStore } from '../../stores/app-store';
import { useProjectStore } from '../../stores/project-store';
import { LoadingSpinner } from '../shared/LoadingSpinner';
import { api } from '../../ipc/renderer-api';

export function ProjectLayout() {
  const { projectId } = useParams<{ projectId: string }>();
  const { setActiveProject, setProjectLoading, isProjectLoading } = useAppStore();
  const { loadProject, metadata } = useProjectStore();

  useEffect(() => {
    if (!projectId) return;
    setProjectLoading(true);
    loadProject(projectId)
      .then(() => {
        setActiveProject(projectId, projectId.replace(/-/g, ' '));
      })
      .finally(() => setProjectLoading(false));

    return () => {
      setActiveProject(null);
      api.project.close();
    };
  }, [projectId]);

  if (isProjectLoading || !metadata) {
    return (
      <div className="flex items-center justify-center h-full">
        <LoadingSpinner size="lg" message="Opening project..." />
      </div>
    );
  }

  return (
    <div className="flex h-full overflow-hidden">
      <LeftSidebar />
      <div className="flex-1 overflow-y-auto p-6">
        <Outlet />
      </div>
      <RightSidebar />
    </div>
  );
}
