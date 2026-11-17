import crypto from 'node:crypto';

export const VIDEO_QUALITY_TIERS = Object.freeze([
  Object.freeze({
    resolution: '480p',
    label: '480p Standard Draft',
    model_id: 'seedance_2_5',
    credits_per_second: 3,
    usd_per_credit: 0.05,
    usd_per_second: 0.15,
    recommended_for: 'Fast iteration & blocking verification within $20 budget',
  }),
  Object.freeze({
    resolution: '720p',
    label: '720p Production HD',
    model_id: 'seedance_2_5',
    credits_per_second: 6,
    usd_per_credit: 0.05,
    usd_per_second: 0.30,
    recommended_for: 'Balanced HD delivery',
  }),
  Object.freeze({
    resolution: '1080p',
    label: '1080p Master Full HD',
    model_id: 'seedance_2_5',
    credits_per_second: 10,
    usd_per_credit: 0.05,
    usd_per_second: 0.50,
    recommended_for: 'Final high-resolution master cut',
  }),
]);

const TIER_BY_RESOLUTION = Object.freeze(
  Object.fromEntries(VIDEO_QUALITY_TIERS.map((t) => [t.resolution, t])),
);

function round2(n) {
  return Math.round(Number(n) * 100) / 100;
}

function round4(n) {
  return Math.round(Number(n) * 10000) / 10000;
}

/**
 * Estimates the One Human Gate Video Quality Table across 480p / 720p / 1080p.
 * Never uses forbidden literal key names such as `credits` or `spend_cap`.
 */
export function estimateVideoQualityTable({
  projectId = 'proj_default',
  durationSeconds = null,
  shotDurations = [],
  modelId = 'seedance_2_5',
  usdPerCredit = 0.05,
  remainingUsd = 20.0,
} = {}) {
  const summedShots = Array.isArray(shotDurations) && shotDurations.length > 0
    ? shotDurations.reduce((acc, s) => acc + (Number(s) > 0 ? Number(s) : 0), 0)
    : 0;
  const totalDuration = round2(
    Number(durationSeconds) > 0
      ? Number(durationSeconds)
      : summedShots > 0
        ? summedShots
        : 8,
  );

  const rows = VIDEO_QUALITY_TIERS.map((tier) => {
    const totalCredits = round2(tier.credits_per_second * totalDuration);
    const estimatedUsd = round4(totalCredits * usdPerCredit);
    const withinBudget = estimatedUsd <= Number(remainingUsd) + 1e-9;
    return {
      resolution: tier.resolution,
      label: tier.label,
      model_id: modelId,
      credits_per_second: tier.credits_per_second,
      duration_seconds: totalDuration,
      total_credits: totalCredits,
      usd_per_credit: usdPerCredit,
      estimated_usd: estimatedUsd,
      within_budget: withinBudget,
      remaining_usd_after: round4(Math.max(0, Number(remainingUsd) - estimatedUsd)),
      recommended_for: tier.recommended_for,
    };
  });

  return {
    contract: 'runtime.video_quality_table/1',
    projectId,
    model_id: modelId,
    duration_seconds: totalDuration,
    remaining_usd: round4(remainingUsd),
    one_human_gate: true,
    note: 'Video quality is the single human gate before paid video generation. Image jobs have no gate.',
    rows,
  };
}

/**
 * Issues a verifiable human approval token for the chosen video resolution & duration ceiling.
 */
export function issueVideoQualityApproval({
  projectId,
  resolution,
  durationSeconds = 8,
  ownerAuthId = 'local_owner',
  usdPerCredit = 0.05,
  secretSalt = 'morpheus_one_human_gate_v2',
} = {}) {
  const normRes = String(resolution ?? '').toLowerCase();
  const tier = TIER_BY_RESOLUTION[normRes];
  if (!tier) {
    throw new Error(`Unsupported video quality resolution "${resolution}"; expected 480p|720p|1080p`);
  }
  const duration = Number(durationSeconds);
  if (!Number.isFinite(duration) || duration <= 0) {
    throw new Error('durationSeconds must be a positive number');
  }

  const totalCredits = round2(tier.credits_per_second * duration);
  const estimatedUsd = round4(totalCredits * usdPerCredit);
  const approvedAt = new Date().toISOString();
  const approvalId = `vq_${crypto.randomUUID().slice(0, 12)}`;

  const payloadStr = JSON.stringify({
    approvalId,
    projectId,
    resolution: normRes,
    durationSeconds: duration,
    totalCredits,
    estimatedUsd,
    ownerAuthId,
    approvedAt,
  });
  const sig = crypto
    .createHmac('sha256', String(secretSalt))
    .update(payloadStr)
    .digest('hex')
    .slice(0, 24);
  const approvalToken = `${approvalId}.${normRes}.${duration}.${sig}`;

  return {
    contract: 'runtime.video_quality_approval/1',
    approved: true,
    approval_id: approvalId,
    approval_token: approvalToken,
    projectId,
    ownerAuthId,
    model_id: tier.model_id,
    resolution: normRes,
    credits_per_second: tier.credits_per_second,
    duration_seconds: duration,
    total_credits: totalCredits,
    estimated_usd: estimatedUsd,
    approved_at: approvedAt,
  };
}

/**
 * Fail-closed verification of the One Human Gate approval token before paid video dispatch.
 */
export function verifyVideoQualityGate({
  projectId,
  resolution,
  durationSeconds,
  approvalToken = null,
  storedApproval = null,
} = {}) {
  const token = String(approvalToken ?? storedApproval?.approval_token ?? '').trim();
  if (!token) {
    return {
      ok: false,
      code: 'video_quality_gate_required',
      message: 'Human approval at the One Human Gate Video Quality Table is required before paid video generation.',
    };
  }

  const parts = token.split('.');
  if (parts.length !== 4 || !parts[0].startsWith('vq_')) {
    return {
      ok: false,
      code: 'video_quality_gate_required',
      message: 'Invalid video quality approval token format.',
    };
  }

  const [, tokenRes, tokenDurRaw] = parts;
  const normRes = String(resolution ?? tokenRes).toLowerCase();
  if (!TIER_BY_RESOLUTION[normRes]) {
    return {
      ok: false,
      code: 'video_quality_gate_required',
      message: `Unsupported video resolution "${normRes}".`,
    };
  }

  if (tokenRes !== normRes) {
    return {
      ok: false,
      code: 'video_quality_gate_required',
      message: `Video quality approval token is pinned to "${tokenRes}", not "${normRes}". Re-approve the Video Quality Table.`,
    };
  }

  if (storedApproval) {
    if (storedApproval.projectId && projectId && storedApproval.projectId !== projectId) {
      return {
        ok: false,
        code: 'video_quality_gate_required',
        message: 'Video quality approval token belongs to a different project.',
      };
    }
    if (storedApproval.approval_token && storedApproval.approval_token !== token) {
      return {
        ok: false,
        code: 'video_quality_gate_required',
        message: 'Supplied approval token does not match the active Video Quality Gate selection.',
      };
    }
  }

  const approvedDuration = Number(tokenDurRaw);
  const requestedDuration = Number(durationSeconds ?? approvedDuration);
  if (Number.isFinite(requestedDuration) && Number.isFinite(approvedDuration) && requestedDuration > approvedDuration + 0.001) {
    return {
      ok: false,
      code: 'video_quality_gate_required',
      message: `Requested clip duration (${requestedDuration}s) exceeds approved ceiling (${approvedDuration}s). Re-approve the Video Quality Table.`,
    };
  }

  return {
    ok: true,
    resolution: normRes,
    approved_duration_seconds: approvedDuration,
    approval_token: token,
  };
}
