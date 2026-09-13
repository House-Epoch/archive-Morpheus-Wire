import type { ProductionDiagnostic } from '../services/api';

// Diagnostic presence is evidence of a stop, never permission to dispatch.
export function productionRecoveryAction(diagnostic?: ProductionDiagnostic | null) {
  if (!diagnostic) return null;
  const resolution = diagnostic.resolution;
  if (resolution?.action === 'review_production_plan') return 'review_plan';
  if (resolution && resolution.action !== 'operator_attention') {
    const stages: Record<string, readonly string[]> = {
      resume_authorized_contract_repair: ['frames', 'clips'],
      resume_saved_work: ['frames', 'clips'],
      resume_authorized_replacement: ['prepare', 'frames', 'clips'],
      resume_authorized_look_repair: ['prepare'],
      resume_authorized_coverage_repair: ['prepare'],
      resume_verified_frame_context: ['frames'],
    };
    if (stages[resolution.action]?.includes(resolution.stage)) return 'resume';
  }
  if (diagnostic.replacement) return 'review_replacement';
  return 'operator_attention';
}
