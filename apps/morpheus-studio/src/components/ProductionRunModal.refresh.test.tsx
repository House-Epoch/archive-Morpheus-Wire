/** @vitest-environment jsdom */
import '@testing-library/jest-dom/vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import API, { type ProductionReview, type ProductionRun } from '../services/api';
import { ProductionRunModal } from './ProductionRunModal';

const run: ProductionRun = { run_id: 'run-1', version: 2, status: 'ready', context_reference: {}, context: {
  format: 'ms.director_runtime/v1', mode: 'ms.director', project_id: 'project-1', authoring_revision: 'story-1',
  revision_stamp: { board_revision: 'board-1' }, review_policy: 'human_every_frame', refs: {}, prerequisites: [],
} };
const original: ProductionReview = { id: 'review-1', run_id: run.run_id, stage: 'frames', target_id: 'frame-1',
  revision_stamp: run.context.revision_stamp, candidate_reference: { artifact_id: 'candidate-1', content_hash: 'a'.repeat(64) },
  decision: 'pending', reviewer_user_id: null, reason: null, current: true, preview_url: 'https://storage.example/original?token=first' };
let review: ProductionReview;
let fail: boolean;
type Result = Awaited<ReturnType<typeof API.productionRuns.get>>;
const result = (): Result => ({ run, budget: {}, reviews: [{ ...review }] });
const flush = async () => { await act(async () => { await Promise.resolve(); }); };
const show = async () => { render(<ProductionRunModal projectId="project-1" stage="frames" onClose={vi.fn()} onChanged={vi.fn()} />); await flush(); };
const image = () => screen.getByRole('img', { name: /Generated take/ });
const approve = () => screen.getByRole('button', { name: 'Approve take and continue' });
const inspect = () => {
  fireEvent.load(image());
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'Keep the exact expression.' } });
};

beforeEach(() => {
  vi.useFakeTimers(); vi.setSystemTime(new Date('2026-09-06T20:00:00Z'));
  review = { ...original }; fail = false;
  vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run });
  vi.spyOn(API.productionRuns, 'get').mockImplementation(async () => {
    if (fail) throw new Error('Current production state unavailable');
    return result();
  });
  vi.spyOn(API.productionRuns, 'review').mockResolvedValue({ decision: 'approved' });
  vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({ status: 'queued' });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

it('polls owned summaries and renews access before five minutes without losing exact-review notes', async () => {
  await show(); inspect();
  review = { ...review, preview_url: 'https://storage.example/original?token=renewed' };
  await act(async () => { await vi.advanceTimersByTimeAsync(15_000); });
  expect(API.productionRuns.get).toHaveBeenLastCalledWith('project-1', run.run_id, true);
  expect(image()).toHaveAttribute('src', original.preview_url);
  await act(async () => { await vi.advanceTimersByTimeAsync(225_000); });
  expect(image()).toHaveAttribute('src', review.preview_url);
  expect(screen.getByLabelText('Review reason')).toHaveValue('Keep the exact expression.');
  expect(approve()).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Reject take' })).toBeDisabled();
  fireEvent.load(image());
  expect(approve()).toBeEnabled();
  expect(API.productionRuns.review).not.toHaveBeenCalled();
  expect(API.productionRuns.approveStage).not.toHaveBeenCalled();
});

it('refreshes on focus and keeps notes separate when the worker publishes another immutable review', async () => {
  await show(); inspect();
  review = { ...original, id: 'review-2', target_id: 'frame-2', candidate_reference: { artifact_id: 'candidate-2' } };
  fireEvent.focus(window); await flush();
  expect(screen.getByRole('img', { name: 'Generated take frame-2' })).toBeVisible();
  expect(screen.getByLabelText('Review reason')).toHaveValue('');
  expect(screen.getByRole('checkbox')).not.toBeChecked();
  review = { ...original };
  fireEvent.focus(window); await flush();
  expect(screen.getByLabelText('Review reason')).toHaveValue('Keep the exact expression.');
  expect(API.productionRuns.review).not.toHaveBeenCalled();
});

it('clears inspection on a later media error and blocks both decisions until renewed media loads and is inspected', async () => {
  await show(); inspect();
  expect(approve()).toBeEnabled();
  review = { ...original, preview_url: 'https://storage.example/original?token=repaired' };
  fireEvent.error(image()); await flush();
  expect(screen.getByRole('checkbox')).not.toBeChecked();
  expect(screen.getByLabelText('Review reason')).toHaveValue('Keep the exact expression.');
  expect(approve()).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Reject take' })).toBeDisabled();
  fireEvent.load(image());
  expect(screen.queryByText(/Preview could not load/)).toBeNull();
  expect(approve()).toBeDisabled();
  fireEvent.click(screen.getByRole('checkbox'));
  expect(approve()).toBeEnabled();
});

it('refuses a stale candidate after a fresh read even when its old pixels were inspected', async () => {
  await show(); inspect();
  review = { ...original, candidate_reference: { artifact_id: 'candidate-new', content_hash: 'b'.repeat(64) } };
  fireEvent.click(approve()); await flush();
  expect(API.productionRuns.get).toHaveBeenCalledWith('project-1', run.run_id, true);
  expect(API.productionRuns.review).not.toHaveBeenCalled();
  expect(API.productionRuns.approveStage).not.toHaveBeenCalled();
  expect(screen.getByText(/This review changed/)).toBeVisible();
  expect(screen.getByRole('checkbox')).not.toBeChecked();
});

it('refuses a review already decided elsewhere without requesting another stage', async () => {
  await show(); inspect(); review = { ...original, decision: 'approved' };
  fireEvent.click(approve()); await flush();
  expect(API.productionRuns.review).not.toHaveBeenCalled();
  expect(API.productionRuns.approveStage).not.toHaveBeenCalled();
  expect(screen.getByText(/This review changed/)).toBeVisible();
});

it('requires a failed visual-bible reference to load again before either optional review action', async () => {
  review = { ...original, stage: 'look', preview_url: undefined,
    visual_bible: { bible_id: 'look-1', values: {}, locks: [], overrides: [], unresolved_decisions: [], reference_artifact_ids: ['plate-1'] },
    reference_previews: [{ artifact_id: 'plate-1', url: 'https://storage.example/plate', role: 'reference' }],
  } as unknown as ProductionReview;
  await show();
  const plate = screen.getByRole('img');
  fireEvent.load(plate);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.change(screen.getByLabelText('Review reason'), { target: { value: 'Exact plate reviewed.' } });
  expect(screen.getByRole('button', { name: 'Request visual changes' })).toBeEnabled();
  fireEvent.error(plate); await flush();
  expect(screen.getByRole('checkbox')).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Request visual changes' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Approve visual bible' })).toBeDisabled();
  expect(API.productionRuns.review).not.toHaveBeenCalled();
  fireEvent.load(screen.getByRole('img'));
  expect(screen.queryByText(/A visual reference could not load/)).toBeNull();
});

it('rechecks synchronous media readiness after the final owned read, preventing an error-during-save race', async () => {
  await show(); inspect();
  let resolve!: (value: Result) => void;
  vi.mocked(API.productionRuns.get).mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  fireEvent.click(approve()); await flush();
  fireEvent.error(image());
  resolve(result()); await flush();
  expect(API.productionRuns.review).not.toHaveBeenCalled();
  expect(API.productionRuns.approveStage).not.toHaveBeenCalled();
  expect(screen.getByText(/preview is no longer ready/)).toBeVisible();
});

it('disables decisions after a failed state refresh and retains notes when access recovers', async () => {
  await show(); inspect(); fail = true;
  fireEvent.focus(window); await flush();
  expect(screen.queryByRole('button', { name: 'Approve take and continue' })).toBeNull();
  expect(screen.getByLabelText('Review reason')).toHaveValue('Keep the exact expression.');
  fail = false; fireEvent.focus(window); await flush();
  expect(approve()).toBeEnabled();
  expect(API.productionRuns.review).not.toHaveBeenCalled();
});

it('preserves a clip playhead when renewing its signed URL', async () => {
  review = { ...original, stage: 'clips', target_id: 'clip-1', preview_url: 'https://storage.example/clip?token=first' };
  await show();
  const before = document.querySelector('video')!;
  before.currentTime = 3.25;
  review = { ...review, preview_url: 'https://storage.example/clip?token=renewed' };
  fireEvent.focus(window); await flush();
  const after = document.querySelector('video')!;
  expect(after).not.toBe(before);
  Object.defineProperty(after, 'duration', { value: 6 });
  fireEvent.loadedMetadata(after);
  expect(after.currentTime).toBe(3.25);
  expect(screen.getByRole('checkbox')).toBeDisabled();
  fireEvent.loadedData(after);
  expect(screen.getByRole('checkbox')).toBeEnabled();
});
