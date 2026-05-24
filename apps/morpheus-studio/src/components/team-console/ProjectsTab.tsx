import { ProjectsHub } from './ProjectsHub';

export function ProjectsTab({
  accessToken,
  isSuperAdmin = false,
}: {
  teamId: string;
  accessToken: string;
  isSuperAdmin?: boolean;
}) {
  return <ProjectsHub accessToken={accessToken} isSuperAdmin={isSuperAdmin} />;
}
