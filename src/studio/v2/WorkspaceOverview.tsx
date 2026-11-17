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
import { TimeAnchorControls, type PatchTimePointPayload, type TimePointAnchorItem } from './TimeAnchorControls';
import { ComicFlipbookPlayer, type ComicBalloonPatchItem, type ComicFlipbookData } from './ComicFlipbookPlayer';
import { ConnectionsVaultPanel } from './ConnectionsVaultPanel';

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
  onPatchTimePoint?: (cmd: PatchTimePointPayload) => void | Promise<void>;
  onGenerateAudioFirst?: (tpId: string) => void | Promise<void>;
  onSaveBalloonPatch?: (patch: ComicBalloonPatchItem) => void | Promise<void>;
  onApplyAlertPatch?: (patch: ConflictSuggestedPatch, alert: ConflictAlertItem) => void | Promise<void>;
  onAsk?: (text: string) => void;
};

/**
 * Unified 6-destination Studio workspace header & destination projection (`T-16` / `T32`).
 * Preserves existing Studio CSS classes and keeps zero credit/wallet chrome.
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
  onPatchTimePoint,
  onGenerateAudioFirst,
  onSaveBalloonPatch,
  onApplyAlertPatch,
  onAsk,
}: Props) {
  const [vaultOpen, setVaultOpen] = useState(false);
  const [dismissedAlerts, setDismissedAlerts] = useState<Set<string>>(() => new Set());

  const selectedOutput = outputs.find((o) => o.id === location.outputWorkspaceId) ?? null;
  const visibleAlerts = alerts.filter((a) => !dismissedAlerts.has(a.alertId ?? a.noticeId ?? a.code));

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
      destination: where.primaryCardType === 'wardrobe' || where.primaryCardType === 'state' ? 'references' : 'story',
    });
  };

  return (
    <div data-testid="v2-workspace-ia" style={{ display: 'grid', gap: 10 }}>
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
          <div data-testid="v2-breadcrumb" style={{ fontSize: 12, opacity: 0.85 }}>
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
              {outputs.map((o) => (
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

      {visibleAlerts.length > 0 ? (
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
        <section data-testid="dest-view-overview" style={{ display: 'grid', gap: 10, padding: '0 12px 12px' }}>
          <div className="st-card-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <h2 style={{ margin: 0 }}>{projectName || 'Untitled project'}</h2>
              <p className="splash-hint" style={{ margin: '4px 0 0' }}>
                Involvement: {INVOLVEMENT_LABELS[involvement]} · Lens: {LENS_LABELS[location.lens ?? 'focused']}
              </p>
            </div>
            {onAsk ? (
              <button type="button" className="splash-button" onClick={() => onAsk('Where does my story stand?')}>
                Continue current work
              </button>
            ) : null}
          </div>
          {outputs.length ? (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {outputs.map((o) => (
                <li
                  key={o.id}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: 10,
                    borderRadius: 8,
                    border: '1px solid rgba(255,255,255,0.1)',
                  }}
                >
                  <div>
                    <strong>{o.name}</strong> · <span style={{ fontSize: 12 }}>{o.output}</span>
                    <div className="splash-hint" style={{ fontSize: 12 }}>
                      Stage: {o.stage}{o.gapCount ? ` (${o.gapCount} gaps)` : ''}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="cc-btn-quiet"
                    onClick={() =>
                      dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: o.id, destination: 'production' })
                    }
                  >
                    Open output
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint">No output workspaces created yet.</p>
          )}
        </section>
      ) : null}

      {location.destination === 'scenes' ? (
        <section data-testid="dest-view-scenes" style={{ display: 'grid', gap: 8, padding: '0 12px 12px' }}>
          <h3 style={{ margin: 0 }}>Story scenes</h3>
          {scenes.length ? (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {scenes.map((sc) => (
                <li key={sc.sceneId} style={{ padding: 10, borderRadius: 8, border: '1px solid rgba(255,255,255,0.1)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>{sc.title}</strong>
                    <button
                      type="button"
                      className="cc-btn-quiet"
                      onClick={() => dispatch({ type: 'SELECT_SCENE', storySceneId: sc.sceneId, destination: 'story' })}
                    >
                      Open in Story
                    </button>
                  </div>
                  {sc.summary ? <p className="splash-hint" style={{ margin: '4px 0 0' }}>{sc.summary}</p> : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint">No authored story scenes yet.</p>
          )}
        </section>
      ) : null}

      {location.destination === 'references' ? (
        <section data-testid="dest-view-references" style={{ display: 'grid', gap: 8, padding: '0 12px 12px' }}>
          <h3 style={{ margin: 0 }}>Shared references</h3>
          {references.length ? (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {references.map((ref) => (
                <li
                  key={`${ref.entityId}-${ref.role}`}
                  style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: 10, borderRadius: 8, border: '1px solid rgba(255,255,255,0.1)' }}
                >
                  <div>
                    <strong>{ref.label}</strong> · <span>{ref.role}</span>
                    {ref.stale ? <span style={{ marginLeft: 8, fontSize: 12 }}>Out of date</span> : null}
                  </div>
                  <button
                    type="button"
                    className="cc-btn-quiet"
                    onClick={() =>
                      dispatch({ type: 'SELECT_ASSET', assetId: ref.assetId, destination: 'references' })
                    }
                  >
                    Inspect reference
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint">No shared references assigned yet.</p>
          )}
        </section>
      ) : null}

      {location.destination === 'production' ? (
        <section data-testid="dest-view-production" style={{ display: 'grid', gap: 10, padding: '0 12px 12px' }}>
          {onPatchTimePoint ? (
            <TimeAnchorControls
              projectId={location.projectId}
              outputWorkspaceId={location.outputWorkspaceId}
              timePoints={timePoints}
              selectedTpId={location.shotId}
              onSelectTp={(tpId) => dispatch({ type: 'SELECT_SHOT', shotId: tpId })}
              onPatchTimePoint={onPatchTimePoint}
              onGenerateAudioFirst={onGenerateAudioFirst}
            />
          ) : null}
          {flipbook ? (
            <ComicFlipbookPlayer
              projectId={location.projectId}
              outputWorkspaceId={location.outputWorkspaceId ?? flipbook.outputWorkspaceId}
              flipbook={flipbook}
              balloonPatches={balloonPatches}
              onSaveBalloonPatch={onSaveBalloonPatch}
            />
          ) : null}
        </section>
      ) : null}

      {location.destination === 'delivery' ? (
        <section data-testid="dest-view-delivery" style={{ display: 'grid', gap: 10, padding: '0 12px 12px' }}>
          <h3 style={{ margin: 0 }}>Delivery &amp; flipbook playback</h3>
          <ComicFlipbookPlayer
            projectId={location.projectId}
            outputWorkspaceId={location.outputWorkspaceId ?? flipbook?.outputWorkspaceId ?? 'default'}
            flipbook={flipbook}
            balloonPatches={balloonPatches}
            onSaveBalloonPatch={onSaveBalloonPatch}
          />
          {deliveries.length ? (
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
              {deliveries.map((d) => (
                <li
                  key={d.deliveryId}
                  style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: 10, borderRadius: 8, border: '1px solid rgba(255,255,255,0.1)' }}
                >
                  <div>
                    <strong>{d.status === 'delivered_with_gaps' ? 'Delivered with gaps' : 'Ready'}</strong>
                    {d.dialogueGapCount ? <span> · {d.dialogueGapCount} dialogue gap(s)</span> : null}
                  </div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    {d.viewingUrl ? (
                      <a className="splash-button" href={d.viewingUrl} download>
                        Download file
                      </a>
                    ) : null}
                    {d.editablePackageUrl ? (
                      <a className="cc-btn-quiet" href={d.editablePackageUrl} download>
                        Editable package
                      </a>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint">No assembled delivery versions yet.</p>
          )}
        </section>
      ) : null}

      {activityOpen ? (
        <aside data-testid="v2-activity-drawer" style={{ padding: 12, borderTop: '1px solid rgba(255,255,255,0.1)' }}>
          <h4 style={{ margin: '0 0 6px' }}>Activity</h4>
          {activityLog.length ? (
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {activityLog.map((item) => (
                <li key={item.id}>
                  <strong>{item.stage}</strong>: {item.summary} <small className="splash-hint">({item.at})</small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="splash-hint" style={{ margin: 0 }}>No recent run activity for this context.</p>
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
