import { Link } from 'react-router-dom';
import { useAppStore } from '../../stores/app-store';

export function TopBar() {
  const { activeProjectName } = useAppStore();

  return (
    <header className="flex items-center justify-between h-14 px-4 border-b border-border bg-bg-primary shrink-0">
      <div className="flex items-center gap-4">
        <Link to="/" className="text-text-secondary hover:text-text-primary text-sm transition-colors">
          &lt; Lucid Lines
        </Link>
        {activeProjectName && (
          <h1 className="text-text-primary font-semibold">{activeProjectName}</h1>
        )}
      </div>
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-full bg-bg-tertiary border border-border flex items-center justify-center text-xs text-text-muted">
          U
        </div>
      </div>
    </header>
  );
}
