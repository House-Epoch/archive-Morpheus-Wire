import { describe, expect, it } from 'vitest';
import { customerCostUsd, customerMillicredits, executionMultiplier, parsePricingPolicy, productUpdateVisibleTo } from './pricing.js';
import { computeDeliverAt, emailCopyAllowed, inQuietHours, preferenceAllows, type NotificationPrefs } from './notification-delivery.js';
import { machineValidateClip } from './clip-validation.js';

const prefs = (over: Partial<NotificationPrefs> = {}): NotificationPrefs => ({
  production_completed: true, operation_failed: true, product_updates: false,
  approvals_requested: true, change_propagation_done: true, budget_thresholds: true,
  email_enabled: false, quiet_hours: {enabled: false, start: '22:00', end: '08:00'}, batching: 'immediate',
  ...over,
});

describe('typed commercial pricing', () => {
  it('encodes pack prices, one credit per cent, and applies the execution multiplier', () => {
    const policy = parsePricingPolicy({
      currency: 'USD', credit_list_usd: 0.01,
      plans: [{code: 'creator', multiplier: 1.2}, {code: 'pro', multiplier: 1.08}, {code: 'studio', multiplier: 1}],
      cogs: {railway_usd_per_month: 0, supabase_usd_per_month: 0},
    });
    expect(policy.plans.map(p => [p.code, p.price_usd, p.credits, p.multiplier])).toEqual([
      ['creator', 29, 1000, 1.2], ['pro', 79, 4000, 1.08], ['studio', 199, 12000, 1],
    ]);
    expect(executionMultiplier(policy, 'creator')).toBe(1.2);
    expect(customerCostUsd(1, 1.2)).toBe(1.2);
    expect(customerMillicredits(1, 1.2)).toBe(120_000);
    expect(policy.cogs.railway_monthly.measurement).toBe('unmeasured');
  });
  it('shows promoter-audience posts to promoters and staff, not to members-only', () => {
    expect(productUpdateVisibleTo('promoters', ['member'])).toBe(false);
    expect(productUpdateVisibleTo('promoters', ['member', 'promoter'])).toBe(true);
    expect(productUpdateVisibleTo('staff', ['it'])).toBe(true);
    expect(productUpdateVisibleTo('all', ['member'])).toBe(true);
  });
});

describe('notification preference enforcement', () => {
  it('reads quiet hours, batching delay, and each preference key', () => {
    expect(preferenceAllows(prefs({approvals_requested: false}), 'approval_requested')).toBe(false);
    expect(preferenceAllows(prefs(), 'approval_requested')).toBe(true);
    expect(preferenceAllows(prefs({change_propagation_done: false}), 'change_propagation')).toBe(false);
    expect(preferenceAllows(prefs({budget_thresholds: false}), 'budget_threshold')).toBe(false);
    const quiet = prefs({quiet_hours: {enabled: true, start: '22:00', end: '08:00'}});
    const late = new Date('2026-09-20T23:30:00Z');
    expect(inQuietHours(quiet, late, 'UTC')).toBe(true);
    expect(computeDeliverAt(quiet, late, 'UTC').getUTCHours()).toBe(8);
    const hourly = prefs({batching: 'hourly'});
    expect(computeDeliverAt(hourly, new Date('2026-09-20T10:15:00Z'), 'UTC').getUTCMinutes()).toBe(0);
    expect(emailCopyAllowed(prefs({email_enabled: true}), late, 'UTC')).toBe(true);
    expect(emailCopyAllowed(prefs({email_enabled: true, quiet_hours: {enabled: true, start: '22:00', end: '08:00'}}), late, 'UTC')).toBe(false);
    expect(emailCopyAllowed(prefs({email_enabled: false}), new Date('2026-09-20T12:00:00Z'), 'UTC')).toBe(false);
  });
});

describe('machine clip gate', () => {
  it('continues without a human accept when decode, duration, audio and constraints pass', () => {
    const ok = machineValidateClip({
      full_decode: true, native_audio: true, duration_delta_ticks: 0, generate_audio: true,
      prompt_forbids_music: true, dialogue_cue_count: 2, predecessor_required: false, predecessor_present: false,
    });
    expect(ok.continuation_eligible).toBe(true);
    expect(ok.review_required).toBe(false);
    expect(ok.dialogue_correctness).toBe('native_audio_with_cues');
  });
  it('fails closed when a mechanical check cannot pass', () => {
    expect(machineValidateClip({
      full_decode: true, native_audio: false, duration_delta_ticks: 0, generate_audio: true,
      prompt_forbids_music: true, dialogue_cue_count: 1, predecessor_required: false, predecessor_present: false,
    }).continuation_eligible).toBe(false);
    expect(machineValidateClip({
      full_decode: true, native_audio: true, duration_delta_ticks: 0, generate_audio: true,
      prompt_forbids_music: true, dialogue_cue_count: 0, predecessor_required: true, predecessor_present: false,
    }).machine_reasons).toContain('clip_predecessor_missing');
  });
});
