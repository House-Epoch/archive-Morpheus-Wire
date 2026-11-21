export type QuietHours = {enabled: boolean; start: string; end: string};
export type NotificationPrefs = {
  production_completed: boolean;
  operation_failed: boolean;
  product_updates: boolean;
  approvals_requested: boolean;
  change_propagation_done: boolean;
  budget_thresholds: boolean;
  email_enabled: boolean;
  quiet_hours: QuietHours;
  batching: 'immediate' | 'hourly' | 'daily';
};

export type NotificationKind =
  | 'operation_completed'
  | 'operation_attention'
  | 'operation_cancelled'
  | 'product_update'
  | 'approval_requested'
  | 'change_propagation'
  | 'budget_threshold';

export function preferenceAllows(prefs: NotificationPrefs, kind: NotificationKind): boolean {
  if (kind === 'operation_completed') return prefs.production_completed;
  if (kind === 'operation_attention' || kind === 'operation_cancelled') return prefs.operation_failed;
  if (kind === 'product_update') return prefs.product_updates;
  if (kind === 'approval_requested') return prefs.approvals_requested;
  if (kind === 'change_propagation') return prefs.change_propagation_done;
  if (kind === 'budget_threshold') return prefs.budget_thresholds;
  return false;
}

function minutes(hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
}

export function emailCopyAllowed(prefs: NotificationPrefs, now: Date, timeZone = 'UTC'): boolean {
  return prefs.email_enabled && !inQuietHours(prefs, now, timeZone);
}

export function inQuietHours(prefs: NotificationPrefs, now: Date, timeZone = 'UTC'): boolean {
  if (!prefs.quiet_hours.enabled) return false;
  const parts = new Intl.DateTimeFormat('en-GB', {timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'}).formatToParts(now);
  const hour = Number(parts.find(p => p.type === 'hour')?.value ?? 0);
  const minute = Number(parts.find(p => p.type === 'minute')?.value ?? 0);
  const t = hour * 60 + minute;
  const start = minutes(prefs.quiet_hours.start);
  const end = minutes(prefs.quiet_hours.end);
  return start <= end ? t >= start && t < end : t >= start || t < end;
}

export function computeDeliverAt(prefs: NotificationPrefs, now: Date, timeZone = 'UTC'): Date {
  let deliver = new Date(now);
  if (inQuietHours(prefs, now, timeZone)) {
    const end = minutes(prefs.quiet_hours.end);
    const local = new Date(now.toLocaleString('en-US', {timeZone}));
    const candidate = new Date(local);
    candidate.setHours(Math.floor(end / 60), end % 60, 0, 0);
    if (candidate <= local) candidate.setDate(candidate.getDate() + 1);
    const offset = candidate.getTime() - local.getTime();
    deliver = new Date(now.getTime() + offset);
  }
  if (prefs.batching === 'hourly') {
    const hour = new Date(deliver);
    hour.setMinutes(0, 0, 0);
    hour.setHours(hour.getHours() + 1);
    if (hour > deliver) deliver = hour;
  } else if (prefs.batching === 'daily') {
    const day = new Date(deliver);
    day.setHours(8, 0, 0, 0);
    if (day <= deliver) day.setDate(day.getDate() + 1);
    deliver = day;
  }
  return deliver;
}
