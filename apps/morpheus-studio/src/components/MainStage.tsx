import { useEffect, useMemo, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import type { Entity, TimelineFrame } from '../types';
import {
  MapPin,
  Package,
  Play,
  SkipBack,
  SkipForward,
  Upload,
  Users,
  Volume2,
  Maximize
} from 'lucide-react';
import { IdeaContextReview } from './IdeaContextReview';
import { ShotListView } from './ShotListView';

function textField(item: Record<string, unknown>, ...keys: string[]): string {
  for (const key of keys) {
    const value = item[key];
    if (typeof value === 'string' && value.trim()) {
      return value.trim();
    }
  }
  return '';
}

function entityNames(items: Record<string, unknown>[] | undefined, idKey: string): string[] {
  return (items ?? [])
    .map((item) => textField(item, 'name', 'display_name', idKey, 'id'))
    .filter(Boolean);
}

function dialogueCount(dialogueBySpeaker: Record<string, string[]> | undefined): number {
  return Object.values(dialogueBySpeaker ?? {}).reduce((total, lines) => total + (Array.isArray(lines) ? lines.length : 0), 0);
}

function referenceAssetLabel(entity: Entity): string {
  if (entity.type === 'cast_variant') {
    return 'Cast Variant';
  }
  return entity.type.charAt(0).toUpperCase() + entity.type.slice(1);
}

export function MainStage() {
  const {
    currentProject,
    skeletonPlan,
    storyboardFrames,
    timelineFrames,
    selectedFrameId,
	    dialogueBlocks,
	    scriptText,
	    reports,
	    entities,
	    setActiveTab,
	    setIsExportWizardOpen,
	  } = useMorpheusStore();

	  const status = currentProject?.status;
	  const [showRawScript, setShowRawScript] = useState(false);
	  const castCount = entities.filter((entity) => entity.type === 'cast' || entity.type === 'cast_variant').length;
	  const locationCount = entities.filter((entity) => entity.type === 'location').length;
	  const propCount = entities.filter((entity) => entity.type === 'prop').length;
	  const isReferenceUploadCheckpoint = status === 'entity_review';
  const referenceAssets = entities.filter((entity) =>
    entity.type === 'cast' ||
    entity.type === 'cast_variant' ||
    entity.type === 'location' ||
    entity.type === 'prop',
  );

	  const renderReferenceUploadPrompt = () => {
	    if (!isReferenceUploadCheckpoint) {
	      return null;
	    }
	    const targets = [
	      { tab: 'cast' as const, label: 'Cast', count: castCount, Icon: Users },
	      { tab: 'locations' as const, label: 'Locations', count: locationCount, Icon: MapPin },
	      { tab: 'props' as const, label: 'Props', count: propCount, Icon: Package },
	    ];
	    return (
	      <div className="reference-upload-prompt">
	        <div className="reference-upload-prompt-icon" aria-hidden="true">
	          <Upload size={18} />
	        </div>
	        <div className="reference-upload-prompt-copy">
	          <span className="outline-artifact-kicker">Reference Upload</span>
	          <h3>Add the images you already have</h3>
	          <p>
	            Upload cast, location, and prop references now. Empty cards will be generated after this checkpoint.
	          </p>
	        </div>
	        <div className="reference-upload-prompt-actions">
	          {targets.map(({ tab, label, count, Icon }) => (
	            <button
	              key={tab}
	              type="button"
	              className="reference-upload-target"
	              onClick={() => setActiveTab(tab)}
	            >
	              <Icon size={15} />
	              <span>{label}</span>
	              <strong>{count}</strong>
	            </button>
	          ))}
	        </div>
	      </div>
	    );
	  };

  const renderOutlineArtifacts = () => {
    if (!skeletonPlan) {
      return null;
    }
    const summary = skeletonPlan.summary ?? skeletonPlan.bible?.summary;
    const bible = skeletonPlan.bible;
    const scenePacks = skeletonPlan.scenePacks ?? [];
    const castNames = entityNames(bible?.cast, 'cast_id');
    const locationNames = entityNames(bible?.locations, 'location_id');
    const propNames = entityNames(bible?.props, 'prop_id');
    const positionTemplates = scenePacks.filter((pack) => pack.positionBlockPlan && Object.keys(pack.positionBlockPlan).length > 0).length;

    return (
      <div className="outline-artifact-review">
        <div className="outline-artifact-summary">
          <div>
            <span className="outline-artifact-kicker">Bible Summary</span>
            <h3>{summary?.storyPremise || 'Story foundation pending'}</h3>
            {summary?.arcSummary ? <p>{summary.arcSummary}</p> : summary?.foundationExcerpt ? <p>{summary.foundationExcerpt}</p> : null}
          </div>
          <div className="outline-artifact-counts">
            <span>{summary?.entityCounts?.cast ?? castNames.length} cast</span>
            <span>{summary?.entityCounts?.locations ?? locationNames.length} locations</span>
            <span>{summary?.entityCounts?.props ?? propNames.length} props</span>
            <span>{scenePacks.length} scene packs</span>
          </div>
          {summary?.thematicThroughLines?.length ? (
            <div className="outline-artifact-themes">
              {summary.thematicThroughLines.slice(0, 4).map((theme) => (
                <span key={theme}>{theme}</span>
              ))}
            </div>
          ) : null}
        </div>

        <div className="outline-artifact-grid">
          <div className="outline-artifact-panel">
            <span className="outline-artifact-kicker">Cast + Variants</span>
            <p>{castNames.slice(0, 8).join(', ') || 'No cast extracted yet.'}</p>
          </div>
          <div className="outline-artifact-panel">
            <span className="outline-artifact-kicker">Locations</span>
            <p>{locationNames.slice(0, 8).join(', ') || 'No locations extracted yet.'}</p>
          </div>
          <div className="outline-artifact-panel">
            <span className="outline-artifact-kicker">Props</span>
            <p>{propNames.slice(0, 8).join(', ') || 'No props extracted yet.'}</p>
          </div>
          <div className="outline-artifact-panel">
            <span className="outline-artifact-kicker">Position Templates</span>
            <p>{positionTemplates}/{scenePacks.length} scene packs include cast, prop, and location block requirements.</p>
          </div>
        </div>

        {scenePacks.length ? (
          <div className="outline-scene-pack-list">
            {scenePacks.slice(0, 4).map((pack) => {
              const contract = pack.contract ?? {};
              const frameBudget = typeof contract.frame_budget === 'number' || typeof contract.frame_budget === 'string'
                ? String(contract.frame_budget)
                : 'auto';
              const timeOfDay = typeof contract.time_of_day === 'string' ? contract.time_of_day : '';
              return (
                <div key={pack.sceneId} className="outline-scene-pack">
                  <span className="outline-artifact-kicker">Scene Pack {pack.sceneNumber}</span>
                  <strong>{pack.title || pack.sceneId}</strong>
                  {pack.summary ? <p>{pack.summary}</p> : null}
                  <div className="outline-artifact-counts">
                    <span>{frameBudget} frames</span>
                    {timeOfDay ? <span>{timeOfDay}</span> : null}
                    <span>{dialogueCount(pack.dialogueBySpeaker)} dialogue turns</span>
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    );
  };

  const renderSkeletonApproval = () => (
    <div style={{ maxWidth: '800px', margin: '0 auto' }}>
      <div style={{ textAlign: 'center', marginBottom: '32px' }}>
        <div 
          style={{ 
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 16px',
            background: 'var(--accent-dim)',
            borderRadius: '20px',
            marginBottom: '16px'
          }}
        >
          <span style={{ fontSize: '13px', color: 'var(--accent)' }}>
            Context Review is ready
          </span>
        </div>
        <h2 style={{ fontSize: '28px', fontWeight: 600, marginBottom: '8px' }}>
          Review Your Materials
        </h2>
        <p style={{ color: 'var(--text-secondary)' }}>
          Organize the idea, entity notes, and uploaded references before the next build step.
        </p>
      </div>

      {renderOutlineArtifacts()}

      <div className="skeleton-viewer" style={{ marginBottom: '24px' }}>
        {skeletonPlan ? (
          <IdeaContextReview />
        ) : (
          <div style={{ textAlign: 'center', padding: '40px' }}>
            <div className="loading-dots" style={{ justifyContent: 'center', marginBottom: '16px' }}>
              <span /><span /><span />
            </div>
            <p style={{ color: 'var(--text-secondary)' }}>
              Preparing context review...
            </p>
          </div>
        )}
      </div>

      <div style={{ textAlign: 'center', color: 'var(--text-secondary)', fontSize: '13px' }}>
        Continue is available from the top-right navigation once the next review gate is ready.
      </div>
    </div>
  );

  const renderScriptApproval = () => (
    <div style={{ maxWidth: '1000px', margin: '0 auto' }}>
      <div style={{ textAlign: 'center', marginBottom: '32px' }}>
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 16px',
            background: 'var(--accent-dim)',
            borderRadius: '20px',
            marginBottom: '16px'
          }}
        >
	        <span style={{ fontSize: '13px', color: 'var(--accent)' }}>
	            {isReferenceUploadCheckpoint ? 'Reference Upload is ready' : 'Script Review is ready'}
	          </span>
	        </div>
	        <h2 style={{ fontSize: '28px', fontWeight: 600, marginBottom: '8px' }}>
	          {isReferenceUploadCheckpoint ? 'Review Script and Add References' : 'Review the Script'}
	        </h2>
	        <p style={{ color: 'var(--text-secondary)' }}>
	          {isReferenceUploadCheckpoint
	            ? 'Check the generated script, then upload any cast, location, or prop references before reference assets are created.'
	            : 'Check the generated scene flow, cast, locations, props, dialogue, and frame plan before reference assets are created.'}
	        </p>
	      </div>

	      {renderReferenceUploadPrompt()}

      {scriptText || skeletonPlan ? (
        <ShotListView
          skeletonPlan={skeletonPlan}
          scriptText={scriptText}
          dialogueBlocks={dialogueBlocks}
          storyboardFrames={storyboardFrames}
          timelineFrames={timelineFrames}
          showRaw={showRawScript}
          onToggleRaw={() => setShowRawScript((value) => !value)}
        />
      ) : (
        <div style={{ textAlign: 'center', padding: '40px' }}>
          <div className="loading-dots" style={{ justifyContent: 'center', marginBottom: '16px' }}>
            <span /><span /><span />
          </div>
          <p style={{ color: 'var(--text-secondary)' }}>
            Preparing script review...
          </p>
        </div>
      )}

      <div style={{ textAlign: 'center', color: 'var(--text-secondary)', fontSize: '13px', marginTop: '24px' }}>
        Continue is available from the top-right navigation once the script is ready to approve.
      </div>
    </div>
  );

  const renderReferenceAssetApproval = () => (
    <div style={{ maxWidth: '1000px', margin: '0 auto' }}>
      <div style={{ textAlign: 'center', marginBottom: '32px' }}>
        <div 
          style={{ 
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '8px 16px',
            background: 'var(--accent-dim)',
            borderRadius: '20px',
            marginBottom: '16px'
          }}
        >
          <span style={{ fontSize: '13px', color: 'var(--accent)' }}>
            Assets are ready for review
          </span>
        </div>
        <h2 style={{ fontSize: '28px', fontWeight: 600, marginBottom: '8px' }}>
          Review Reference Assets
        </h2>
        <p style={{ color: 'var(--text-secondary)' }}>
          Check the generated cast, location, and prop references before frame generation.
        </p>
      </div>

      <div className="entity-grid entity-grid-cast" style={{ marginBottom: '24px' }}>
        {referenceAssets.map((entity) => {
          const imageUrl = entity.thumbnailUrl || entity.imageUrl;
          const isLocation = entity.type === 'location';
          const isCast = entity.type === 'cast' || entity.type === 'cast_variant';
          const cardClassName = [
            'entity-card',
            isLocation ? 'entity-card-wide' : '',
            isCast ? 'entity-card-cast' : '',
            imageUrl ? 'has-image' : '',
          ].filter(Boolean).join(' ');
          const imageClassName = [
            'entity-card-image',
            isLocation ? 'wide' : '',
            isCast ? 'cast' : '',
          ].filter(Boolean).join(' ');
          const tabTarget = entity.type === 'location'
            ? 'locations'
            : entity.type === 'prop'
              ? 'props'
              : 'cast';
          return (
            <div
              key={entity.id}
              className={cardClassName}
              role="button"
              tabIndex={0}
              onClick={() => setActiveTab(tabTarget)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  setActiveTab(tabTarget);
                }
              }}
            >
              {imageUrl ? (
                <>
                  <div className={imageClassName}>
                    <img src={imageUrl} alt={entity.name} loading="lazy" />
                  </div>
                  <div className="entity-card-name-pill">
                    <span>{entity.name}</span>
                  </div>
                  <div className="entity-card-overlay">
                    <div className="entity-card-overlay-header">
                      <strong className="entity-card-name-overlay">{entity.name}</strong>
                      <span className="entity-card-type-overlay">{referenceAssetLabel(entity)}</span>
                    </div>
                    {entity.description && (
                      <p className="entity-card-story-summary entity-card-story-summary-overlay">{entity.description}</p>
                    )}
                  </div>
                </>
              ) : (
                <>
                  <div className="entity-card-empty-state">
                    <p className="entity-card-empty-copy">Image pending</p>
                  </div>
                  <div className="entity-card-info">
                    <span className="entity-card-name">{entity.name}</span>
                    <span className="entity-card-type">{referenceAssetLabel(entity)}</span>
                  </div>
                </>
              )}
            </div>
          );
        })}
        {referenceAssets.length === 0 && (
          <div style={{
            gridColumn: '1 / -1',
            textAlign: 'center',
            padding: '40px 20px',
            color: 'var(--text-secondary)',
            background: 'var(--bg-secondary)',
            borderRadius: '12px',
            border: '1px dashed var(--border-subtle)'
          }}>
            <p>Reference assets are still being prepared.</p>
          </div>
        )}
      </div>

      <div style={{ textAlign: 'center', color: 'var(--text-secondary)', fontSize: '13px' }}>
        Continue is available from the top-right navigation once the next review gate is ready.
      </div>
    </div>
  );

  const renderTimelineReview = () => {
    const selectedFrame = timelineFrames.find(f => f.id === selectedFrameId);
    
    return (
      <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
        {/* Main Preview */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div 
            style={{ 
              flex: 1,
              background: 'var(--bg-primary)',
              borderRadius: '12px',
              overflow: 'hidden',
              position: 'relative'
            }}
          >
            {selectedFrame?.imageUrl ? (
              <img 
                src={selectedFrame.imageUrl} 
                alt="Frame preview"
                style={{ width: '100%', height: '100%', objectFit: 'contain' }}
              />
            ) : (
              <div style={{ 
                display: 'flex', 
                alignItems: 'center', 
                justifyContent: 'center',
                height: '100%',
                flexDirection: 'column',
                gap: '16px'
              }}>
                <Play size={48} style={{ color: 'var(--text-muted)' }} />
                <p style={{ color: 'var(--text-secondary)' }}>
                  Select a frame to preview
                </p>
              </div>
            )}

            {/* Dialogue Overlay — renders the frame-specific caption chunk.
                Uses the authoritative linkage (dialogue.linkedFrameIds
                OR selectedFrame.dialogueIds) so reaction / listener
                frames the line is audible on don't echo its text.
                When no segment matches this frame, only the primary
                visual frame gets the full text; other linked frames
                (reactions) render silently. Falls back to the sequence
                range only when no authoritative linkage exists. */}
            {selectedFrame && dialogueBlocks
              .filter(d => {
                const frameDialogueIds = new Set<string>(selectedFrame.dialogueIds ?? []);
                if (selectedFrame.dialogueId) frameDialogueIds.add(selectedFrame.dialogueId);
                const hasAuthoritative =
                  (d.linkedFrameIds?.length ?? 0) > 0 || frameDialogueIds.size > 0;
                if (hasAuthoritative) {
                  return (
                    d.linkedFrameIds?.includes(selectedFrame.id) === true ||
                    frameDialogueIds.has(d.id)
                  );
                }
                return d.startFrame <= selectedFrame.sequence && d.endFrame >= selectedFrame.sequence;
              })
              .map(dialogue => {
                const segments = dialogue.frameSegments;
                let chunk: string | null;
                if (segments && segments.length) {
                  chunk = segments.find(seg => seg.frameId === selectedFrame.id)?.text ?? null;
                } else if (dialogue.primaryVisualFrameId) {
                  chunk = dialogue.primaryVisualFrameId === selectedFrame.id ? dialogue.text : null;
                } else {
                  chunk = selectedFrame.sequence === dialogue.startFrame ? dialogue.text : null;
                }
                if (!chunk) return null;
                return (
                  <div
                    key={dialogue.id}
                    style={{
                      position: 'absolute',
                      bottom: '80px',
                      left: '50%',
                      transform: 'translateX(-50%)',
                      background: 'rgba(11, 13, 16, 0.9)',
                      padding: '12px 20px',
                      borderRadius: '8px',
                      borderLeft: '3px solid var(--accent)',
                      maxWidth: '60%',
                    }}
                  >
                    <p style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                      {dialogue.character}
                    </p>
                    <p style={{ fontFamily: 'IBM Plex Serif, serif', fontSize: '15px' }}>
                      "{chunk}"
                    </p>
                  </div>
                );
              })}

            {/* Video Controls */}
            <div style={{
              position: 'absolute',
              bottom: 0,
              left: 0,
              right: 0,
              padding: '16px',
              background: 'linear-gradient(transparent, rgba(11, 13, 16, 0.9))',
              display: 'flex',
              alignItems: 'center',
              gap: '16px'
            }}>
              <button style={{ 
                width: '36px', 
                height: '36px', 
                borderRadius: '50%', 
                background: 'var(--accent)',
                border: 'none',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--bg-primary)',
                cursor: 'pointer'
              }}>
                <Play size={16} fill="currentColor" />
              </button>
              <button style={{ color: 'var(--text-secondary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                <SkipBack size={18} />
              </button>
              <button style={{ color: 'var(--text-secondary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                <SkipForward size={18} />
              </button>
              <div style={{ flex: 1, height: '4px', background: 'var(--bg-tertiary)', borderRadius: '2px', cursor: 'pointer' }}>
                <div style={{ width: '30%', height: '100%', background: 'var(--accent)', borderRadius: '2px' }} />
              </div>
              <span style={{ fontFamily: 'IBM Plex Mono, monospace', fontSize: '12px', color: 'var(--text-secondary)' }}>
                00:12 / 00:45
              </span>
              <button style={{ color: 'var(--text-secondary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                <Volume2 size={18} />
              </button>
              <button style={{ color: 'var(--text-secondary)', background: 'none', border: 'none', cursor: 'pointer' }}>
                <Maximize size={18} />
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  };

  const renderVideoPreview = () => (
    <FullVideoPreview
      fullVideoUrl={reports.finalExport || null}
      timelineFrames={timelineFrames}
      selectedFrameId={selectedFrameId}
      onExportClick={() => setIsExportWizardOpen(true)}
    />
  );

  const renderContent = () => {
    switch (status) {
      case 'skeleton_review':
        return renderSkeletonApproval();
      case 'entity_review':
        return renderScriptApproval();
      case 'reference_review':
        return renderReferenceAssetApproval();
      case 'timeline_review':
        return renderTimelineReview();
      case 'complete':
      case 'generating_video':
        return renderVideoPreview();
      default:
        return (
          <div style={{ 
            display: 'flex', 
            alignItems: 'center', 
            justifyContent: 'center',
            height: '100%',
            flexDirection: 'column',
            gap: '16px'
          }}>
            <div className="loading-dots">
              <span /><span /><span />
            </div>
            <p style={{ color: 'var(--text-secondary)' }}>
              Working on your production...
            </p>
          </div>
        );
    }
  };

  return (
    <div className="main-stage">
      <div className="stage-content">
        {renderContent()}
      </div>
    </div>
  );
}


// ─── Full-video preview ──────────────────────────────────────────────
// Extracted into its own component so it can own a <video> ref and a
// seek-on-selection effect without violating the Rules of Hooks
// (renderVideoPreview was a plain function on MainStage, so hooks had
// to live at the parent level — too noisy for the parent and it meant
// the effect ran even when the video preview wasn't mounted).

type FullVideoPreviewProps = {
  fullVideoUrl: string | null;
  timelineFrames: TimelineFrame[];
  selectedFrameId: string | null;
  onExportClick: () => void;
};

function FullVideoPreview({
  fullVideoUrl,
  timelineFrames,
  selectedFrameId,
  onExportClick,
}: FullVideoPreviewProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);

  // Poster: first frame that has an image so the player isn't empty
  // while the final-export .mp4 is still buffering.
  const posterUrl = useMemo(() => {
    const first = timelineFrames.find((frame) => frame.imageUrl || frame.thumbnailUrl);
    return first?.thumbnailUrl || first?.imageUrl || undefined;
  }, [timelineFrames]);

  // Offset of the selected frame within the assembled program, in
  // seconds. Each frame contributes `duration` to the final video in
  // timeline order, so the start time of frame N = Σ frames[0..N-1].duration.
  // Trims on individual clips are already baked into the stitched
  // final export (worker assembles post-trim), so duration is the
  // correct per-frame contribution for seek math here.
  const selectedFrameOffset = useMemo(() => {
    if (!selectedFrameId) return null;
    let offset = 0;
    for (const frame of timelineFrames) {
      if (frame.id === selectedFrameId) {
        return offset;
      }
      const d = Number(frame.duration);
      offset += Number.isFinite(d) && d > 0 ? d : 0;
    }
    // selectedFrameId wasn't in timelineFrames — ignore.
    return null;
  }, [selectedFrameId, timelineFrames]);

  // Apply the seek whenever the offset changes. If the <video>'s
  // metadata isn't loaded yet (readyState < HAVE_METADATA),
  // currentTime assignment silently no-ops on some browsers, so we
  // also attach a one-shot loadedmetadata handler that replays the
  // pending seek. The ref holds the most recent target so an event
  // firing after multiple selections lands on the latest one.
  const pendingSeekRef = useRef<number | null>(null);
  useEffect(() => {
    if (!fullVideoUrl || selectedFrameOffset == null) return;
    pendingSeekRef.current = selectedFrameOffset;
    const video = videoRef.current;
    if (!video) return;
    // readyState 1 = HAVE_METADATA; assigning currentTime below that
    // is a silent no-op on Safari.
    if (video.readyState >= 1) {
      try {
        video.currentTime = selectedFrameOffset;
      } catch {
        // Ignore — edge case where the element is being torn down.
      }
    }
  }, [fullVideoUrl, selectedFrameOffset]);

  // One-shot handler that drains any pending seek once metadata
  // arrives. Rebinds whenever the video src changes (key on
  // fullVideoUrl via the <video key=…> below remounts the element).
  const handleLoadedMetadata = () => {
    const video = videoRef.current;
    if (!video) return;
    const pending = pendingSeekRef.current;
    if (pending != null) {
      try {
        video.currentTime = pending;
      } catch {
        // Ignore.
      }
    }
  };

  return (
    <div style={{ maxWidth: '1100px', margin: '0 auto', height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div
        className="video-player"
        style={{
          flex: 1,
          position: 'relative',
          background: 'var(--bg-primary)',
          borderRadius: '12px',
          overflow: 'hidden',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        {fullVideoUrl ? (
          <video
            key={fullVideoUrl}
            ref={videoRef}
            src={fullVideoUrl}
            poster={posterUrl}
            controls
            playsInline
            preload="metadata"
            onLoadedMetadata={handleLoadedMetadata}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'contain',
              background: '#000',
            }}
          />
        ) : (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexDirection: 'column',
              gap: '20px',
              padding: '48px',
              textAlign: 'center',
            }}
          >
            <div
              style={{
                width: '72px',
                height: '72px',
                borderRadius: '50%',
                background: 'var(--accent-dim)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Play size={28} style={{ color: 'var(--accent)', marginLeft: '3px' }} />
            </div>
            <div>
              <h3 style={{ fontSize: '20px', fontWeight: 600, marginBottom: '8px' }}>
                Final video is rendering
              </h3>
              <p style={{ color: 'var(--text-secondary)', fontSize: '14px', maxWidth: '480px' }}>
                Once every approved clip finishes rendering, the stitched program shows up here. Click any clip in the timeline below to preview it in a pop-up while you wait.
              </p>
            </div>
          </div>
        )}
      </div>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '16px',
          marginTop: '20px',
          padding: '0 4px',
        }}
      >
        <p style={{ color: 'var(--text-secondary)', fontSize: '13px', margin: 0 }}>
          Select a frame in the timeline to jump the playhead to that clip's start.
        </p>
        <button
          type="button"
          className="btn-accent"
          onClick={onExportClick}
          disabled={!fullVideoUrl}
          style={{
            padding: '10px 18px',
            borderRadius: '8px',
            opacity: fullVideoUrl ? 1 : 0.5,
            cursor: fullVideoUrl ? 'pointer' : 'not-allowed',
          }}
        >
          Export final video
        </button>
      </div>
    </div>
  );
}
