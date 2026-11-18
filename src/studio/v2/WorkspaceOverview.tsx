import type { SpatialBlockingInput } from './v2Api';
import { useState } from 'react';
import {
  type ProjectDestination,
  type ProjectLens,
  type ProjectLocation,
} from './resolveProjectLocation.mjs';
import type { InvolvementMode, ProjectLocationAction, SwitchPrompt } from './projectLocationState.mjs';
import { ConflictAlertCard, type ConflictAlertItem, type ConflictSuggestedPatch, type ConflictWhereToFix } from './ConflictAlertCard';
import type { VoiceSelection, PatchTimePointPayload, TimePointAnchorItem } from './TimeAnchorControls';
import type { ComicBalloonPatchItem, ComicFlipbookData } from './ComicFlipbookPlayer';
import { ConnectionsVaultPanel } from './ConnectionsVaultPanel';
import { DestinationOverview } from './DestinationOverview';
import { DestinationStory } from './DestinationStory';
import { DestinationScenes } from './DestinationScenes';
import { DestinationReferences } from './DestinationReferences';
import { DestinationProduction } from './DestinationProduction';
import { DestinationDelivery } from './DestinationDelivery';
import { LookView, ManualControls, OverviewView, PrevisView, ScenesView, ShotsView, StoryView, TimelineView } from './CleanViews';
import type { V2DeliveryScorecard, V2ProjectOverview } from './v2Api';

export type OutputStageLabel =
  | 'Preparing'
  | 'Waiting for input'
  | 'Running'
  | 'Collecting'
  | 'Needs review'
  | 'Ready'
  | 'Delivered with gaps';

export type OverviewOutputSummary = {
  id: string;
  name: string;
  output: string;
  stage: OutputStageLabel;
  gapCount?: number;
};

export type OverviewReferenceItem = {
  entityId: string;
  label: string;
  role: string;
  assetId: string | null;
  stale?: boolean;
};

export type OverviewDeliveryItem = {
  deliveryId: string;
  outputWorkspaceId: string;
  status: 'complete' | 'delivered_with_gaps';
  dialogueGapCount?: number;
  viewingUrl?: string | null;
  editablePackageUrl?: string | null;
};

const LENS_LABELS: Record<ProjectLens, string> = {
  focused: 'Focused graph',
  detailed: 'Detailed graph',
  narrative: 'Narrative',
  list: 'List / library',
  timeline: 'Timeline / page',
};

const INVOLVEMENT_LABELS: Record<InvolvementMode, string> = {
  hands_on: 'Hands-on',
  collaborate: 'Collaborate',
  delegate: 'Delegate',
};

type Props = {
  token: string;
  projectName: string;
  location: ProjectLocation;
  involvement: InvolvementMode;
  activityOpen: boolean;
  detailsOpen: boolean;
  pendingSwitchPrompt: SwitchPrompt | null;
  dispatch: (action: ProjectLocationAction) => void;
  outputs: OverviewOutputSummary[];
  scenes?: Array<{ sceneId: string; title: string; summary?: string }>;
  references?: OverviewReferenceItem[];
  timePoints?: TimePointAnchorItem[];
  alerts?: ConflictAlertItem[];
  flipbook?: ComicFlipbookData | null;
  balloonPatches?: ComicBalloonPatchItem[];
  deliveries?: OverviewDeliveryItem[];
  activityLog?: Array<{ id: string; at: string; stage: string; summary: string }>;
  overviewData?: V2ProjectOverview | null;
  scorecardData?: V2DeliveryScorecard | null;
  busyAction?: string | null;
  onPatchTimePoint?: (cmd: PatchTimePointPayload) => void | Promise<void>;
  onGenerateAudioFirst?: (tpId: string, voice: VoiceSelection) => void | Promise<void>;
  onLoadVoices?: (cursor?: string) => Promise<{ voices: VoiceSelection[]; next_cursor?: string | null }>;
  onUploadSuppliedAudio?: (payload: { tpId: string; fileName: string; contentBase64: string }) => Promise<void>;
  onSaveBalloonPatch?: (patch: ComicBalloonPatchItem) => void | Promise<void>;
  onApplyAlertPatch?: (patch: ConflictSuggestedPatch, alert: ConflictAlertItem) => void | Promise<void>;
  onSynthesizeStarterCards?: () => Promise<void>;
  onIntakeStory?: (payload: { fileName: string; mimeType?: string; contentBase64?: string; text?: string }) => Promise<void>;
  onRunComprehend?: () => Promise<void>;
  onAdoptProposal?: (proposalId: string) => Promise<void>;
  onBuildPrevis?: (plan: SpatialBlockingInput) => Promise<void>;
  onPatchScene?: (patch: Record<string, unknown>) => Promise<void>;
  onCheckScene?: () => Promise<void>;
  onRenderCaptures?: () => Promise<void>;
  onBuildStyleCollage?: () => Promise<void>;
  onExifRestamp?: (payload: { entityId: string; label: string }) => Promise<void>;
  onValidateCards?: () => Promise<void>;
  onApproveVideoGate?: (payload: { resolution: '480p' | '720p' | '1080p'; duration_seconds: number }) => Promise<void>;
  onCompileShot?: (payload: { medium: string; tpId?: string; continuityMode: string }) => Promise<void>;
  onDispatchGenerate?: (payload: { kind: 'image' | 'storyboard' | 'video' | 'comic_page'; dryRun: boolean; live?: boolean; async?: boolean; approvalToken?: string | null }) => Promise<void>;
  onPollGeneration?: (payload: { generationId?: string; providerJobId?: string; requestId?: string }) => Promise<void>;
  onBuildFlipbook?: () => Promise<void>;
  onRefreshScorecard?: () => Promise<void>;
  onAsk?: (text: string) => void;
  /** Authored output order (`story.presentation_plan/1`): the time points of one output, in its order. */
  onAddSource?: () => void;
  onSavePresentationPlan?: (payload: { outputWorkspaceId: string; order: string[]; expectedRevision: number | null }) => Promise<void>;
  vaultOpen?: boolean;
  onOpenVault?: () => void;
  onCloseVault?: () => void;
  /** Inside the Output tab: the shot console, or the cut (the editor, drawn by the room). */
  outputView?: 'cut' | 'shots';
};

/**
 * Unified 6-destination Studio workspace header & destination projection (`T-16` / `T32` / Phase 2).
 */
export function WorkspaceOverview({
  token,
  projectName,
  location,
  involvement,
  pendingSwitchPrompt,
  dispatch,
  outputs,
  scenes = [],
  references = [],
  timePoints = [],
  alerts = [],
  flipbook = null,
  balloonPatches = [],
  deliveries = [],
  overviewData = null,
  scorecardData = null,
  busyAction = null,
  onPatchTimePoint,
  onGenerateAudioFirst,
  onLoadVoices,
  onUploadSuppliedAudio,
  onSaveBalloonPatch,
  onApplyAlertPatch,
  onSynthesizeStarterCards,
  onIntakeStory,
  onRunComprehend,
  onAdoptProposal,
  onBuildPrevis,
  onPatchScene,
  onCheckScene,
  onRenderCaptures,
  onBuildStyleCollage,
  onExifRestamp,
  onValidateCards,
  onApproveVideoGate,
  onCompileShot,
  onDispatchGenerate,
  onPollGeneration,
  onBuildFlipbook,
  onRefreshScorecard,
  onAsk,
  onSavePresentationPlan,
  onAddSource,
  vaultOpen = false,
  onOpenVault,
  onCloseVault,
  outputView = 'shots',
}: Props) {
  const [dismissedAlerts, setDismissedAlerts] = useState<Set<string>>(() => new Set());

  const mergedOutputs = overviewData?.outputs?.length
    ? overviewData.outputs.map((o) => ({
        id: o.id,
        name: o.name,
        output: o.output,
        stage: 'Preparing' as OutputStageLabel,
      }))
    : outputs;
  const mergedScenes = overviewData?.story?.scenes?.length ? overviewData.story.scenes : scenes;
  const mergedTimePoints = overviewData?.story?.timePoints?.length ? overviewData.story.timePoints : timePoints;
  const mergedAlerts = overviewData?.cards?.alerts?.length ? overviewData.cards.alerts : alerts;
  const mergedFlipbook = overviewData?.production?.flipbook ?? flipbook;
  const mergedBalloonPatches = overviewData?.production?.balloon_patches?.length
    ? overviewData.production.balloon_patches
    : balloonPatches;

  const visibleAlerts = mergedAlerts.filter((a) => !dismissedAlerts.has(a.alertId ?? a.noticeId ?? a.code));

  const handleNavigateToFix = (where: ConflictWhereToFix) => {
    dispatch({
      type: 'SELECT_ENTITY',
      entityId: where.primaryCardId,
      destination:
        where.primaryCardType === 'wardrobe' ||
        where.primaryCardType === 'state' ||
        where.primaryCardType === 'layout' ||
        where.primaryCardType === 'performance'
          ? 'references'
          : 'story',
    });
  };

  const noopAsync = async () => undefined;
  const handsOn = involvement === 'hands_on';
  const go = (dest: ProjectDestination) => dispatch({ type: 'SELECT_DESTINATION', destination: dest });

  return (
    <div data-testid="v2-workspace-ia" className="mw-content">
      {pendingSwitchPrompt ? (
        <div
          role="dialog"
          aria-label="Output switch confirmation"
          data-testid="v2-switch-prompt"
          className="st-approve"
          style={{ padding: 12, borderRadius: 10, display: 'grid', gap: 8 }}
        >
          <strong>This needs a different output</strong>
          <p style={{ margin: 0 }}>
            "{pendingSwitchPrompt.requestedMethod}" makes {pendingSwitchPrompt.requiredMedium ?? 'another kind of output'}.
            Choose an output to switch to, or stay on your current one.
          </p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {pendingSwitchPrompt.candidateOutputs.map((c) => (
              <button
                key={c.id}
                type="button"
                className="splash-button"
                onClick={() =>
                  dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: c.id, destination: 'production' })
                }
              >
                Switch to {c.name}
              </button>
            ))}
            <button
              type="button"
              className="cc-btn-quiet"
              onClick={() => dispatch({ type: 'DISMISS_SWITCH_PROMPT' })}
            >
              Keep current output
            </button>
          </div>
        </div>
      ) : null}

      {vaultOpen ? (
        <div className="mw-vault">
          <div className="mw-row mw-row-between"><strong>Connections &amp; keys</strong>{onCloseVault ? <button type="button" className="mw-link" onClick={onCloseVault}>Close</button> : null}</div>
          <ConnectionsVaultPanel token={token} />
        </div>
      ) : null}

      {visibleAlerts.length > 0 && location.destination !== 'references' ? (
        <div data-testid="v2-conflict-alerts" style={{ display: 'grid', gap: 8 }}>
          {visibleAlerts.map((alert) => (
            <ConflictAlertCard
              key={alert.alertId ?? alert.noticeId ?? alert.code}
              alert={alert}
              onNavigateToFix={handleNavigateToFix}
              onApplyPatch={onApplyAlertPatch}
              onDismiss={(id) => setDismissedAlerts((prev) => new Set(prev).add(id))}
            />
          ))}
        </div>
      ) : null}

      {location.destination === 'overview' ? (
        <>
        <OverviewView
          projectName={projectName}
          data={overviewData}
          outputs={mergedOutputs}
          onGo={go}
          onSelectOutput={(id) => dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id, destination: 'production' })}
          onAsk={onAsk}
        />
        <ManualControls open={handsOn} testId="manual-overview">
        <DestinationOverview
          projectName={projectName}
          involvementLabel={INVOLVEMENT_LABELS[involvement]}
          lensLabel={LENS_LABELS[location.lens ?? 'focused']}
          outputs={mergedOutputs}
          overviewData={overviewData}
          busyAction={busyAction}
          onSynthesizeStarterCards={onSynthesizeStarterCards ?? noopAsync}
          onOpenVault={() => onOpenVault?.()}
          onNavigateDestination={(dest) => dispatch({ type: 'SELECT_DESTINATION', destination: dest })}
          onSelectOutput={(id) => dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id, destination: 'production' })}
          onAsk={onAsk}
        />
        </ManualControls>
        </>
      ) : null}

      {location.destination === 'story' && location.lens === 'timeline' ? (
        <TimelineView
          story={overviewData?.story ?? null}
          projectId={location.projectId}
          outputWorkspaceId={location.outputWorkspaceId}
          outputs={mergedOutputs}
          selectedTpId={location.shotId}
          onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
          onSelectOutput={(id) => dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id })}
          plans={overviewData?.presentation_plans}
          onSavePlan={onSavePresentationPlan}
          onAsk={onAsk}
        />
      ) : null}

      {location.destination === 'story' && location.lens === 'list' ? (
        <>
        <StoryView
          story={overviewData?.story ?? null}
          projectId={location.projectId}
          outputWorkspaceId={location.outputWorkspaceId}
          selectedTpId={location.shotId}
          onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
          onSelectEntity={(entityId) => dispatch({ type: 'SELECT_ENTITY', entityId, destination: 'references' })}
          onPatchTimePoint={onPatchTimePoint ? async (cmd) => { await onPatchTimePoint(cmd); } : undefined}
          onAsk={onAsk}
          onGo={go}
          onAddSource={onAddSource}
        />
        <ManualControls open={handsOn} testId="manual-story">
        <DestinationStory
          projectId={location.projectId}
          outputWorkspaceId={location.outputWorkspaceId}
          selectedShotId={location.shotId}
          story={overviewData?.story ?? null}
          busyAction={busyAction}
          onIntakeFileOrText={onIntakeStory ?? noopAsync}
          onRunComprehend={onRunComprehend ?? noopAsync}
          onAdoptProposal={onAdoptProposal}
          onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
          onPatchTimePoint={async (cmd) => {
            if (onPatchTimePoint) await onPatchTimePoint(cmd);
          }}
          onLoadVoices={onLoadVoices}
          onGenerateAudioFirst={async (tpId, voice) => {
            if (onGenerateAudioFirst) await onGenerateAudioFirst(tpId, voice);
          }}
          onUploadSuppliedAudio={onUploadSuppliedAudio}
        />
        </ManualControls>
        </>
      ) : null}

      {location.destination === 'scenes' ? (
        <>
        <ScenesView
          story={overviewData?.story ?? null}
          selectedSceneId={location.storySceneId}
          onSelectScene={(sceneId) => dispatch({ type: 'SELECT_SCENE', storySceneId: sceneId })}
          onOpenInStory={(sceneId) => dispatch({ type: 'SELECT_SCENE', storySceneId: sceneId, destination: 'story' })}
        />
        <PrevisView
          sceneId={location.storySceneId}
          story={overviewData?.story ?? null}
          spatial={overviewData?.spatial ?? null}
          selectedTpId={location.shotId}
          onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
          busyAction={busyAction}
          onPatchScene={onPatchScene ?? noopAsync}
          onRenderCaptures={onRenderCaptures ?? noopAsync}
          onAsk={onAsk}
          handsOn={handsOn}
        />
        <ManualControls open={handsOn} testId="manual-previs">
        <DestinationScenes
          scenes={mergedScenes}
          spatial={overviewData?.spatial ?? null}
          busyAction={busyAction}
          onBuildPrevis={onBuildPrevis ?? noopAsync}
          selectedBeat={location.shotId}
          onPatchScene={onPatchScene ?? noopAsync}
          onCheckScene={onCheckScene ?? noopAsync}
          onRenderCaptures={onRenderCaptures ?? noopAsync}
          onOpenStoryScene={(sceneId) => dispatch({ type: 'SELECT_SCENE', storySceneId: sceneId, destination: 'story' })}
        />
        </ManualControls>
        </>
      ) : null}

      {location.destination === 'references' ? (
        <>
        <LookView data={overviewData} selectedEntityId={location.entityId} onAsk={onAsk} />
        <ManualControls open={handsOn} testId="manual-look">
        <DestinationReferences
          references={references}
          styleCollage={overviewData?.references?.style_collage ?? null}
          locationRef={overviewData?.references?.location_reference ?? null}
          entityStamps={overviewData?.references?.entity_stamps ?? []}
          characters={overviewData?.story?.characters ?? []}
          propsList={overviewData?.story?.props ?? []}
          cards={overviewData?.cards?.items ?? []}
          alerts={visibleAlerts}
          busyAction={busyAction}
          onBuildStyleCollage={onBuildStyleCollage ?? noopAsync}
          onExifRestamp={onExifRestamp ?? noopAsync}
          onValidateCards={onValidateCards ?? noopAsync}
          onApplyAlertPatch={async (patch, alert) => {
            if (onApplyAlertPatch) await onApplyAlertPatch(patch, alert);
          }}
          onNavigateToFix={handleNavigateToFix}
          onInspectAsset={(assetId) => dispatch({ type: 'SELECT_ASSET', assetId, destination: 'references' })}
        />
        </ManualControls>
        </>
      ) : null}

      {location.destination === 'production' && outputView === 'shots' ? (
        <>
        <ShotsView data={overviewData} outputName={mergedOutputs.find((o) => o.id === location.outputWorkspaceId)?.name ?? null} onAsk={onAsk} />
        <ManualControls open={handsOn} testId="manual-shots">
        <DestinationProduction
          projectId={location.projectId}
          outputWorkspaceId={location.outputWorkspaceId}
          selectedShotId={location.shotId}
          timePoints={mergedTimePoints}
          spatial={overviewData?.spatial ?? null}
          higgsfieldConnected={Boolean(overviewData?.connected_providers?.higgsfield)}
          videoGate={overviewData?.production?.video_gate ?? null}
          videoQualityTable={overviewData?.production?.video_quality_table ?? []}
          shotPackets={overviewData?.production?.shot_packets ?? []}
          generations={overviewData?.production?.generations ?? []}
          flipbook={mergedFlipbook}
          balloonPatches={mergedBalloonPatches}
          busyAction={busyAction}
          onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
          onPatchTimePoint={async (cmd) => {
            if (onPatchTimePoint) await onPatchTimePoint(cmd);
          }}
          onLoadVoices={onLoadVoices}
          onGenerateAudioFirst={async (tpId, voice) => {
            if (onGenerateAudioFirst) await onGenerateAudioFirst(tpId, voice);
          }}
          onApproveVideoGate={onApproveVideoGate ?? noopAsync}
          onCompileShot={onCompileShot ?? noopAsync}
          onDispatchGenerate={onDispatchGenerate ?? noopAsync}
          onPollGeneration={onPollGeneration}
          onSaveBalloonPatch={async (patch) => {
            if (onSaveBalloonPatch) await onSaveBalloonPatch(patch);
          }}
          onBuildFlipbook={onBuildFlipbook ?? noopAsync}
        />
        </ManualControls>
        </>
      ) : null}

      {location.destination === 'delivery' ? (
        <DestinationDelivery
          projectId={location.projectId}
          outputWorkspaceId={location.outputWorkspaceId}
          flipbook={mergedFlipbook}
          balloonPatches={mergedBalloonPatches}
          deliveries={deliveries}
          scorecardData={scorecardData}
          onSaveBalloonPatch={onSaveBalloonPatch}
          onRefreshScorecard={onRefreshScorecard}
        />
      ) : null}

    </div>
  );
}
