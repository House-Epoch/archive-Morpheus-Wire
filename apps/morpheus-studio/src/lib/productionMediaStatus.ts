import type { ProductionMediaStatus } from '../types';

export function productionMediaLabel(status?: ProductionMediaStatus): string {
  return status ? {
    planned: 'Planned',
    generated: 'Generated',
    awaiting_review: 'Awaiting review',
    examining: 'Examining generated result',
    repair_requested: 'Repair requested',
    approval_recorded: 'Approval recorded',
    accepted: 'Accepted',
  }[status] : '';
}
