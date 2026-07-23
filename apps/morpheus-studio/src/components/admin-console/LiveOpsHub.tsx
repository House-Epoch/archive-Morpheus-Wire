import { useState } from 'react';
import type { SupabaseClient } from '@supabase/supabase-js';
import { OperationsHub } from './OperationsHub';
import { SystemHealthHub } from './SystemHealthHub';

type LiveOpsTab = 'operations' | 'system_health';

/** Live Ops section — merges the former Operations and System Health tabs
 * under one sidebar entry (admin console redesign §2.3). */
export function LiveOpsHub({
  accessToken,
  supabaseClient,
  initialTab = 'operations',
}: {
  accessToken: string | null;
  supabaseClient: SupabaseClient | null;
  initialTab?: LiveOpsTab;
}) {
  const [tab, setTab] = useState<LiveOpsTab>(initialTab);
  return (
    <div>
      <div className="admin-console-section-tabs">
        <button
          type="button"
          className={tab === 'operations' ? 'is-active' : ''}
          onClick={() => setTab('operations')}
        >
          Jobs & queue
        </button>
        <button
          type="button"
          className={tab === 'system_health' ? 'is-active' : ''}
          onClick={() => setTab('system_health')}
        >
          System health
        </button>
      </div>
      {tab === 'operations'
        ? <OperationsHub accessToken={accessToken} supabaseClient={supabaseClient} />
        : <SystemHealthHub accessToken={accessToken} />}
    </div>
  );
}
