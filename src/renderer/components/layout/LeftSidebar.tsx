import { NavLink, useParams } from 'react-router-dom';
import { cn } from '../../lib/utils';
import { useUIStore } from '../../stores/ui-store';

const navItems = [
  { label: 'World', path: 'world' },
  { label: 'Writer', path: 'writer' },
  { label: 'Boards', path: 'boards' },
];

export function LeftSidebar() {
  const { projectId } = useParams();
  const { leftSidebarCollapsed } = useUIStore();

  if (leftSidebarCollapsed) return null;

  return (
    <aside className="w-32 border-r border-border bg-bg-primary shrink-0 flex flex-col pt-4">
      <nav className="flex flex-col gap-1 px-2">
        {navItems.map((item) => (
          <NavLink
            key={item.path}
            to={`/project/${projectId}/${item.path}`}
            className={({ isActive }) =>
              cn(
                'px-3 py-2 rounded-lg text-sm font-medium transition-colors text-center',
                isActive
                  ? 'bg-accent/20 text-accent border border-accent/30'
                  : 'text-text-secondary hover:text-text-primary hover:bg-bg-tertiary',
              )
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
