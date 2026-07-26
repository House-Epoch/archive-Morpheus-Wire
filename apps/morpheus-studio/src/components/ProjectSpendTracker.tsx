import { useEffect, useMemo, useState } from 'react';
import { Wallet } from 'lucide-react';
import { getUsageHistory, type UsageJobEntry } from '../lib/economyApi';
import { formatCredits, sumProjectCredits } from '../lib/projectSpend';
import { getApiAccessToken } from '../services/api';

const REFRESH_VISIBLE_MS = 30_000;
const USAGE_PAGE_LIMIT = 100;

interface ProjectSpendTrackerProps {
  projectId: string;
  projectName?: string | null;
  onClick?(): void;
}

/**
 * Project-studio spend tracker: running total of credits spent on this project
 * (settled/held charges, else estimated from token/API cost × markup).
 */
export function ProjectSpendTracker({
  projectId,
  projectName,
  onClick,
}: ProjectSpendTrackerProps) {
  const [jobs, setJobs] = useState<UsageJobEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const normalizedProjectId = String(projectId || '').trim();

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    if (!normalizedProjectId) {
      return;
    }

    const tick = async () => {
      const token = getApiAccessToken();
      if (!token) {
        if (!cancelled) {
          setJobs([]);
          setLoading(false);
        }
        return;
      }
      const history = await getUsageHistory(
        { accessToken: token, signal: controller.signal },
        { limit: USAGE_PAGE_LIMIT },
      ).catch(() => null);
      if (cancelled) return;
      setJobs(Array.isArray(history?.jobs) ? history.jobs : []);
      setLoading(false);
    };

    void tick();
    const onFocus = () => void tick();
    const interval = window.setInterval(() => void tick(), REFRESH_VISIBLE_MS);
    window.addEventListener('focus', onFocus);
    window.addEventListener('morpheus:economy-refresh', onFocus);
    // Pipeline job completion often posts this event after spend settles.
    window.addEventListener('morpheus:pipeline-refresh', onFocus);

    return () => {
      cancelled = true;
      controller.abort();
      window.clearInterval(interval);
      window.removeEventListener('focus', onFocus);
      window.removeEventListener('morpheus:economy-refresh', onFocus);
      window.removeEventListener('morpheus:pipeline-refresh', onFocus);
    };
  }, [normalizedProjectId]);

  const visibleJobs = useMemo(
    () => (normalizedProjectId ? jobs : []),
    [jobs, normalizedProjectId],
  );
  const visibleLoading = Boolean(normalizedProjectId) && loading;
  const total = useMemo(
    () => sumProjectCredits(visibleJobs, normalizedProjectId),
    [visibleJobs, normalizedProjectId],
  );
  const jobCount = useMemo(() => {
    return visibleJobs.filter((job) => String(job.project_id || '') === normalizedProjectId).length;
  }, [visibleJobs, normalizedProjectId]);

  const label = visibleLoading ? '…' : formatCredits(total);
  const name = (projectName || 'Project').trim() || 'Project';
  const title = `${formatCredits(total, 2)} credits spent on ${name} across ${jobCount} pipeline job${jobCount === 1 ? '' : 's'}`;

  const className = [
    'nav-project-spend',
    total > 0 ? 'has-spend' : '',
    visibleLoading ? 'is-loading' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const content = (
    <>
      <span className="nav-project-spend-icon" aria-hidden="true">
        <Wallet size={14} className="nav-project-spend-wallet-icon" />
      </span>
      <span className="nav-project-spend-value" data-testid="nav-project-spend-total">
        {label}
        <span className="nav-project-spend-unit">cr</span>
        <span className="nav-project-spend-used">used</span>
      </span>
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        className={className}
        data-testid="nav-project-spend"
        title={title}
        aria-label={`${title}. Open usage details.`}
        onClick={onClick}
      >
        {content}
      </button>
    );
  }

  return (
    <span className={className} data-testid="nav-project-spend" title={title} aria-label={title}>
      {content}
    </span>
  );
}
