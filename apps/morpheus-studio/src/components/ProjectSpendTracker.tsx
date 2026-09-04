import { useEffect, useState } from 'react';
import { Wallet } from 'lucide-react';
import { getProjectCreditSpend, type ProjectCreditSpend } from '../lib/economyApi';
import { formatCredits } from '../lib/projectSpend';
import { getApiAccessToken } from '../services/api';

const REFRESH_VISIBLE_MS = 30_000;

interface ProjectSpendTrackerProps {
  projectId: string;
  projectName?: string | null;
  onClick?(): void;
}

/**
 * Project-studio spend tracker: running net of every wallet transaction
 * attributed to this project. Usage-job pagination never affects this total.
 */
export function ProjectSpendTracker({
  projectId,
  projectName,
  onClick,
}: ProjectSpendTrackerProps) {
  const [spend, setSpend] = useState<ProjectCreditSpend | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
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
          setSpend(null);
          setFailed(true);
          setLoading(false);
        }
        return;
      }
      try {
        const result = await getProjectCreditSpend(normalizedProjectId, {
          accessToken: token,
          signal: controller.signal,
        });
        if (cancelled) return;
        setSpend(result);
        setFailed(false);
      } catch {
        if (cancelled) return;
        setSpend(null);
        setFailed(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void tick();
    const onFocus = () => void tick();
    const interval = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void tick();
    }, REFRESH_VISIBLE_MS);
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

  const visibleLoading = Boolean(normalizedProjectId) && loading;
  const total = Math.max(0, Number(spend?.net_credits) || 0);
  const transactionCount = Math.max(0, Number(spend?.transaction_count) || 0);

  const label = visibleLoading ? '…' : failed ? '—' : formatCredits(total);
  const name = (projectName || 'Project').trim() || 'Project';
  const title = failed
    ? `Credit use is unavailable for ${name}. It will retry automatically.`
    : `${formatCredits(total, 2)} credits used on ${name} across ${transactionCount} wallet transaction${transactionCount === 1 ? '' : 's'}`;

  const className = [
    'nav-project-spend',
    total > 0 ? 'has-spend' : '',
    visibleLoading ? 'is-loading' : '',
    failed ? 'is-error' : '',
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
