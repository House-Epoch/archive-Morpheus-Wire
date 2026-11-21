// CALL GOVERNOR (incident 2026-10-29: one local pregraph build fired 454 provider calls in bursts and kept firing on 401s).
// Re-exported from service/sa/hybrid/model-governor.mjs so hybrid and legacy pregraph share one governor contract.
export {
  GOVERNOR_DEFAULTS,
  BuildAbort,
  GovernorGaveUp,
  isAuthStatus,
  isRetryableStatus,
  backoffMs,
  createGovernor,
} from '../service/sa/hybrid/model-governor.mjs';
