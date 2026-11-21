import { Link, useLocation } from 'react-router-dom';
import { cn } from '../../lib/utils';

const tabs = [
  { label: 'Project', to: '/' },
  { label: 'Gallery', to: '/gallery' },
  { label: 'Journeys', to: '/journeys' },
];

export function LandingTopBar() {
  const location = useLocation();

  return (
    <header className="flex items-center justify-between h-14 px-6 border-b border-border bg-bg-primary shrink-0">
      <div className="flex items-center gap-2">
        <span className="text-text-primary font-semibold text-lg mr-6">Lucid Lines</span>
        <nav className="flex items-center gap-1">
          {tabs.map((tab) => {
            const active = tab.to === '/' ? location.pathname === '/' : location.pathname.startsWith(tab.to);
            return (
              <Link
                key={tab.to}
                to={tab.to}
                className={cn(
                  'px-3 py-1.5 text-sm rounded-md transition-colors',
                  active ? 'text-text-primary underline underline-offset-4 decoration-accent' : 'text-text-secondary hover:text-text-primary',
                )}
              >
                {tab.label}
              </Link>
            );
          })}
        </nav>
      </div>
      <div className="flex items-center gap-3">
        <button className="px-4 py-1.5 rounded-lg bg-accent text-gray-900 text-sm font-medium hover:bg-accent-hover transition-colors">
          + New Project
        </button>
        <div className="w-8 h-8 rounded-full bg-bg-tertiary border border-border flex items-center justify-center text-xs text-text-muted">
          U
        </div>
      </div>
    </header>
  );
}
