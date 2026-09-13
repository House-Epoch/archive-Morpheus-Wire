/** @vitest-environment jsdom */
import '@testing-library/jest-dom/vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import API, { type ProductionRun, type ProductionReview } from '../services/api';
import { ProductionRunModal } from './ProductionRunModal';

const run = { run_id: 'run-1', version: 2, status: 'ready', context_reference: {}, context: {
  format: 'ms.director_runtime/v1', mode: 'ms.director', project_id: 'project-1', authoring_revision: 'revision-1',
  revision_stamp: { board_revision: 'board-1' }, review_policy: 'human_every_frame', refs: {}, prerequisites: [],
} } satisfies ProductionRun;
const candidate: ProductionReview = { id: 'review-1', run_id: 'run-1', stage: 'frames', target_id: 'frame-1',
  revision_stamp: { board_revision: 'board-1' }, candidate_reference: {}, decision: 'pending', reviewer_user_id: null,
  reason: null, preview_url: 'https://storage.example/image.png', current: true,
  observation: { summary: 'Visible frame summary', differences: [], uncertainties: ['Hand partially hidden'], facts: [], recommendation: 'review' } };
const show = () => render(<ProductionRunModal projectId="project-1" stage="frames" onClose={vi.fn()} onChanged={vi.fn()} />);

beforeEach(() => { vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run: null }); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe('production approval behavior', () => {
  it('shows the latest machine look repair without asking for another approval', async () => {
    const automaticRun = { ...run, context: { ...run.context, review_policy: 'automatic_clear' as const } };
    const older = { ...candidate, stage: 'look' as const, machine_managed: true, target_id: 'old-look' };
    const latest: ProductionReview = { ...older, id: 'new-look', target_id: 'latest-look',
      visual_bible: { bible_id: 'latest-look', values: { medium: 'Natural daylight' }, overrides: [], locks: [],
        reference_artifact_ids: [], unresolved_decisions: [] },
      look_preflight: { valid: false, issues: [{ message: 'Conflicting scene override' }] } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: automaticRun });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: automaticRun, budget: {}, reviews: [older, latest] });
    const decide = vi.spyOn(API.productionRuns, 'review');
    show();
    await screen.findByText('Natural daylight');
    expect(screen.queryByText('old-look')).toBeNull();
    expect(screen.getByText('The worker applies focused repairs within the stored limits.')).toBeInTheDocument();
    expect(screen.queryByText(/Another preparation call requires your approval/)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Approve visual bible' })).toBeNull();
    expect(decide).not.toHaveBeenCalled();
  });
  it.each(['frames', 'clips'] as const)('resumes exact saved %s work once without approving a new render', async stage => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [
      { ...candidate, stage: 'look', current: false, machine_managed: true },
    ], diagnostic: {
      job_id: 'original-job', message: 'Morpheus saved this request. Resume retrieves the same result.',
      resolution: { action: 'resume_saved_work', stage, attempt_ids: ['original-attempt'] },
    } });
    let finish!: (value: { status: string }) => void;
    const approve = vi.spyOn(API.productionRuns, 'approveStage').mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    const close = vi.fn();
    // The selected tab cannot redirect this recovery to a different paid lane.
    render(<ProductionRunModal projectId="project-1" stage={stage === 'frames' ? 'clips' : 'frames'} onClose={close} onChanged={vi.fn()} />);
    const button = await screen.findByRole('button', { name: 'Resume saved work' });
    expect(screen.getByText('Morpheus saved this request. Resume retrieves the same result.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Continue generating' })).toBeNull();
    expect(screen.queryByText('The exact authored inputs are ready.')).toBeNull();
    fireEvent.click(button); fireEvent.click(button);
    expect(button).toBeDisabled();
    await waitFor(() => expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', run, stage));
    finish({ status: 'queued' });
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
  });

  it.each([undefined, { action: 'operator_attention' as const }])('blocks unknown diagnostics without a paid-approval fallback (%s)', async resolution => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
      job_id: 'job-1', message: resolution ? 'Morpheus needs to resolve this production issue.' : 'raw SupabaseRequestError private', resolution,
    } });
    const approve = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    await screen.findByText('Production needs attention');
    expect(screen.queryByRole('button', { name: /Continue generating|Approve preparation|Retry rejected take|Resume saved work/ })).toBeNull();
    expect(screen.queryByText('The exact authored inputs are ready.')).toBeNull();
    expect(screen.queryByText(/raw SupabaseRequestError/)).toBeNull();
    expect(approve).not.toHaveBeenCalled();
  });

  it('offers no paid action when the full run diagnostic read fails after current-run lookup', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockRejectedValue(new Error('Production state unavailable.'));
    const approve = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    await screen.findByText('Production state unavailable.');
    expect(screen.queryByRole('button', { name: /Continue generating|Approve preparation|Retry rejected take|Resume saved work/ })).toBeNull();
    expect(approve).not.toHaveBeenCalled();
  });

  it('preserves a classified capacity explanation as text without granting another paid request', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    const message = 'Still observation requires 15 images; the approved limit is 14. <script>fixture</script>';
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
      job_id: 'job-1', message, resolution: { action: 'operator_attention' },
    } });
    show();
    expect(await screen.findByText(message)).toBeVisible();
    expect(document.querySelector('script')).toBeNull();
    expect(screen.queryByRole('button', { name: /Continue generating|Resume saved work/ })).toBeNull();
  });

  it('does not interpret an unknown future resolution as an authorized replacement', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
      job_id: 'job-1', message: 'raw unknown future reason',
      resolution: { action: 'unknown_future_action', stage: 'frames' },
    } } as unknown as Awaited<ReturnType<typeof API.productionRuns.get>>);
    show();
    await screen.findByText('Production needs attention');
    expect(screen.queryByRole('button', { name: /Continue generating|Resume saved work|Resume authorized replacement/ })).toBeNull();
    expect(screen.queryByText('raw unknown future reason')).toBeNull();
  });

  it.each([
    ['resume_authorized_replacement', 'Resume authorized replacement', 'prepare'],
    ['resume_authorized_look_repair', 'Resume visual repair', 'prepare'],
    ['resume_authorized_coverage_repair', 'Resume coverage repair', 'prepare'],
    ['resume_authorized_contract_repair', 'Resume Director repair', 'frames'],
    ['resume_verified_frame_context', 'Resume frame generation', 'frames'],
  ] as const)('resumes %s without authorizing a second replacement', async (action, label, stage) => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
      job_id: 'job-1', message: 'A separate replacement is already authorized.',
      resolution: { action, stage },
    } });
    const approve = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    const replace = vi.spyOn(API.productionRuns, 'authorizeReplacement');
    show();
    fireEvent.click(await screen.findByRole('button', { name: label }));
    await waitFor(() => expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', run, stage));
    expect(replace).not.toHaveBeenCalled();
  });

  it.each([
    ['frames', 'look', true],
    ['clips', 'look', true],
    ['frames', 'clips', true],
    ['clips', 'frames', true],
    ['frames', 'frames', false],
    ['clips', 'clips', false],
  ] as const)('ignores rejected %s-stage history from %s (current=%s)', async (stage, reviewStage, current) => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [
      { ...candidate, stage: reviewStage, current, decision: 'rejected' },
    ] });
    const approve = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    const decide = vi.spyOn(API.productionRuns, 'review');
    render(<ProductionRunModal projectId="project-1" stage={stage} onClose={vi.fn()} onChanged={vi.fn()} />);
    const button = await screen.findByRole('button', { name: 'Continue generating' });
    expect(screen.queryByRole('button', { name: 'Retry rejected take' })).toBeNull();
    expect(screen.queryByText(/A take was rejected/)).toBeNull();
    fireEvent.click(button);
    await waitFor(() => expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', run, stage));
    expect(decide).not.toHaveBeenCalled();
  });

  it.each(['frames', 'clips'] as const)('preserves the current rejected %s take retry', async stage => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [
      { ...candidate, stage, current: true, decision: 'rejected' },
    ] });
    const approve = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    render(<ProductionRunModal projectId="project-1" stage={stage} onClose={vi.fn()} onChanged={vi.fn()} />);
    const button = await screen.findByRole('button', { name: 'Retry rejected take' });
    expect(screen.getByText(/A take was rejected/)).toBeVisible();
    fireEvent.click(button);
    await waitFor(() => expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', run, stage));
  });

  it('keeps preparation separate after a rejected visual draft', async () => {
    const preparing = { ...run, status: 'pending_preparation' as const };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: preparing });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: preparing, budget: {}, reviews: [
      { ...candidate, stage: 'look', current: true, decision: 'rejected' },
    ] });
    const approve = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    show();
    const button = await screen.findByRole('button', { name: 'Continue preparation' });
    expect(screen.queryByText(/A take was rejected/)).toBeNull();
    fireEvent.click(button);
    await waitFor(() => expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', preparing, 'prepare'));
  });

  it.each([
    [undefined, false], ['provider_response_unavailable', false], ['provider_response_unavailable', true],
  ] as const)('requires liability acknowledgment for %s with historical review=%s and authorizes once before queueing', async (failureKind, historicalReview) => {
    const recoveryRun = { ...run, context: { ...run.context, review_policy: 'automatic_clear' as const } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: recoveryRun });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: recoveryRun, budget: {}, reviews: historicalReview
      ? [{ ...candidate, stage: 'look', machine_managed: true, current: false }] : [], diagnostic: {
      job_id: 'job-1', message: 'The earlier request remains reserved.', replacement: { attempt_id: 'original-paid-1', stage: 'prepare', failure_kind: failureKind },
    } });
    const events: string[] = [];
    const replace = vi.spyOn(API.productionRuns, 'authorizeReplacement').mockImplementation(async () => {
      events.push('authorize'); return { replacement_attempt_id: 'replacement-1' };
    });
    const stage = vi.spyOn(API.productionRuns, 'approveStage').mockImplementation(async () => {
      events.push('queue'); return { status: 'queued' };
    });
    show();
    const approve = await screen.findByRole('button', { name: 'Authorize replacement and continue' });
    expect(approve).toBeDisabled();
    expect(screen.getByText('Production is paused. Your saved requests and generated media remain recorded.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Continue generating' })).toBeNull();
    fireEvent.change(screen.getByLabelText('Replacement request reason'), { target: { value: 'Use the repaired image transport; retain the earlier hold.' } });
    expect(approve).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: /I authorize a separate request/ }));
    fireEvent.click(approve); fireEvent.click(approve);
    await waitFor(() => expect(stage).toHaveBeenCalledOnce());
    expect(replace).toHaveBeenCalledExactlyOnceWith('project-1', recoveryRun, 'original-paid-1', 'Use the repaired image transport; retain the earlier hold.',
      ...(failureKind ? [failureKind] : []));
    expect(events).toEqual(['authorize', 'queue']);
    expect(stage).toHaveBeenCalledWith('project-1', recoveryRun, 'prepare');
  });

  it('does not queue a replacement when authorization fails', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
      job_id: 'job-1', message: 'The earlier request remains reserved.', replacement: { attempt_id: 'original-paid-1', stage: 'prepare' },
    } });
    vi.spyOn(API.productionRuns, 'authorizeReplacement').mockRejectedValue(new Error('The source revision changed.'));
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    await screen.findByLabelText('Replacement request reason');
    fireEvent.change(screen.getByLabelText('Replacement request reason'), { target: { value: 'Retry separately.' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /I authorize a separate request/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Authorize replacement and continue' }));
    await screen.findByText('The source revision changed.');
    expect(stage).not.toHaveBeenCalled();
  });

  it('keeps the older unavailable-story bootstrap response blocked without crashing', async () => {
    vi.spyOn(API.productionRuns, 'bootstrap').mockResolvedValue({ authoring_revision: 'revision-1',
      scenes: [], prerequisites: ['authored_story'] } as Awaited<ReturnType<typeof API.productionRuns.bootstrap>>);
    const create = vi.spyOn(API.productionRuns, 'create');
    show();
    expect(await screen.findByText('authored story')).toBeVisible();
    expect(screen.getByText('production setup response incomplete')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Generate' })).toBeDisabled();
    expect(create).not.toHaveBeenCalled();
  });

  it('shows missing server setup and cannot authorize or execute', async () => {
    vi.spyOn(API.productionRuns, 'bootstrap').mockResolvedValue({ authoring_revision: 'revision-1', scenes: [], scopes: [],
      prerequisites: ['server_executor_configuration'] });
    const create = vi.spyOn(API.productionRuns, 'create');
    show();
    expect(await screen.findByText('server executor configuration')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Generate' })).toBeDisabled();
    expect(create).not.toHaveBeenCalled();
  });

  it('starts sequential production without a budget or scene-allocation form', async () => {
    vi.spyOn(API.productionRuns, 'bootstrap').mockResolvedValue({ authoring_revision: 'revision-1',
      scenes: [{ scene_id: 'scene-1', title: 'Opening', scope: 'short-film' }], scopes: ['short-film'],
      prerequisites: [], tariff_revision: 'tariff-1', capability_revision: 'cap-1', desired_frame_count: 30 });
    const create = vi.spyOn(API.productionRuns, 'create').mockImplementation(async () => {
      vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run }); return run;
    });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [] });
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    await screen.findByText(/approximately 30 story frames/);
    expect(screen.queryByLabelText('Provider cost budget (USD)')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Opening target')).not.toBeInTheDocument();
    expect(screen.queryByText(/Authorize production budget/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Generate' }));
    await waitFor(() => expect(create).toHaveBeenCalledOnce());
    expect(create.mock.calls[0][1]).toEqual({ mode: 'ms.director', director_contract_version: 'storyatom.director_semantics/v2', run_id: expect.any(String),
      authoring_revision: 'revision-1', review_policy: 'automatic_clear', scope: 'short-film' });
    expect(stage).not.toHaveBeenCalled();
  });

  it('startFromProject creates a new run without a client plan', async () => {
    vi.spyOn(API.productionRuns, 'bootstrap').mockResolvedValue({ authoring_revision: 'revision-1',
      scenes: [{ scene_id: 'scene-1', title: 'Opening', scope: 'short-film' }], scopes: ['short-film'],
      prerequisites: [] });
    const create = vi.spyOn(API.productionRuns, 'create').mockResolvedValue(run);
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    await API.productionRuns.startFromProject('project-1', 'frames');
    expect(create).toHaveBeenCalledWith('project-1', expect.objectContaining({
      mode: 'ms.director', director_contract_version: 'storyatom.director_semantics/v2', authoring_revision: 'revision-1', review_policy: 'automatic_clear', scope: 'short-film',
    }));
    expect(stage).not.toHaveBeenCalled();
  });

  it('startFromProject continues an existing ready run at the owned next stage', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], next_stage: 'frames' });
    const stage = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    const create = vi.spyOn(API.productionRuns, 'create');
    await API.productionRuns.startFromProject('project-1', 'clips');
    expect(stage).toHaveBeenCalledWith('project-1', run, 'frames');
    expect(create).not.toHaveBeenCalled();
  });

  it('offers one audited current-budget amendment without rewriting approval amounts or separately queueing', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [candidate] });
    let resolve!: (value: Record<string, unknown>) => void;
    const amend = vi.spyOn(API.productionRuns, 'continueAutomatically').mockImplementation(() => new Promise(done => { resolve = done; }));
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    const create = vi.spyOn(API.productionRuns, 'create');
    const close = vi.fn();
    render(<ProductionRunModal projectId="project-1" stage="frames" onClose={close} onChanged={vi.fn()} />);
    const button = await screen.findByRole('button', { name: 'Continue automatically' });
    fireEvent.click(button); fireEvent.click(button);
    expect(button).toBeDisabled();
    await waitFor(() => expect(amend).toHaveBeenCalledOnce());
    expect(amend.mock.calls[0].slice(0, 2)).toEqual(['project-1', run]);
    expect(amend.mock.calls[0][3]).toContain('sequential Director');
    expect(stage).not.toHaveBeenCalled(); expect(create).not.toHaveBeenCalled();
    resolve({ resulting_version: 3 });
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
  });

  it('shows automatic production without adding another ordinary rendering approval', async () => {
    const automatic: ProductionRun = { ...run, context: { ...run.context, review_policy: 'automatic_clear' } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: automatic });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: automatic, budget: {}, reviews: [] });
    show();
    await screen.findByText('Sequential production is running.');
    expect(screen.queryByRole('button', { name: /Continue generating|Continue preparation|Continue automatically/ })).toBeNull();
    expect(screen.getByText(/You can inspect results or intervene/)).toBeVisible();
  });

  it.each(['blocked', 'recovering'] as const)('shows honest %s progress and preserves cancellation', async (status) => {
    const automatic: ProductionRun = { ...run, context: { ...run.context, review_policy: 'automatic_clear' } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: automatic });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run: automatic, budget: {}, reviews: [],
      execution: { automatic: true, stage: 'frames', status, message: status === 'blocked' ? 'Blocked: cloud operation failed' : 'Recovering original request',
        requires_user_action: status === 'blocked', lanes: {} } });
    show();
    await screen.findByText(status === 'blocked' ? 'Blocked: cloud operation failed' : 'Recovering original request');
    if (status === 'blocked') {
      expect(screen.queryByText(/production continues on the worker/)).toBeNull();
      expect(screen.getByText(/your saved results and reservations are retained/)).toBeVisible();
    } else {
      expect(screen.getByRole('button', { name: 'Stop production' })).toBeEnabled();
    }
    expect(screen.queryByRole('button', { name: /Approve take/ })).toBeNull();
  });

  it('requires actual preview and explicit review, then submits the exact take only once', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [candidate] });
    const review = vi.spyOn(API.productionRuns, 'review').mockResolvedValue({ ...candidate, decision: 'approved' });
    const stage = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
    show();
    await screen.findByText('Hand partially hidden');
    expect(screen.getByRole('checkbox')).toBeDisabled();
    fireEvent.load(screen.getByAltText('Generated take frame-1'));
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'I inspected the image; hidden hand is acceptable.' } });
    const approve = screen.getByRole('button', { name: 'Approve take and continue' });
    fireEvent.click(approve); fireEvent.click(approve);
    await waitFor(() => expect(stage).toHaveBeenCalledOnce());
    expect(review).toHaveBeenCalledExactlyOnceWith('project-1', candidate, 'approved', 'I inspected the image; hidden hand is acceptable.');
  });

  it('keeps an unloaded or failed candidate unapprovable', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [candidate] });
    show();
    fireEvent.error(await screen.findByAltText('Generated take frame-1'));
    expect(screen.getByRole('button', { name: 'Approve take and continue' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('Preview could not load');
  });

  it.each([
    ['xai', 'grok-imagine-video-1.5', 'xai_i2v_480p_native_v2', 'xAI'],
    ['replicate', 'bytedance/seedance-2.5', 'seedance_references_v2', 'Replicate'],
  ])('shows the exact %s renderer decision and escapes all visual instructions', async (provider, model, profile, label) => {
    const summary = 'Keep the held viewpoint. <script>untrusted()</script> & preserve the key.';
    const guidance = 'Use [Image1] for Mara.\nUse [Image2] for the key; do not add a closing anchor. <img src=x onerror="untrusted()">';
    const clip: ProductionReview = { ...candidate, stage: 'clips', target_id: 'clip-1',
      preview_url: 'https://storage.example/clip.mp4',
      renderer: { provider, model, request_profile_id: profile, route_id: 'exact-route', operation: 'reference_to_video' },
      video_direction: { format: 'ms.video-tools/2.0.0',
        selection: { route_id: 'exact-route', request_profile_id: profile, visual_input_mode: 'storyboard',
          board_artifact_id: 'exact-board-1', visual_guidance: guidance },
        envelope: { schema_version: '1.0.0', agent_role: 'video_director', context_id: 'context-1', status: 'ready',
          result: { clip_id: 'clip-1', decision_summary: summary }, missing_ids: [], errors: [], decision_summary: summary } } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [clip] });
    const decide = vi.spyOn(API.productionRuns, 'review');
    show();
    expect(await screen.findByText(`${model} (${label})`)).toBeVisible();
    expect(screen.getByText(`Profile: ${profile}`)).toBeVisible();
    expect(screen.getByText('Director’s explanation').nextElementSibling?.textContent).toBe(summary);
    expect(screen.getByText('How the visual inputs are used').parentElement?.querySelectorAll('p')[1].textContent).toBe(guidance);
    expect(screen.getByText('Storyboard: exact-board-1')).toBeVisible();
    const dialog = screen.getByRole('dialog');
    expect(dialog.querySelector('script')).toBeNull();
    expect(dialog.querySelector('img')).toBeNull();
    expect(dialog.querySelector('video')).toHaveAttribute('src', clip.preview_url);
    expect(screen.getByRole('checkbox')).toBeDisabled();
    expect(decide).not.toHaveBeenCalled();
  });

  it('shows exact catalog identities and missing plates; unresolved bible cannot be approved', async () => {
    const visual: ProductionReview = { ...candidate, stage: 'look', preview_url: undefined, observation: undefined,
      visual_bible: { bible_id: 'bible-1', values: { medium: 'Animation' }, overrides: [], locks: [],
        unresolved_decisions: ['Choose a final palette'], reference_artifact_ids: [], source_ids: ['cast-mara'] },
      component_names: { 'cast-mara': 'Mara' }, reference_previews: [{ artifact_id: 'plate-1', url: 'https://storage.example/plate.png' }],
      catalog: { entries: [{ entity_id: 'cast-mara', display_name: 'Mara', kind: 'cast', description: 'Existing protagonist', variants: [
        { variant_id: 'coat', component_ids: ['cast-mara'], identity_locks: ['Keep scar'], availability: 'reference_pending',
          assets: [{ artifact: { artifact_id: 'plate-1' }, role: 'identity', approval: 'pending' }] },
        { variant_id: 'hat', component_ids: ['cast-mara'], identity_locks: [], availability: 'text_only', assets: [] },
      ] }] } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [visual] });
    const decide = vi.spyOn(API.productionRuns, 'review').mockResolvedValue({ ...visual, decision: 'rejected' });
    show();
    expect((await screen.findAllByText('Components: Mara (cast-mara)'))[0]).toBeVisible();
    expect(screen.getByText(/1 variants without a usable reference/)).toBeVisible();
    expect(screen.getByText(/Reference image missing/)).toBeVisible();
    expect(screen.getByRole('checkbox')).toBeDisabled();
    fireEvent.load(screen.getByAltText('Mara coat identity reference'));
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'Resolve the palette first.' } });
    expect(screen.getByRole('button', { name: 'Approve visual bible' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Request visual changes' }));
    await waitFor(() => expect(decide).toHaveBeenCalledExactlyOnceWith('project-1', visual, 'rejected', 'Resolve the palette first.'));
  });

  it('shows exact semantic repair diagnostics as text and never approves or auto-enqueues an invalid look', async () => {
    const issue = 'Locked lighting conflicts with <script>approve()</script> and <img src=x onerror=pay()>.';
    const visual: ProductionReview = { ...candidate, stage: 'look', preview_url: undefined, observation: undefined,
      visual_bible: { bible_id: 'bible-1', values: { medium: 'Animation' }, overrides: [], locks: [],
        unresolved_decisions: [], reference_artifact_ids: [], source_ids: [] },
      look_preflight: { valid: false, bible_sha256: 'a'.repeat(64),
        issues: [{ code: 'LOOK_LOCKED', pointer: '/values/lighting_grammar', message: issue }] } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [visual] });
    const decide = vi.spyOn(API.productionRuns, 'review').mockResolvedValue({ ...visual, decision: 'rejected' });
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    expect(await screen.findByText('Visual preparation needs repair')).toBeVisible();
    expect(screen.getByText(issue)).toBeVisible();
    expect(screen.getByRole('dialog').querySelector('script, img')).toBeNull();
    await waitFor(() => expect(screen.getByRole('checkbox')).toBeEnabled());
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'Preserve the locked lamp and repair the conflicting override.' } });
    expect(screen.getByRole('button', { name: 'Approve visual bible' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Request visual changes' }));
    await waitFor(() => expect(decide).toHaveBeenCalledExactlyOnceWith('project-1', visual, 'rejected',
      'Preserve the locked lamp and repair the conflicting override.'));
    expect(stage).not.toHaveBeenCalled();
  });

  it('keeps SDK-valid look distinct from renderer capacity and escapes exact repair evidence', async () => {
    const issue = 'Look requires 11355 characters: <img src=x onerror=pay()>; limit 4096.';
    const visual: ProductionReview = { ...candidate, stage: 'look', preview_url: undefined, observation: undefined,
      visual_bible: { bible_id: 'bible-1', values: { medium: 'Animation' }, overrides: [], locks: [],
        unresolved_decisions: [], reference_artifact_ids: [], source_ids: [] },
      look_preflight: { valid: true, bible_sha256: 'a'.repeat(64), issues: [] },
      renderer_capacity: { applicable: true, available: true, blocked: true, bible_sha256: 'a'.repeat(64),
        complete_prompt_check_required: true, issues: [{ code: 'VISUAL_RENDERER_CAPACITY', pointer: '/values', message: issue }] } };
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [visual] });
    const decide = vi.spyOn(API.productionRuns, 'review').mockResolvedValue({ ...visual, decision: 'rejected' });
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    expect(await screen.findByText('Renderer capacity needs attention')).toBeVisible();
    expect(screen.getByText(/This is a minimum bound\. The complete clip prompt must also fit\./)).toBeVisible();
    expect(screen.getByText(issue)).toBeVisible();
    expect(screen.queryByText('Visual preparation needs repair')).toBeNull();
    expect(screen.getByRole('dialog').querySelector('script, img')).toBeNull();
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'Use concise equivalent values.' } });
    expect(screen.getByRole('button', { name: 'Approve visual bible' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Request visual changes' }));
    await waitFor(() => expect(decide).toHaveBeenCalledExactlyOnceWith('project-1', visual, 'rejected', 'Use concise equivalent values.'));
    expect(stage).not.toHaveBeenCalled();
  });

  it('requires a reason to end a plan and preserves a concrete unsettled-work error', async () => {
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run });
    vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [] });
    const end = vi.spyOn(API.productionRuns, 'close').mockRejectedValue(new Error('Existing provider requests must be reconciled first.'));
    const stage = vi.spyOn(API.productionRuns, 'approveStage');
    show();
    fireEvent.click(await screen.findByRole('button', { name: 'End production' }));
    const confirm = screen.getByRole('button', { name: 'Confirm end' });
    expect(confirm).toBeDisabled();
    expect(screen.getByText(/Prior outputs, reviews and charges remain/)).toBeVisible();
    fireEvent.change(screen.getByLabelText('Reason for ending this production'), { target: { value: 'Use newly supplied reference plates.' } });
    fireEvent.click(confirm); fireEvent.click(confirm);
    expect(await screen.findByRole('alert')).toHaveTextContent('reconciled first');
    expect(end).toHaveBeenCalledExactlyOnceWith('project-1', run, 'Use newly supplied reference plates.');
    expect(stage).not.toHaveBeenCalled();
  });
});
