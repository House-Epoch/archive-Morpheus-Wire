import { NavLink, Outlet, useParams } from 'react-router-dom';
import { cn } from '../../lib/utils';

const subTabs = [
  { label: 'Home', path: 'home' },
  { label: 'Characters', path: 'characters' },
  { label: 'Locations', path: 'locations' },
  { label: 'Factions', path: 'factions' },
  { label: 'Props', path: 'props' },
];

export function WorldLayout() {
  const { projectId } = useParams();

  return (
    <div>
      <nav className="flex items-center gap-1 mb-6 border-b border-border pb-2">
        {subTabs.map((tab) => (
          <NavLink
            key={tab.path}
            to={`/project/${projectId}/world/${tab.path}`}
            className={({ isActive }) =>
              cn(
                'px-3 py-1.5 text-sm rounded-t-md transition-colors',
                isActive
                  ? 'text-accent border-b-2 border-accent font-medium'
                  : 'text-text-secondary hover:text-text-primary',
              )
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
