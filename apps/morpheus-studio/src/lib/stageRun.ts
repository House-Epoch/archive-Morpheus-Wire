import { useEffect, useState } from 'react';

/** Fired by the director chat whenever a pipeline stage starts or stops. */
export const STAGE_RUN_EVENT = 'morpheus:local-outline-run-state';

export interface StageRunDetail {
  active: boolean;
  stage?: string;
}

export function announceStageRun(detail: StageRunDetail) {
  window.dispatchEvent(new CustomEvent<StageRunDetail>(STAGE_RUN_EVENT, { detail }));
}

/** The stage running right now, or null. */
export function useStageRun(): string | null {
  const [stage, setStage] = useState<string | null>(null);
  useEffect(() => {
    const onRunState = (event: Event) => {
      const detail = (event as CustomEvent<StageRunDetail>).detail;
      setStage(detail?.active ? detail.stage || 'world' : null);
    };
    window.addEventListener(STAGE_RUN_EVENT, onRunState);
    return () => window.removeEventListener(STAGE_RUN_EVENT, onRunState);
  }, []);
  return stage;
}
