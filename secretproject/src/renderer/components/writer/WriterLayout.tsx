import { NavLink, Outlet, useParams } from 'react-router-dom';
import { cn } from '../../lib/utils';
import { Button } from '../shared/Button';

const subTabs = [
  { label: 'Scripts', path: 'scripts' },
  { label: 'Chronograph', path: 'chronograph' },
  { label: 'Prompts', path: 'prompts' },
];

export function WriterLayout() {
  const { projectId } = useParams();

  return (
    <div>
      <div className="flex items-center justify-between mb-6 border-b border-border pb-2">
        <nav className="flex items-center gap-1">
          {subTabs.map((tab) => (
            <NavLink
              key={tab.path}
              to={`/project/${projectId}/writer/${tab.path}`}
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
        <Button size="sm">+ Add Segment</Button>
      </div>
      <Outlet />
    </div>
  );
}
