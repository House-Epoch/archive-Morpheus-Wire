import { expect, test } from '@playwright/test';
import {
  completeSnapshot,
  entityReviewSnapshot,
  fixtureProjectId,
  generatingAssetsSnapshot,
  generatingFramesSnapshot,
  generatingVideoSnapshot,
  onboardingProject,
  referenceReviewSnapshot,
  skeletonReviewSnapshot,
  timelineReviewSnapshot,
} from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildBridgeProject, mockBridgeApi } from './helpers/bridge';
import {
  installWorkflowWebSocketMock,
  mockWorkflowApi,
  readWorkflowCallLog,
  setWorkflowSnapshot,
  type Gate,
  type WorkflowSnapshot,
} from './helpers/morpheus';

const generationIdea = 'A storm-lit clocktower chase where Mara carries the analog key through neon rain.';
const finalVideoUrl = 'data:video/mp4;base64,AAAA';

const gateSnapshots: Array<{ gate: Gate; review: WorkflowSnapshot; next: WorkflowSnapshot }> = [
  { gate: 'skeleton', review: skeletonReviewSnapshot, next: entityReviewSnapshot },
  { gate: 'entity_review', review: entityReviewSnapshot, next: referenceReviewSnapshot },
  { gate: 'references', review: referenceReviewSnapshot, next: generatingFramesSnapshot },
  { gate: 'timeline', review: timelineReviewSnapshot, next: generatingVideoSnapshot },
];

function mergeProject(base: WorkflowSnapshot, status: string, progress: number): WorkflowSnapshot {
  return {
    ...base,
    project: {
      ...base.project,
      status,
      progress,
    },
  };
}

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('generation pipeline hydrates gates, graph context, graph patches, and final video end to end', async ({ page }) => {
  const selectedTimelineFrame = timelineReviewSnapshot.timelineFrames[0];
  const finalSnapshot: WorkflowSnapshot = {
    ...completeSnapshot,
    timelineFrames: completeSnapshot.timelineFrames.map((frame, index) => (
      index === 0 ? { ...frame, videoUrl: finalVideoUrl, status: 'complete' } : frame
    )),
    reports: {
      ...completeSnapshot.reports,
      finalExport: finalVideoUrl,
    },
  };
  const patchedTimelineSnapshot: WorkflowSnapshot = {
    ...timelineReviewSnapshot,
    timelineFrames: timelineReviewSnapshot.timelineFrames.map((frame) => (
      frame.id === selectedTimelineFrame.id
        ? {
            ...frame,
            prompt: 'Mara cuts across the plaza toward the clock core while rain strobes across the lens.',
          }
        : frame
    )),
  };
  let pushWorkflowUpdate: ((snapshot: WorkflowSnapshot) => void) | null = null;

  await mockBridgeApi(page, {
    projects: [buildBridgeProject(onboardingProject)],
    selectProjectResult: {
      projectId: fixtureProjectId,
      apiBaseUrl: 'http://127.0.0.1:8000',
    },
  });
  await mockWorkflowApi(page, {
    initialSnapshot: mergeProject(generatingAssetsSnapshot, 'onboarding', 0),
    frameContextResponses: {
      [selectedTimelineFrame.id]: {
        frame: {
          scene_id: 'scene-1',
          narrative_beat: 'Mara cuts across the plaza toward the tower.',
          source_text: 'Mara cuts across the plaza toward the tower.',
          action_summary: 'Mara runs through rain toward the clock core.',
          background: {
            camera_facing: 'north toward the clock face',
          },
          composition: {
            shot: 'wide tracking shot',
            angle: 'low angle',
            blocking: 'Mara crosses foreground left to right.',
          },
          directing: {
            movement_path: 'left-to-right sprint',
            reaction_target: 'tower beacon',
          },
        },
        scene: {
          scene_heading: 'Clocktower approach',
          title: 'Clocktower approach',
        },
        dialogue: [
          {
            id: 'dialogue-1',
            character: 'MARA',
            text: 'Keep the tower alive.',
          },
        ],
        castStates: [
          {
            cast_id: 'cast-mara',
            frame_id: selectedTimelineFrame.id,
            screen_position: 'foreground left',
            looking_at: 'tower beacon',
            facing_direction: 'north',
            eye_direction: 'up',
            spatial_position: 'plaza entrance',
            emotion: 'urgent',
            action: 'sprinting',
          },
        ],
        propStates: [
          {
            prop_id: 'prop-key',
            frame_id: selectedTimelineFrame.id,
            condition: 'dry under coat',
            condition_detail: 'brass teeth visible',
            holder_cast_id: 'cast-mara',
            spatial_position: 'right hand',
            visibility: 'partial',
            frame_role: 'hero prop',
          },
        ],
        locationStates: [
          {
            location_id: 'location-clocktower',
            frame_id: selectedTimelineFrame.id,
            condition_modifiers: ['storm-lit', 'neon reflections'],
            atmosphere_override: 'electric rain',
            lighting_override: 'blue strobe',
            damage_level: 'minor flooding',
          },
        ],
      },
    },
    graphUpdateResponses: {
      [`frame/${selectedTimelineFrame.id}`]: patchedTimelineSnapshot,
      [`cast_frame_state/cast-mara@${selectedTimelineFrame.id}`]: patchedTimelineSnapshot,
      [`prop_frame_state/prop-key@${selectedTimelineFrame.id}`]: patchedTimelineSnapshot,
      [`location_frame_state/location-clocktower@${selectedTimelineFrame.id}`]: patchedTimelineSnapshot,
    },
    approvalResponses: {
      skeleton: entityReviewSnapshot,
      entity_review: referenceReviewSnapshot,
      references: generatingFramesSnapshot,
      timeline: generatingVideoSnapshot,
    },
  });
  await installWorkflowWebSocketMock(page, (send) => {
    pushWorkflowUpdate = (snapshot) => send('workspace_update', snapshot);
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();

  await expect(page.getByTestId('onboarding-wizard')).toBeVisible();
  await page.getByTestId('onboarding-idea').fill(generationIdea);
  await page.getByTestId('onboarding-next').click();
  await expect(page.getByText('How should Morpheus dream with you?')).toBeVisible();
  await page.getByRole('button', { name: 'Build Visual Plan' }).click();

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  await expect(page.getByTestId('workflow-continue-button')).toHaveCount(0);

  const pushUpdate = async (snapshot: WorkflowSnapshot) => {
    expect(pushWorkflowUpdate).not.toBeNull();
    pushWorkflowUpdate?.(snapshot);
    await setWorkflowSnapshot(page, snapshot);
    await expect(page.getByText(snapshot.project.name)).toBeVisible();
  };

  await pushUpdate(skeletonReviewSnapshot);
  await expect(page.locator('.nav-runtime-pill').getByText('Skeleton Review')).toBeVisible();
  await expect(page.getByText('Clocktower approach')).toBeVisible();

  for (const { gate, review, next } of gateSnapshots) {
    await expect(page.locator('.nav-runtime-pill').getByText(review.project.status.split('_').map((part) => part[0].toUpperCase() + part.slice(1)).join(' '))).toBeVisible();
    await page.getByTestId('workflow-continue-button').click();
    const calls = await readWorkflowCallLog(page);
    expect(calls.approvals).toContain(gate);
    if (next.project.status === 'generating_frames') {
      await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
      await pushUpdate(timelineReviewSnapshot);
      await expect(page.getByTestId('timeline-bar')).toBeVisible();
    } else if (next.project.status === 'generating_video') {
      await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
    } else {
      await expect(page.getByTestId('workflow-continue-button')).toBeVisible();
    }
  }

  await expect(page.locator(`[data-frame-id="${selectedTimelineFrame.id}"] .timeline-frame-thumb`)).toBeVisible();
  await page.locator(`[data-frame-id="${selectedTimelineFrame.id}"] .timeline-frame-thumb`).click({ modifiers: ['Shift'] });
  await expect(page.getByPlaceholder('Narrative beat / source text')).toHaveValue('Mara cuts across the plaza toward the tower.');
  await page.getByPlaceholder('Narrative beat / source text').fill('Mara cuts across the plaza toward the clock core.');
  await page.getByPlaceholder('Action summary').fill('Mara sprints with the key while lightning silhouettes the tower.');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('button', { name: 'Save' })).toBeEnabled();

  await pushUpdate(mergeProject(generatingFramesSnapshot, 'generating_frames', 86));
  await pushUpdate(mergeProject(generatingVideoSnapshot, 'generating_video', 94));
  await pushUpdate(finalSnapshot);

  await expect(page.locator('.nav-runtime-pill').getByText('Complete')).toBeVisible();
  await page.getByTestId('detail-panel').getByRole('button', { name: 'Video' }).click();
  await expect(page.getByTestId('workflow-continue-button')).toHaveText('Export');

  const calls = await readWorkflowCallLog(page);
  expect(calls.conceptSet).toHaveLength(1);
  expect(calls.conceptSet[0]).toMatchObject({
    sourceText: generationIdea,
    mediaStyle: 'live_clear',
    frameCount: 'auto',
  });
  expect(calls.skeletonGenerate).toBe(1);
  expect(calls.approvals).toEqual(['skeleton', 'entity_review', 'references', 'timeline']);
  expect(calls.frameContext).toContain(selectedTimelineFrame.id);
  expect(calls.graphUpdates.map((update) => `${update.nodeType}/${update.nodeId}`)).toEqual([
    `frame/${selectedTimelineFrame.id}`,
    `cast_frame_state/cast-mara@${selectedTimelineFrame.id}`,
    `prop_frame_state/prop-key@${selectedTimelineFrame.id}`,
    `location_frame_state/location-clocktower@${selectedTimelineFrame.id}`,
  ]);
  expect(calls.graphUpdates[0]?.updates).toMatchObject({
    narrative_beat: 'Mara cuts across the plaza toward the clock core.',
    source_text: 'Mara cuts across the plaza toward the clock core.',
    action_summary: 'Mara sprints with the key while lightning silhouettes the tower.',
    background: {
      camera_facing: 'north toward the clock face',
    },
    composition: {
      shot: 'wide tracking shot',
      angle: 'low angle',
      blocking: 'Mara crosses foreground left to right.',
    },
    directing: {
      movement_path: 'left-to-right sprint',
      reaction_target: 'tower beacon',
    },
  });
  expect(calls.graphUpdates[1]?.updates).toMatchObject({
    screen_position: 'foreground left',
    looking_at: 'tower beacon',
    facing_direction: 'north',
    eye_direction: 'up',
    spatial_position: 'plaza entrance',
  });
  expect(calls.graphUpdates[2]?.updates).toMatchObject({
    condition: 'dry under coat',
    condition_detail: 'brass teeth visible',
    holder_cast_id: 'cast-mara',
    spatial_position: 'right hand',
    visibility: 'partial',
    frame_role: 'hero prop',
  });
  expect(calls.graphUpdates[3]?.updates).toMatchObject({
    condition_modifiers: ['storm-lit', 'neon reflections'],
    atmosphere_override: 'electric rain',
    lighting_override: 'blue strobe',
    damage_level: 'minor flooding',
  });
});
