import { z } from 'zod';
export const OperationControlSchema=z.object({expected_status:z.string().min(1).max(40)}).strict();
export const ReconciliationRequestSchema=z.object({note:z.string().trim().min(1).max(2000)}).strict();
export const NotificationReadSchema=z.object({notification_ids:z.array(z.string().uuid()).min(1).max(100)}).strict();
export type OperationControlState={status:string;job_status:string|null;provider_call_count:number;uncertain_provider_calls:number;cancel_requested:boolean};
export function operationControlAvailability(state:OperationControlState) {
 const terminal=['succeeded','failed','cancelled','superseded'].includes(state.status);
 return {
  cancel:!!state.job_status&&!terminal,
  pause:state.status==='queued'&&state.job_status==='queued'&&state.provider_call_count===0,
  resume:state.status==='paused'&&state.job_status==='blocked'&&state.provider_call_count===0&&!state.cancel_requested,
  reconcile:state.uncertain_provider_calls>0,
 };
}
