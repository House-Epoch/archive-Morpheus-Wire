import { useEffect, useRef, useState } from 'react';
import type { SupabaseClient } from '@supabase/supabase-js';

export type StaffStreamStatus = 'connecting' | 'live' | 'fallback' | 'off';

/** Private staff Broadcast channel. Payloads are invalidations, never rows. */
export function useStaffPipelineStream(
  client: SupabaseClient | null,
  enabled: boolean,
  onInvalidation: () => void,
): StaffStreamStatus {
  const callbackRef = useRef(onInvalidation);
  const timerRef = useRef<number | null>(null);
  const [status, setStatus] = useState<StaffStreamStatus>('connecting');

  useEffect(() => {
    callbackRef.current = onInvalidation;
  }, [onInvalidation]);

  useEffect(() => {
    if (!client || !enabled) {
      return;
    }
    let active = true;
    let channel: ReturnType<SupabaseClient['channel']> | null = null;
    const invalidate = () => {
      if (timerRef.current != null) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => callbackRef.current(), 250);
    };
    const connect = async () => {
      try {
        await client.realtime.setAuth();
        if (!active) return;
        channel = client
          .channel('staff:pipeline', { config: { private: true } })
          .on('broadcast', { event: 'pipeline_job_changed' }, invalidate)
          .on('broadcast', { event: 'pipeline_event_created' }, invalidate)
          .on('broadcast', { event: 'pipeline_outbox_published' }, invalidate)
          .subscribe((next) => {
            if (next === 'SUBSCRIBED') setStatus('live');
            else if (next === 'CHANNEL_ERROR' || next === 'TIMED_OUT' || next === 'CLOSED') {
              setStatus('fallback');
            }
          });
      } catch {
        if (active) setStatus('fallback');
      }
    };
    void connect();

    return () => {
      active = false;
      if (timerRef.current != null) window.clearTimeout(timerRef.current);
      timerRef.current = null;
      if (channel) void client.removeChannel(channel);
    };
  }, [client, enabled]);

  return !client || !enabled ? 'off' : status;
}
