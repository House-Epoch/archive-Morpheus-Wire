// Mobile Timeline Tray Component
import { createPortal } from 'react-dom';
import { useEffect, useMemo, useRef } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { captureEditObservation, type EditObservation } from '../services/checkpointEdits';
import { useLongPress } from '../hooks/useLongPress';
import { X, Image, FileText, Play } from 'lucide-react';
import type { BeatFrameSet, MediaView, TimelineFrame } from '../types';
import { MediaImage } from './MediaImage';
import { dialogueCaptionEntriesForFrame } from '../lib/dialogueDisplay';

function TimelineFrameCard({
  frame,
  dialogueCaption,
  selectedFrameId,
  mediaView,
  onLongPress,
  onSelect,
}: {
  frame: TimelineFrame;
  dialogueCaption?: string;
  selectedFrameId: string | null;
  mediaView: MediaView;
  onLongPress: (frame: TimelineFrame) => void;
  onSelect: (frame: TimelineFrame) => void;
}) {
  const { handlers, isPressing } = useLongPress({
    onLongPress: () => onLongPress(frame),
    onClick: () => onSelect(frame),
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
      data-mobile-frame-id={frame.id}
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
        {dialogueCaption && (() => {
          const preview = dialogueCaption.length > 40 ? `${dialogueCaption.substring(0, 40)}...` : dialogueCaption;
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
    beatFrameSets,
    dialogueBlocks,
    selectedFrameId, 
    setSelectedFrameId,
    mediaView,
    setMediaView,
    isTimelineTrayOpen,
    setIsTimelineTrayOpen,
    injectFocusToChat,
    currentProject,
    hydrateWorkspace,
    isObserver,
  } = useMorpheusStore();
  const selectionTimersRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    const selectionTimers = selectionTimersRef.current;
    return () => {
      selectionTimers.forEach((timer) => window.clearTimeout(timer));
      selectionTimers.clear();
    };
  }, []);

  const resolvedBeatFrameSets = useMemo<BeatFrameSet[]>(() => {
    if (beatFrameSets.length > 0) return beatFrameSets;
    const grouped = new Map<string, TimelineFrame[]>();
    timelineFrames.forEach((frame, index) => {
      const beatId = frame.beatId || frame.sceneId || `legacy_beat_${Math.floor(index / 6) + 1}`;
      grouped.set(beatId, [...(grouped.get(beatId) || []), frame]);
    });
    return Array.from(grouped.entries()).map(([beatId, frames], index) => ({
      beatId,
      sequence: index + 1,
      sceneId: frames[0]?.sceneId,
      frameIds: frames.map((frame) => frame.id),
      frames,
      selectedFrameId: frames.find((frame) => frame.isHero)?.id || frames[0]?.id || null,
      expectedFrameCount: frames.length,
      readyFrameCount: frames.filter((frame) => frame.status === 'complete' && Boolean(frame.imageUrl)).length,
      boardApproved: true,
      ready: frames.length > 0 && frames.every((frame) => frame.status === 'complete' && Boolean(frame.imageUrl)),
    }));
  }, [beatFrameSets, timelineFrames]);

  const getDialogueCaptionForFrame = (frame: typeof timelineFrames[0]) =>
    dialogueCaptionEntriesForFrame(frame, dialogueBlocks)[0]?.text || '';

  const handleFrameLongPress = (frame: typeof timelineFrames[0]) => {
    injectFocusToChat({
      type: 'frame',
      id: frame.id,
      name: `Frame ${frame.sequence}`,
    });
    setIsTimelineTrayOpen(false);
  };

  const handleFrameClick = (beatSet: BeatFrameSet, frame: TimelineFrame) => {
    const previousSelectedId = selectedFrameId;
    setSelectedFrameId(frame.id);
    document.querySelector<HTMLElement>(`[data-mobile-frame-id="${CSS.escape(frame.id)}"]`)
      ?.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' });
    if (isObserver || !currentProject || frame.status !== 'complete' || !frame.imageUrl || beatSet.selectedFrameId === frame.id) return;
    let observation: EditObservation;
    try { observation = captureEditObservation(currentProject.id); }
    catch { setSelectedFrameId(previousSelectedId); return; }
    const existing = selectionTimersRef.current.get(beatSet.beatId);
    if (existing !== undefined) window.clearTimeout(existing);
    const timer = window.setTimeout(() => {
      selectionTimersRef.current.delete(beatSet.beatId);
      void API.timeline.selectHeroFrame(currentProject.id, beatSet.beatId, frame.id, observation)
        .then(() => API.workspace.get(currentProject.id))
        .then(hydrateWorkspace)
        .catch(() => {
          // Persist failed — restore the prior selection so UI matches server.
          setSelectedFrameId(previousSelectedId);
        });
    }, 240);
    selectionTimersRef.current.set(beatSet.beatId, timer);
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

        {/* Horizontal beat pages; each page vertically snap-scrolls its authored frames. */}
        <div style={{
          flex: 1,
          overflowX: 'auto',
          overflowY: 'hidden',
          padding: '12px',
          scrollSnapType: 'x mandatory',
        }}>
          <div style={{ display: 'flex', height: '100%', gap: '12px' }}>
            {resolvedBeatFrameSets.map((beatSet) => (
              <section
                key={beatSet.beatId}
                style={{
                  minWidth: '100%',
                  height: '100%',
                  display: 'grid',
                  gridTemplateRows: 'auto minmax(0, 1fr)',
                  gap: '8px',
                  scrollSnapAlign: 'center',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: 'var(--text-muted)' }}>
                  <strong style={{ color: 'var(--text-primary)' }}>Beat {beatSet.sequence}</strong>
                  <span>{beatSet.readyFrameCount}/6 frames ready</span>
                </div>
                <div style={{ overflowY: 'auto', scrollSnapType: 'y mandatory', display: 'grid', gap: '12px' }}>
                  {beatSet.frames.map((frame) => (
                    <div key={frame.id} style={{ scrollSnapAlign: 'center' }}>
                      <TimelineFrameCard
                        frame={frame}
                        dialogueCaption={getDialogueCaptionForFrame(frame)}
                        selectedFrameId={selectedFrameId}
                        mediaView={mediaView}
                        onLongPress={handleFrameLongPress}
                        onSelect={(selected) => handleFrameClick(beatSet, selected)}
                      />
                    </div>
                  ))}
                </div>
              </section>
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
            {resolvedBeatFrameSets.filter((beatSet) => beatSet.ready).length}/{resolvedBeatFrameSets.length} beats ready. The selected frame is timeline media.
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
