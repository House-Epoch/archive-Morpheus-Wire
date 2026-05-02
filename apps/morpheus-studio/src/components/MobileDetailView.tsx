import { useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import { useLongPress } from '../hooks/useLongPress';
import { 
  FileText, 
  Scroll, 
  Users, 
  MapPin, 
  Package, 
  LayoutGrid, 
  Play,
  MessageSquare,
} from 'lucide-react';
import type { TabType, Entity, Scene, StoryboardFrame } from '../types';
import { MediaImage } from './MediaImage';
import { SceneOutlineCard } from './SceneOutlineCard';
import { denoiseScript } from '../lib/scriptFormatter';

type TabPopCtx = {
  skeletonPlan: { scenes?: Array<unknown>; markdown?: string | null } | null | undefined;
  scriptText: string | null | undefined;
  cast: Array<unknown>;
  locations: Array<unknown>;
  props: Array<unknown>;
  storyboardFrames: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }>;
  timelineFrames: Array<{ imageUrl?: string | null; videoUrl?: string | null }>;
  finalExport: string | null | undefined;
};

function isMobileTabPopulated(tabId: TabType, ctx: TabPopCtx): boolean {
  switch (tabId) {
    case 'outline': {
      const scenes = ctx.skeletonPlan?.scenes ?? [];
      return Array.isArray(scenes) && scenes.length > 0
        ? true
        : Boolean((ctx.skeletonPlan?.markdown ?? '').trim());
    }
    case 'script':
      return Boolean((ctx.scriptText ?? '').trim());
    case 'cast':
      return ctx.cast.length > 0;
    case 'locations':
      return ctx.locations.length > 0;
    case 'props':
      return ctx.props.length > 0;
    case 'storyboard':
      return ctx.storyboardFrames.some((f) => f.imageUrl || f.thumbnailUrl);
    case 'video':
      return Boolean(ctx.finalExport) || ctx.timelineFrames.some((f) => f.videoUrl);
    default:
      return true;
  }
}

const tabs: { id: TabType; label: string; icon: React.ElementType }[] = [
  { id: 'outline', label: 'Outline', icon: FileText },
  { id: 'script', label: 'Script', icon: Scroll },
  { id: 'cast', label: 'Cast', icon: Users },
  { id: 'locations', label: 'Locs', icon: MapPin },
  { id: 'props', label: 'Props', icon: Package },
  { id: 'storyboard', label: 'Board', icon: LayoutGrid },
  { id: 'video', label: 'Video', icon: Play },
];

interface FocusTarget {
  type: string;
  id: string;
  name: string;
}

const MOBILE_CARD_PRELOAD_LIMIT = 25;
const MOBILE_CARD_MEDIA_ROOT_MARGIN = '900px 0px';

function HoldToFocusOverlay({ isPressing }: { isPressing: boolean }) {
  if (!isPressing) {
    return null;
  }

  return (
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
  );
}

function OverflowMediaImage({
  src,
  alt,
  eager = false,
}: {
  src?: string | null;
  alt: string;
  eager?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const canObserve = typeof window !== 'undefined' && 'IntersectionObserver' in window;
  const [isVisible, setIsVisible] = useState(() => eager || !canObserve);
  const shouldMount = eager || !canObserve || isVisible;

  useEffect(() => {
    if (eager || !canObserve) {
      return;
    }
    const node = ref.current;
    if (!node) {
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => setIsVisible(entry.isIntersecting),
      { root: null, rootMargin: MOBILE_CARD_MEDIA_ROOT_MARGIN, threshold: 0 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [canObserve, eager]);

  return (
    <div ref={ref} className="overflow-media-slot">
      {src && shouldMount ? (
        <MediaImage
          src={src}
          alt={alt}
          eager={eager}
          loading={eager ? 'eager' : 'lazy'}
          style={{ width: '100%', height: '100%' }}
        />
      ) : (
        <div className="overflow-media-placeholder">
          <span>{src ? 'Ready on scroll' : 'Image pending'}</span>
        </div>
      )}
    </div>
  );
}

function getFocusBorder(isHighlighted: boolean, isPressing: boolean) {
  return isHighlighted || isPressing
    ? '2px solid var(--success)'
    : '1px solid var(--border-subtle)';
}

function OutlineSceneCard({
  scene,
  entities,
  isHighlighted,
  onFocus,
}: {
  scene: Scene;
  entities: Entity[];
  isHighlighted: boolean;
  onFocus: (item: FocusTarget) => void;
}) {
  const { handlers, isPressing } = useLongPress({
    onLongPress: () => onFocus({ type: 'scene', id: scene.id, name: `Scene ${scene.number}` }),
    ms: 600,
  });

  return (
    <SceneOutlineCard
      scene={scene}
      entities={entities}
      selected={isHighlighted || isPressing}
      compact
      rootProps={{
        ...handlers,
        style: {
          border: getFocusBorder(isHighlighted, isPressing),
          position: 'relative',
        },
      }}
      overlay={<HoldToFocusOverlay isPressing={isPressing} />}
    />
  );
}

function EntityFocusCard({
  entity,
  isHighlighted,
  onFocus,
  icon: Icon,
  aspectRatio,
  eager = false,
}: {
  entity: Entity;
  isHighlighted: boolean;
  onFocus: (item: FocusTarget) => void;
  icon: React.ElementType;
  aspectRatio: string;
  eager?: boolean;
}) {
  const { handlers, isPressing } = useLongPress({
    onLongPress: () => onFocus({ type: 'entity', id: entity.id, name: entity.name }),
    ms: 600,
  });

  return (
    <div
      {...handlers}
      style={{
        position: 'relative',
        borderRadius: '10px',
        overflow: 'hidden',
        border: getFocusBorder(isHighlighted, isPressing),
      }}
    >
      <div style={{ aspectRatio }}>
        {entity.thumbnailUrl || entity.imageUrl ? (
          <OverflowMediaImage
            src={entity.thumbnailUrl || entity.imageUrl}
            alt={entity.name}
            eager={eager}
          />
        ) : (
          <div style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            height: '100%',
            background: 'var(--bg-tertiary)',
          }}>
            <Icon size={28} style={{ color: 'var(--text-muted)' }} />
          </div>
        )}
      </div>
      <div style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        padding: '10px',
        background: 'linear-gradient(to top, rgba(0,0,0,0.9), transparent)',
      }}>
        <span style={{ fontSize: '13px', fontWeight: 500 }}>{entity.name}</span>
      </div>
      <HoldToFocusOverlay isPressing={isPressing} />
    </div>
  );
}

function StoryboardFocusCard({
  frame,
  isHighlighted,
  onFocus,
  eager = false,
}: {
  frame: StoryboardFrame;
  isHighlighted: boolean;
  onFocus: (item: FocusTarget) => void;
  eager?: boolean;
}) {
  const { handlers, isPressing } = useLongPress({
    onLongPress: () => onFocus({ type: 'storyboard', id: frame.id, name: `Storyboard ${frame.sequence}` }),
    ms: 600,
  });

  return (
    <div
      {...handlers}
      style={{
        position: 'relative',
        borderRadius: '10px',
        overflow: 'hidden',
        border: getFocusBorder(isHighlighted, isPressing),
      }}
    >
      <div style={{ aspectRatio: '16/10' }}>
        <OverflowMediaImage
          src={frame.thumbnailUrl || frame.imageUrl}
          alt={frame.description}
          eager={eager}
        />
      </div>
      <div style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        padding: '10px',
        background: 'linear-gradient(to top, rgba(0,0,0,0.9), transparent)',
      }}>
        <span style={{ fontSize: '12px' }}>{frame.shotType}</span>
      </div>
      <HoldToFocusOverlay isPressing={isPressing} />
    </div>
  );
}

export function MobileDetailView() {
  const { 
    entities, 
    storyboardFrames,
    skeletonPlan,
    scriptText,
    dialogueBlocks,
    timelineFrames,
    reports,
    setMobileView,
    injectFocusToChat,
    highlightedItem,
  } = useMorpheusStore();

  const [activeTabState, setActiveTabState] = useState<TabType>('outline');
  const [showRawScript, setShowRawScript] = useState(false);
  // See LeftPanel.tsx — cast panel includes per-state-tag variant rows.
  const cast = entities.filter(
    (e): e is Entity & { type: 'cast' | 'cast_variant' } =>
      e.type === 'cast' || e.type === 'cast_variant',
  );
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');

  const handleLongPress = (item: FocusTarget) => {
    injectFocusToChat(item);
    setMobileView('chat');
  };

  const renderContent = () => {
    switch (activeTabState) {
      case 'outline':
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            {skeletonPlan ? (
              skeletonPlan.scenes.map((scene) => (
                <OutlineSceneCard
                  key={scene.id}
                  scene={scene}
                  entities={entities}
                  isHighlighted={highlightedItem?.id === scene.id}
                  onFocus={handleLongPress}
                />
              ))
            ) : (
              <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-secondary)' }}>
                <p>The production brief appears here after Morpheus extracts scenes and beats.</p>
              </div>
            )}
          </div>
        );

      case 'cast':
        return (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '12px' }}>
              {cast.map((member, index) => (
                <EntityFocusCard
                  key={member.id}
                  entity={member}
                  isHighlighted={highlightedItem?.id === member.id}
                  onFocus={handleLongPress}
                  icon={Users}
                  aspectRatio="3/4"
                  eager={index < MOBILE_CARD_PRELOAD_LIMIT}
                />
              ))}
            </div>
          </div>
        );

      case 'locations':
        return (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '12px' }}>
              {locations.map((location, index) => (
                <EntityFocusCard
                  key={location.id}
                  entity={location}
                  isHighlighted={highlightedItem?.id === location.id}
                  onFocus={handleLongPress}
                  icon={MapPin}
                  aspectRatio="16/10"
                  eager={index < MOBILE_CARD_PRELOAD_LIMIT}
                />
              ))}
            </div>
          </div>
        );

      case 'storyboard':
        return (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '12px' }}>
              {storyboardFrames.map((frame, index) => (
                <StoryboardFocusCard
                  key={frame.id}
                  frame={frame}
                  isHighlighted={highlightedItem?.id === frame.id}
                  onFocus={handleLongPress}
                  eager={index < MOBILE_CARD_PRELOAD_LIMIT}
                />
              ))}
            </div>
          </div>
        );

      case 'script':
        return (
          <div
            style={{
              padding: '14px',
              background: 'var(--bg-secondary)',
              borderRadius: '10px',
              border: '1px solid var(--border-subtle)',
            }}
          >
            {scriptText ? (
              <>
                <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '8px' }}>
                  <button
                    type="button"
                    onClick={() => setShowRawScript((v) => !v)}
                    style={{
                      background: 'transparent',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: '999px',
                      padding: '3px 9px',
                      fontSize: '10px',
                      letterSpacing: '0.05em',
                      textTransform: 'uppercase',
                      color: 'var(--text-muted)',
                      cursor: 'pointer',
                    }}
                  >
                    {showRawScript ? 'Prose view' : 'Show raw'}
                  </button>
                </div>
                <pre
                  style={{
                    margin: 0,
                    whiteSpace: 'pre-wrap',
                    wordBreak: 'break-word',
                    fontFamily: 'IBM Plex Serif, serif',
                    fontSize: '13px',
                    lineHeight: 1.7,
                    color: 'var(--text-primary)',
                  }}
                >
                  {showRawScript ? scriptText : denoiseScript(scriptText, dialogueBlocks, storyboardFrames)}
                </pre>
              </>
            ) : (
              <p style={{ fontSize: '13px', color: 'var(--text-secondary)', textAlign: 'center' }}>
                Upload or paste script material to see the source text here.
              </p>
            )}
          </div>
        );

      case 'props':
        return (
          <div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '12px' }}>
              {props.map((prop, index) => (
                <EntityFocusCard
                  key={prop.id}
                  entity={prop}
                  isHighlighted={highlightedItem?.id === prop.id}
                  onFocus={handleLongPress}
                  icon={Package}
                  aspectRatio="1/1"
                  eager={index < MOBILE_CARD_PRELOAD_LIMIT}
                />
              ))}
            </div>
          </div>
        );

      case 'video':
        return (
          <div
            style={{
              padding: '20px',
              background: 'var(--bg-secondary)',
              borderRadius: '10px',
              border: '1px solid var(--border-subtle)',
              textAlign: 'center',
              color: 'var(--text-secondary)',
            }}
          >
            The film preview appears here once timeline clips are rendered.
          </div>
        );

      default:
        return (
          <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-secondary)' }}>
            <p>Content for {activeTabState} tab</p>
          </div>
        );
    }
  };

  return (
    <div
      data-testid="mobile-detail-view"
      style={{
      display: 'flex',
      flexDirection: 'column',
      height: '100%',
      background: 'var(--bg-primary)',
    }}
    >
      {/* Header */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '12px 16px',
        borderBottom: '1px solid var(--border-subtle)',
        background: 'var(--bg-secondary)',
      }}>
        <button 
          data-testid="mobile-detail-open-chat"
          onClick={() => setMobileView('chat')}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            background: 'none',
            border: 'none',
            color: 'var(--text-primary)',
            fontSize: '14px',
            padding: '8px',
          }}
        >
          <MessageSquare size={20} />
          <span>Chat</span>
        </button>
        
        <span style={{ fontSize: '16px', fontWeight: 600 }}>Production</span>
        
        <div style={{ width: '60px' }} />
      </div>

      {/* Tabs */}
      <div style={{
        display: 'flex',
        gap: '4px',
        padding: '12px 16px',
        borderBottom: '1px solid var(--border-subtle)',
        overflowX: 'auto',
        scrollbarWidth: 'none',
      }}>
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTabState === tab.id;
          // Mute tabs whose phase hasn't produced anything yet — same
          // logic as the desktop LeftPanel, naturally guiding the user
          // forward instead of into empty surfaces.
          const populated = isMobileTabPopulated(tab.id, {
            skeletonPlan,
            scriptText,
            cast,
            locations,
            props,
            storyboardFrames,
            timelineFrames,
            finalExport: reports?.finalExport ?? null,
          });
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTabState(tab.id)}
              data-populated={populated ? 'true' : 'false'}
              title={populated ? tab.label : `${tab.label} — not populated yet`}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '4px',
                padding: '8px 12px',
                background: isActive ? 'var(--accent)' : 'var(--bg-secondary)',
                border: 'none',
                borderRadius: '8px',
                color: isActive ? 'var(--bg-primary)' : 'var(--text-secondary)',
                fontSize: '12px',
                fontWeight: isActive ? 500 : 400,
                whiteSpace: 'nowrap',
                opacity: !populated && !isActive ? 0.42 : 1,
              }}
            >
              <Icon size={14} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Content */}
      <div style={{
        flex: 1,
        overflowY: 'auto',
        padding: '16px',
      }}>
        {renderContent()}
      </div>

      {/* Hint */}
      <div style={{
        padding: '10px 16px',
        borderTop: '1px solid var(--border-subtle)',
        background: 'var(--bg-secondary)',
        textAlign: 'center',
      }}>
        <p style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
          Long press any item to focus the agent
        </p>
      </div>
    </div>
  );
}
