import type { SpatialBlockingInput } from './v2Api';
import { useState } from 'react';
import {
  PROJECT_DESTINATIONS,
  PROJECT_LENSES,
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

const DESTINATION_LABELS: Record<ProjectDestination, string> = {
  overview: 'Overview',
  story: 'Story',
  scenes: 'Scenes',
  references: 'References',
  production: 'Production',
  delivery: 'Delivery',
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
};

/**
 * Unified 6-destination Studio workspace header & destination projection (`T-16` / `T32` / Phase 2).
 */
export function WorkspaceOverview({
  token,
  projectName,
  location,
  involvement,
  activityOpen,
  detailsOpen,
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
  activityLog = [],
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
}: Props) {
  const [vaultOpen, setVaultOpen] = useState(false);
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
  const mergedActivity = overviewData?.activity_log?.length ? overviewData.activity_log : activityLog;

  const selectedOutput = mergedOutputs.find((o) => o.id === location.outputWorkspaceId) ?? null;
  const visibleAlerts = mergedAlerts.filter((a) => !dismissedAlerts.has(a.alertId ?? a.noticeId ?? a.code));

  const crumbs = [
    projectName || 'Project',
    selectedOutput ? `${selectedOutput.output}: ${selectedOutput.name}` : 'Project-wide',
    location.storySceneId ? `Scene ${location.storySceneId}` : null,
    location.shotId ? `Shot ${location.shotId}` : null,
  ].filter(Boolean);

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

  return (
    <div data-testid="v2-workspace-ia" style={{ display: 'grid', gap: 10, minWidth: 0 }}>
      <header
        data-testid="v2-ia-bar"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          padding: '8px 12px',
          borderBottom: '1px solid rgba(255,255,255,0.1)',
        }}
      >
        <div style={{ display: 'grid', gap: 4 }}>
          <div data-testid="v2-breadcrumb" style={{ fontSize: 12, color: '#b9c6ff' }}>
            {crumbs.join(' / ')}
          </div>
          <nav aria-label="Project destinations" style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
            {PROJECT_DESTINATIONS.map((dest) => {
              const active = location.destination === dest;
              return (
                <button
                  key={dest}
                  type="button"
                  aria-current={active ? 'page' : undefined}
                  data-testid={`dest-tab-${dest}`}
                  className={active ? 'splash-button' : 'cc-btn-quiet'}
                  onClick={() => dispatch({ type: 'SELECT_DESTINATION', destination: dest })}
                >
                  {DESTINATION_LABELS[dest]}
                </button>
              );
            })}
          </nav>
        </div>

        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <label style={{ fontSize: 12 }}>
            <span style={{ marginRight: 4 }}>Lens:</span>
            <select
              aria-label="Lens"
              data-testid="v2-lens-select"
              value={location.lens ?? 'focused'}
              onChange={(e) => dispatch({ type: 'SELECT_LENS', lens: e.target.value as ProjectLens })}
            >
              {PROJECT_LENSES.map((lens) => (
                <option key={lens} value={lens}>
                  {LENS_LABELS[lens]}
                </option>
              ))}
            </select>
          </label>

          <label style={{ fontSize: 12 }}>
            <span style={{ marginRight: 4 }}>Output:</span>
            <select
              aria-label="Output workspace"
              data-testid="v2-output-select"
              value={location.outputWorkspaceId ?? ''}
              onChange={(e) =>
                dispatch({
                  type: 'SELECT_OUTPUT_WORKSPACE',
                  outputWorkspaceId: e.target.value || null,
                })
              }
            >
              <option value="">Project-wide</option>
              {mergedOutputs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name} ({o.output})
                </option>
              ))}
            </select>
          </label>

          <div role="group" aria-label="Creative involvement" style={{ display: 'flex', gap: 4 }}>
            {(['hands_on', 'collaborate', 'delegate'] as InvolvementMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={involvement === mode}
                data-testid={`involvement-${mode}`}
                className={involvement === mode ? 'splash-button' : 'cc-btn-quiet'}
                onClick={() => dispatch({ type: 'SET_INVOLVEMENT', involvement: mode })}
              >
                {INVOLVEMENT_LABELS[mode]}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="cc-btn-quiet"
            aria-expanded={activityOpen}
            data-testid="v2-activity-toggle"
            onClick={() => dispatch({ type: 'TOGGLE_ACTIVITY' })}
          >
            Activity
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            aria-expanded={detailsOpen}
            data-testid="v2-details-toggle"
            onClick={() => dispatch({ type: 'TOGGLE_DETAILS' })}
          >
            Details
          </button>
          <button
            type="button"
            className="cc-btn-quiet"
            aria-expanded={vaultOpen}
            data-testid="v2-vault-toggle"
            onClick={() => setVaultOpen((v) => !v)}
          >
            Connections &amp; Keys
          </button>
        </div>
      </header>

      {pendingSwitchPrompt ? (
        <div
          role="dialog"
          aria-label="Output switch confirmation"
          data-testid="v2-switch-prompt"
          className="st-approve"
          style={{ padding: 12, borderRadius: 10, display: 'grid', gap: 8 }}
        >
          <strong>Method requires a compatible output workspace</strong>
          <p style={{ margin: 0 }}>
            "{pendingSwitchPrompt.requestedMethod}" targets {pendingSwitchPrompt.requiredMedium ?? 'another output kind'}.
            Choose an output to switch to, or stay on your current selection.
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

      {vaultOpen ? <ConnectionsVaultPanel token={token} /> : null}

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
        <DestinationOverview
          projectName={projectName}
          involvementLabel={INVOLVEMENT_LABELS[involvement]}
          lensLabel={LENS_LABELS[location.lens ?? 'focused']}
          outputs={mergedOutputs}
          overviewData={overviewData}
          busyAction={busyAction}
          onSynthesizeStarterCards={onSynthesizeStarterCards ?? noopAsync}
          onOpenVault={() => setVaultOpen(true)}
          onNavigateDestination={(dest) => dispatch({ type: 'SELECT_DESTINATION', destination: dest })}
          onSelectOutput={(id) => dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id, destination: 'production' })}
          onAsk={onAsk}
        />
      ) : null}

      {location.destination === 'story' ? (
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
      ) : null}

      {location.destination === 'scenes' ? (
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
      ) : null}

      {location.destination === 'references' ? (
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
      ) : null}

      {location.destination === 'production' ? (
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

      {activityOpen ? (
        <aside data-testid="v2-activity-drawer" style={{ padding: 12, borderTop: '1px solid rgba(255,255,255,0.1)' }}>
          <h4 style={{ margin: '0 0 6px' }}>Activity</h4>
          {mergedActivity.length ? (
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {mergedActivity.map((item) => (
                <li key={item.id}>
                  <strong>{item.stage}</strong>: {item.summary} <small style={{ color: '#b9c6ff' }}>({item.at})</small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint" style={{ margin: 0 }}>No recent activity</p>
          )}
        </aside>
      ) : null}

      {detailsOpen ? (
        <aside data-testid="v2-details-drawer" style={{ padding: 12, borderTop: '1px solid rgba(255,255,255,0.1)', fontSize: 12 }}>
          <h4 style={{ margin: '0 0 6px' }}>Technical details</h4>
          <div>Project: {location.projectId}</div>
          <div>Destination: {location.destination}</div>
          <div>Output workspace: {location.outputWorkspaceId ?? 'none'}</div>
          <div>Conversation: {location.conversationId ?? 'none'}</div>
          <div>Lens: {location.lens ?? 'focused'}</div>
        </aside>
      ) : null}
    </div>
  );
}
