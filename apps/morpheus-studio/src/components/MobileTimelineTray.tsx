// Mobile Timeline Tray Component
import { createPortal } from 'react-dom';
import { useMorpheusStore } from '../store';
import { useLongPress } from '../hooks/useLongPress';
import { X, Image, FileText, Play } from 'lucide-react';
import type { DialogueBlock, MediaView, TimelineFrame } from '../types';
import { MediaImage } from './MediaImage';

function TimelineFrameCard({
  frame,
  dialogue,
  selectedFrameId,
  mediaView,
  onLongPress,
  onSelect,
}: {
  frame: TimelineFrame;
  dialogue?: DialogueBlock;
  selectedFrameId: string | null;
  mediaView: MediaView;
  onLongPress: (frame: TimelineFrame) => void;
  onSelect: (frameId: string) => void;
}) {
  const { handlers, isPressing } = useLongPress({
    onLongPress: () => onLongPress(frame),
    onClick: () => onSelect(frame.id),
    ms: 600,
  });

  const renderMediaContent = () => {
    switch (mediaView) {
      case 'prompt':
        return (
          <div style={{
            padding: '6px',
            fontSize: '9px',
            color: 'var(--text-secondary)',
            overflow: 'hidden',
            lineHeight: 1.2,
          }}>
            {frame.prompt.substring(0, 50)}...
          </div>
        );
      case 'video':
        return (
          <div style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            height: '100%',
            background: 'var(--bg-tertiary)',
          }}>
            <Play size={16} style={{ color: 'var(--accent)' }} />
          </div>
        );
      case 'image':
      default:
        return frame.thumbnailUrl || frame.imageUrl ? (
          <MediaImage
            src={frame.thumbnailUrl || frame.imageUrl}
            alt={`Frame ${frame.sequence}`}
            loading="lazy"
            style={{ width: '100%', height: '100%' }}
          />
        ) : (
          <div style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            height: '100%',
            background: 'var(--bg-tertiary)',
          }}>
            <Image size={18} style={{ color: 'var(--text-muted)' }} />
          </div>
        );
    }
  };

  return (
    <div
      {...handlers}
      style={{
        position: 'relative',
        borderRadius: '8px',
        overflow: 'hidden',
        border: selectedFrameId === frame.id
          ? '2px solid var(--accent)'
          : isPressing
            ? '2px solid var(--success)'
            : '2px solid transparent',
        transform: isPressing ? 'scale(0.98)' : 'scale(1)',
        transition: 'all 0.2s ease',
      }}
    >
      <div style={{ aspectRatio: '16/9' }}>
        {renderMediaContent()}
      </div>

      <div style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        padding: '8px',
        background: 'linear-gradient(to top, rgba(0,0,0,0.8), transparent)',
      }}>
        <div style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
          <span style={{ fontSize: '12px', fontWeight: 500 }}>
            Frame #{frame.sequence}
          </span>
          <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
            {frame.duration}s
          </span>
        </div>
        {dialogue && (() => {
          // Show this frame's caption chunk when the line was split;
          // fall back to the full line for short ones.
          const chunk =
            dialogue.frameSegments?.find(seg => seg.frameId === frame.id)?.text
            ?? dialogue.text;
          const preview = chunk.length > 40 ? `${chunk.substring(0, 40)}...` : chunk;
          return (
            <p style={{
              fontSize: '10px',
              color: 'var(--text-secondary)',
              marginTop: '4px',
              fontStyle: 'italic',
            }}>
              "{preview}"
            </p>
          );
        })()}
      </div>

      {isPressing && (
        <div style={{
          position: 'absolute',
          inset: 0,
          background: 'rgba(16, 185, 129, 0.2)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}>
          <span style={{
            padding: '6px 12px',
            background: 'var(--success)',
            borderRadius: '12px',
            fontSize: '12px',
            fontWeight: 500,
            color: 'var(--bg-primary)',
          }}>
            Hold to focus
          </span>
        </div>
      )}
    </div>
  );
}

export function MobileTimelineTray() {
  const trayTopOffset = 84;
  const { 
    timelineFrames, 
    dialogueBlocks,
    selectedFrameId, 
    setSelectedFrameId,
    mediaView,
    setMediaView,
    isTimelineTrayOpen,
    setIsTimelineTrayOpen,
    injectFocusToChat,
  } = useMorpheusStore();

  const getDialogueForFrame = (frame: typeof timelineFrames[0]) => {
    // Prefer authoritative linkage (linkedFrameIds or the frame's
    // dialogueIds) over the sequence range. The old sequence-only
    // check pulled dialogue onto every frame between startFrame and
    // endFrame, which over-included reaction frames and caused
    // duplicated "triple dialogue shots" on neighbouring frames.
    const frameDialogueIds = new Set<string>(frame.dialogueIds ?? []);
    if (frame.dialogueId) frameDialogueIds.add(frame.dialogueId);

    return dialogueBlocks.find((d) => {
      const hasAuthoritative =
        (d.linkedFrameIds?.length ?? 0) > 0 || frameDialogueIds.size > 0;
      if (hasAuthoritative) {
        return (
          d.linkedFrameIds?.includes(frame.id) === true ||
          frameDialogueIds.has(d.id)
        );
      }
      return d.startFrame <= frame.sequence && d.endFrame >= frame.sequence;
    });
  };

  const handleFrameLongPress = (frame: typeof timelineFrames[0]) => {
    injectFocusToChat({
      type: 'frame',
      id: frame.id,
      name: `Frame ${frame.sequence}`,
    });
    setIsTimelineTrayOpen(false);
  };

  const handleFrameClick = (frameId: string) => {
    setSelectedFrameId(frameId);
  };

  if (!isTimelineTrayOpen) return null;

  return createPortal(
    <>
      {/* Backdrop */}
      <div 
        data-testid="mobile-timeline-backdrop"
        onClick={() => setIsTimelineTrayOpen(false)}
        style={{
          position: 'fixed',
          top: trayTopOffset,
          right: 0,
          bottom: 0,
          left: 0,
          background: 'rgba(0, 0, 0, 0.5)',
          zIndex: 150,
        }}
      />
      
      {/* Tray */}
      <div
        data-testid="mobile-timeline-tray"
        style={{
        position: 'fixed',
        top: trayTopOffset,
        right: 0,
        bottom: 12,
        width: '85%',
        maxWidth: '360px',
        background: 'var(--bg-secondary)',
        borderLeft: '1px solid var(--border-subtle)',
        borderRadius: '24px 0 0 24px',
        zIndex: 200,
        display: 'flex',
        flexDirection: 'column',
        animation: 'slideInRight 0.3s ease',
      }}
      >
        {/* Header */}
        <div style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '16px',
          borderBottom: '1px solid var(--border-subtle)',
        }}>
          <span style={{ fontSize: '16px', fontWeight: 600 }}>Timeline</span>
          <button
            data-testid="mobile-timeline-close"
            aria-label="Close timeline tray"
            onClick={() => setIsTimelineTrayOpen(false)}
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--text-secondary)',
              padding: '8px',
            }}
          >
            <X size={24} />
          </button>
        </div>

        {/* Media View Toggle */}
        <div style={{
          display: 'flex',
          gap: '4px',
          padding: '12px 16px',
          borderBottom: '1px solid var(--border-subtle)',
        }}>
          {(['image', 'prompt', 'video'] as const).map((view) => (
            <button
              key={view}
              onClick={() => setMediaView(view)}
              style={{
                flex: 1,
                padding: '8px',
                background: mediaView === view ? 'var(--accent)' : 'var(--bg-primary)',
                border: 'none',
                borderRadius: '6px',
                color: mediaView === view ? 'var(--bg-primary)' : 'var(--text-secondary)',
                fontSize: '12px',
                textTransform: 'uppercase',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '4px',
              }}
            >
              {view === 'image' && <Image size={14} />}
              {view === 'prompt' && <FileText size={14} />}
              {view === 'video' && <Play size={14} />}
              {view}
            </button>
          ))}
        </div>

        {/* Frames List */}
        <div style={{
          flex: 1,
          overflowY: 'auto',
          padding: '12px',
        }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            {timelineFrames.map((frame) => (
              <TimelineFrameCard
                key={frame.id}
                frame={frame}
                dialogue={getDialogueForFrame(frame)}
                selectedFrameId={selectedFrameId}
                mediaView={mediaView}
                onLongPress={handleFrameLongPress}
                onSelect={handleFrameClick}
              />
            ))}
          </div>
        </div>

        {/* Footer */}
        <div style={{
          padding: '12px 16px',
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
            {timelineFrames.length} frames. Use Continue in the top bar when review is ready.
          </span>
        </div>
      </div>

      <style>{`
        @keyframes slideInRight {
          from {
            transform: translateX(100%);
          }
          to {
            transform: translateX(0);
          }
        }
      `}</style>
    </>
    ,
    document.body,
  );
}
