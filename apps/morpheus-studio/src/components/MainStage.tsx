import { useMorpheusStore } from '../store';
import { 
  Play,
  SkipBack,
  SkipForward,
  Volume2,
  Maximize
} from 'lucide-react';

export function MainStage() {
  const {
    currentProject,
    skeletonPlan,
    storyboardFrames,
    timelineFrames,
    selectedFrameId,
    dialogueBlocks,
    reports,
    setIsExportWizardOpen,
  } = useMorpheusStore();

  const status = currentProject?.status;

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
            Agent has generated a skeleton plan
          </span>
        </div>
        <h2 style={{ fontSize: '28px', fontWeight: 600, marginBottom: '8px' }}>
          Review Your Story Structure
        </h2>
        <p style={{ color: 'var(--text-secondary)' }}>
          This is the blueprint for your production while Morpheus builds the review pack.
        </p>
      </div>

      <div className="skeleton-viewer" style={{ marginBottom: '24px' }}>
        {skeletonPlan ? (
          skeletonPlan.scenes.map((scene) => (
            <div key={scene.id} className="skeleton-scene">
              <div className="skeleton-scene-header">
                <span className="skeleton-scene-number">Scene {scene.number}</span>
                <span className="skeleton-scene-location">{scene.location}</span>
                <span style={{ 
                  fontSize: '11px', 
                  color: 'var(--text-muted)',
                  marginLeft: 'auto'
                }}>
                  ~{scene.estimatedFrames} frames
                </span>
              </div>
              <p className="skeleton-scene-description">{scene.description}</p>
              {scene.characters.length > 0 && (
                <div style={{ 
                  display: 'flex', 
                  gap: '8px', 
                  marginTop: '8px',
                  flexWrap: 'wrap'
                }}>
                  {scene.characters.map((char) => (
                    <span 
                      key={char}
                      style={{ 
                        fontSize: '11px',
                        padding: '4px 8px',
                        background: 'var(--bg-tertiary)',
                        borderRadius: '4px',
                        color: 'var(--text-secondary)'
                      }}
                    >
                      {char}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        ) : (
          <div style={{ textAlign: 'center', padding: '40px' }}>
            <div className="loading-dots" style={{ justifyContent: 'center', marginBottom: '16px' }}>
              <span /><span /><span />
            </div>
            <p style={{ color: 'var(--text-secondary)' }}>
              Generating skeleton plan...
            </p>
          </div>
        )}
      </div>

      <div style={{ textAlign: 'center', color: 'var(--text-secondary)', fontSize: '13px' }}>
        Continue is available from the top-right navigation once the next review gate is ready.
      </div>
    </div>
  );

  const renderStoryboardApproval = () => (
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
            Storyboard is ready for review
          </span>
        </div>
        <h2 style={{ fontSize: '28px', fontWeight: 600, marginBottom: '8px' }}>
          Review Your Storyboard
        </h2>
        <p style={{ color: 'var(--text-secondary)' }}>
          These are the visual shots that will guide frame generation.
        </p>
      </div>

      <div className="storyboard-grid" style={{ marginBottom: '24px' }}>
        {storyboardFrames.map((frame) => (
          <div key={frame.id} className="storyboard-panel">
            <img src={frame.thumbnailUrl || frame.imageUrl} alt={frame.description} loading="lazy" />
            <div className="storyboard-panel-caption">
              <span style={{ fontWeight: 500 }}>{frame.shotType}:</span>
              <span style={{ color: 'var(--text-secondary)', marginLeft: '4px' }}>
                {frame.description}
              </span>
            </div>
          </div>
        ))}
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

            {/* Dialogue Overlay — renders the frame-specific caption chunk
                when the line was split across multiple frames, otherwise
                the full line on its primary frame. Matches via sequence
                range OR the frame's dialogueIds back-reference so multi
                DLG frames show every linked line. */}
            {selectedFrame && dialogueBlocks
              .filter(d => {
                const covers = d.startFrame <= selectedFrame.sequence && d.endFrame >= selectedFrame.sequence;
                const linked = d.linkedFrameIds?.includes(selectedFrame.id);
                const frameDialogueIds = new Set<string>(selectedFrame.dialogueIds ?? []);
                if (selectedFrame.dialogueId) frameDialogueIds.add(selectedFrame.dialogueId);
                return covers || linked || frameDialogueIds.has(d.id);
              })
              .map(dialogue => {
                const chunk =
                  dialogue.frameSegments?.find(seg => seg.frameId === selectedFrame.id)?.text
                  ?? dialogue.text;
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

  const renderVideoPreview = () => {
    // Preview page plays the FULL assembled program (reports.finalExport),
    // not a single clip. Clip-level playback lives behind the
    // TimelineBar clip modal — clicking a clip in the timeline opens
    // that pop-up and autoplays the individual clip there. Keeping the
    // two surfaces distinct avoids the confusion where users couldn't
    // tell whether they were previewing the stitched program or just a
    // fragment.
    const fullVideoUrl = reports.finalExport || null;
    const firstFrameWithImage = timelineFrames.find((frame) => frame.imageUrl || frame.thumbnailUrl);
    const posterUrl = firstFrameWithImage?.thumbnailUrl || firstFrameWithImage?.imageUrl || undefined;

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
              src={fullVideoUrl}
              poster={posterUrl}
              controls
              playsInline
              preload="metadata"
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
            Click a clip in the timeline to preview it in its own pop-up.
          </p>
          <button
            type="button"
            className="btn-accent"
            onClick={() => setIsExportWizardOpen(true)}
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
  };

  const renderContent = () => {
    switch (status) {
      case 'skeleton_review':
        return renderSkeletonApproval();
      case 'reference_review':
        return renderStoryboardApproval();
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
