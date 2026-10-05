import React, { useMemo, useState } from 'react';
import {
  Sparkles,
  Users,
  MapPin,
  Package,
  Film,
  Camera,
  Layers,
  CheckCircle2,
  TrendingUp,
  Cpu
} from 'lucide-react';
import type { Entity, WorkerStatus } from '../types';
import type { ProgressiveRunProjection } from '../lib/progressiveRun';
import { settledRunCost } from '../lib/progressiveRun';
import './progressivePipelineBuild.css';

export interface ProgressivePipelineBuildProps {
  currentProject?: {
    id: string;
    name?: string;
    status?: string;
    progress?: number;
  } | null;
  entities?: Entity[];
  workers?: WorkerStatus[];
  projection?: ProgressiveRunProjection;
  activeStage?: string;
  onSelectEntity?: (entityId: string) => void;
  onNavigateTab?: (tab: string) => void;
}

interface MilestonePhase {
  id: string;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ size?: number; className?: string }>;
  description: string;
}

const MILESTONE_PHASES: MilestonePhase[] = [
  {
    id: 'ingestion',
    label: '1. Story Ingestion & Premise',
    shortLabel: 'Story Ingestion',
    icon: Sparkles,
    description: 'Analyzing source screenplay, dramatic stakes, and core narrative premise.',
  },
  {
    id: 'entities',
    label: '2. World & Entity Discovery',
    shortLabel: 'World Discovery',
    icon: Users,
    description: 'Extracting characters, locations, and key props with visual and narrative anchors.',
  },
  {
    id: 'chronology',
    label: '3. Scene & Beat Decomposition',
    shortLabel: 'Beats & Script',
    icon: Layers,
    description: 'Structuring chronological beats, dialogue arcs, and emotional turning points.',
  },
  {
    id: 'directing',
    label: '4. Visual Bible & Direction',
    shortLabel: 'Visual Direction',
    icon: Camera,
    description: 'Synthesizing visual references, cinematography lens intent, and color palette.',
  },
  {
    id: 'synthesis',
    label: '5. Media & Motion Synthesis',
    shortLabel: 'Media Synthesis',
    icon: Film,
    description: 'Composing keyframes and generating synchronized continuous video moments.',
  },
];

export function ProgressivePipelineBuild({
  currentProject,
  entities = [],
  workers = [],
  projection,
  activeStage: _activeStage,
  onSelectEntity,
  onNavigateTab,
}: ProgressivePipelineBuildProps) {
  const [filterType, setFilterType] = useState<'all' | 'cast' | 'location' | 'prop'>('all');

  const activeWorker = workers.find((w) => w.status === 'running') || workers[0];
  const overallProgress = Math.max(
    currentProject?.progress ?? 0,
    activeWorker?.progress ?? 0
  );

  // Group entities by type
  const castEntities = useMemo(() => entities.filter((e) => e.type === 'cast'), [entities]);
  const locationEntities = useMemo(() => entities.filter((e) => e.type === 'location'), [entities]);
  const propEntities = useMemo(() => entities.filter((e) => e.type === 'prop'), [entities]);

  const filteredEntities = useMemo(() => {
    if (filterType === 'cast') return castEntities;
    if (filterType === 'location') return locationEntities;
    if (filterType === 'prop') return propEntities;
    return entities;
  }, [filterType, castEntities, locationEntities, propEntities, entities]);

  // Determine active milestone index
  const activeMilestoneIndex = useMemo(() => {
    const status = currentProject?.status || '';
    if (status.includes('video') || (projection?.videoClips.size ?? 0) > 0) return 4;
    if (status.includes('frame') || (projection?.frames.size ?? 0) > 0) return 3;
    if (status.includes('script') || status.includes('outline') || entities.length > 0) return 2;
    if (status.includes('asset') || entities.length > 0) return 1;
    return 0;
  }, [currentProject?.status, projection, entities.length]);

  const cost = projection ? settledRunCost(projection) : { creditFee: 0, providerActualCostUsd: 0 };
  const rawStatusMessage = activeWorker?.message || 'Processing story parameters...';

  return (
    <div className="progressive-build-container" data-testid="progressive-pipeline-build">
      {/* Top Banner: Story Realization Status */}
      <header className="progressive-build-header">
        <div className="progressive-build-title-group">
          <div className="progressive-build-badge">
            <span className="progressive-pulse-dot" />
            <span className="progressive-badge-text">
              {activeWorker?.status === 'running' ? 'Progressive Realization Active' : 'Story Workspace'}
            </span>
          </div>
          <h3 className="progressive-build-title">
            {currentProject?.name ? `Learning: ${currentProject.name}` : 'Synthesizing Story World'}
          </h3>
          <p className="progressive-build-subtitle">
            {rawStatusMessage}
          </p>
        </div>

        <div className="progressive-build-progress-box">
          <div className="progressive-build-progress-metrics">
            <span className="progressive-progress-percent">{Math.round(overallProgress)}%</span>
            <span className="progressive-progress-label">Complete</span>
          </div>
          <div className="progressive-bar-track">
            <div
              className="progressive-bar-fill"
              style={{ width: `${Math.max(4, Math.min(100, overallProgress))}%` }}
            />
          </div>
          {cost.creditFee > 0 || cost.providerActualCostUsd > 0 ? (
            <div className="progressive-cost-pill">
              <TrendingUp size={12} />
              <span>{cost.creditFee} credits (${cost.providerActualCostUsd.toFixed(4)})</span>
            </div>
          ) : null}
        </div>
      </header>

      {/* 5-Stage Progressive Milestones */}
      <section className="progressive-milestones-track" aria-label="Pipeline Milestones">
        {MILESTONE_PHASES.map((phase, idx) => {
          const Icon = phase.icon;
          const isDone = idx < activeMilestoneIndex;
          const isCurrent = idx === activeMilestoneIndex;

          return (
            <div
              key={phase.id}
              className={`progressive-milestone-step ${
                isDone ? 'is-complete' : isCurrent ? 'is-active' : 'is-pending'
              }`}
            >
              <div className="progressive-milestone-icon-wrap">
                {isDone ? (
                  <CheckCircle2 size={16} className="progressive-milestone-check" />
                ) : (
                  <Icon size={16} className="progressive-milestone-icon" />
                )}
              </div>
              <div className="progressive-milestone-body">
                <span className="progressive-milestone-name">{phase.shortLabel}</span>
                <span className="progressive-milestone-state">
                  {isDone ? 'Realized' : isCurrent ? 'In Progress' : 'Pending'}
                </span>
              </div>
              {idx < MILESTONE_PHASES.length - 1 && (
                <div className={`progressive-milestone-connector ${isDone ? 'is-filled' : ''}`} />
              )}
            </div>
          );
        })}
      </section>

      {/* Realized Story Entities Showcase */}
      <section className="progressive-entities-section">
        <div className="progressive-section-head">
          <div className="progressive-section-head-left">
            <h4 className="progressive-section-title">Discovered World & Entities</h4>
            <span className="progressive-entity-count-badge">
              {entities.length} {entities.length === 1 ? 'Entity' : 'Entities'} Realized
            </span>
          </div>

          <div className="progressive-filter-tabs">
            <button
              type="button"
              className={`progressive-tab-btn ${filterType === 'all' ? 'is-active' : ''}`}
              onClick={() => setFilterType('all')}
            >
              All ({entities.length})
            </button>
            <button
              type="button"
              className={`progressive-tab-btn ${filterType === 'cast' ? 'is-active' : ''}`}
              onClick={() => setFilterType('cast')}
            >
              Cast ({castEntities.length})
            </button>
            <button
              type="button"
              className={`progressive-tab-btn ${filterType === 'location' ? 'is-active' : ''}`}
              onClick={() => setFilterType('location')}
            >
              Locations ({locationEntities.length})
            </button>
            <button
              type="button"
              className={`progressive-tab-btn ${filterType === 'prop' ? 'is-active' : ''}`}
              onClick={() => setFilterType('prop')}
            >
              Props ({propEntities.length})
            </button>
            {onNavigateTab ? (
              <button
                type="button"
                className="progressive-view-world-btn"
                onClick={() => {
                  if (filterType === 'location') onNavigateTab('locations');
                  else if (filterType === 'prop') onNavigateTab('props');
                  else onNavigateTab('cast');
                }}
                title="View full dossiers and references in World tab"
              >
                Open in World View &rarr;
              </button>
            ) : null}
          </div>
        </div>

        {filteredEntities.length > 0 ? (
          <div className="progressive-entities-grid">
            {filteredEntities.map((entity) => {
              const isCast = entity.type === 'cast';
              const isLocation = entity.type === 'location';
              const roleTag = (entity as { role?: string }).role || entity.metadata?.role || (isCast ? 'Character' : isLocation ? 'Environment' : 'Key Prop');

              return (
                <div
                  key={entity.id}
                  className={`progressive-entity-card is-${entity.type}`}
                  onClick={() => onSelectEntity?.(entity.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === 'Enter') onSelectEntity?.(entity.id); }}
                >
                  <div className="progressive-card-media">
                    {entity.imageUrl ? (
                      <img src={entity.imageUrl} alt={entity.name} className="progressive-card-img" />
                    ) : (
                      <div className="progressive-card-placeholder">
                        {isCast ? <Users size={24} /> : isLocation ? <MapPin size={24} /> : <Package size={24} />}
                      </div>
                    )}
                    <span className="progressive-realized-tag">
                      <CheckCircle2 size={10} /> Realized
                    </span>
                  </div>

                  <div className="progressive-card-info">
                    <span className="progressive-card-role">{String(roleTag)}</span>
                    <h5 className="progressive-card-name">{entity.name}</h5>
                    {entity.description ? (
                      <p className="progressive-card-desc">{entity.description}</p>
                    ) : (
                      <p className="progressive-card-desc is-empty">Visual and behavioral profile synthesized into story bible.</p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="progressive-entities-empty">
            <Cpu size={32} className="progressive-empty-icon" />
            <p className="progressive-empty-title">
              {activeWorker?.status === 'running'
                ? 'Synthesizing world entities...'
                : 'Entities will appear here as the story unfolds.'}
            </p>
            <span className="progressive-empty-note">
              Characters, environments, and story objects are extracted and visual bibles anchored automatically.
            </span>
          </div>
        )}
      </section>

      {/* Live Pipeline Telemetry Feed */}
      <section className="progressive-telemetry-section">
        <h4 className="progressive-section-title">Live Realization Feed</h4>
        <div className="progressive-telemetry-feed">
          <div className="progressive-telemetry-item is-live">
            <span className="progressive-telemetry-marker" />
            <div className="progressive-telemetry-content">
              <span className="progressive-telemetry-time">Now</span>
              <p className="progressive-telemetry-text">
                {rawStatusMessage}
              </p>
            </div>
          </div>

          {projection && projection.storyAtom.length > 0 && (
            <div className="progressive-telemetry-item">
              <span className="progressive-telemetry-marker is-done" />
              <div className="progressive-telemetry-content">
                <span className="progressive-telemetry-time">Story Atom</span>
                <p className="progressive-telemetry-text">
                  Chronology established with {projection.storyAtom.length} persistent story knowledge moments.
                </p>
              </div>
            </div>
          )}

          {projection && projection.references.size > 0 && (
            <div className="progressive-telemetry-item">
              <span className="progressive-telemetry-marker is-done" />
              <div className="progressive-telemetry-content">
                <span className="progressive-telemetry-time">References</span>
                <p className="progressive-telemetry-text">
                  {projection.references.size} visual reference plates locked and approved.
                </p>
              </div>
            </div>
          )}

          {projection && projection.frames.size > 0 && (
            <div className="progressive-telemetry-item">
              <span className="progressive-telemetry-marker is-done" />
              <div className="progressive-telemetry-content">
                <span className="progressive-telemetry-time">Cinematography</span>
                <p className="progressive-telemetry-text">
                  {projection.frames.size} cinematic storyboard frames composed and ready.
                </p>
              </div>
            </div>
          )}

          {projection && projection.videoClips.size > 0 && (
            <div className="progressive-telemetry-item">
              <span className="progressive-telemetry-marker is-done" />
              <div className="progressive-telemetry-content">
                <span className="progressive-telemetry-time">Motion</span>
                <p className="progressive-telemetry-text">
                  {projection.videoClips.size} continuous video moments rendered and synced.
                </p>
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
