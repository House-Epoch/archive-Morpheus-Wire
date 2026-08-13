import { useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import { useLongPress } from '../hooks/useLongPress';
import { Users, MapPin, Package, MessageSquare, Upload } from 'lucide-react';
import type { TabType, Entity, StoryboardFrame } from '../types';
import { MediaImage } from './MediaImage';
import { OutlineReview } from './OutlineReview';
import { OutputTab } from './OutputTab';
import { ShotListView } from './ShotListView';
import {
  isReferenceUploadCheckpoint,
  isTabInteractive,
  projectTabsForScopes,
  REFERENCE_UPLOAD_TAB_IDS,
} from '../lib/projectTabs';
import { projectDisplayName } from '../lib/projectDisplay';
import { dialogueEntriesForComicPage } from '../lib/dialogueDisplay';

type TabPopCtx = {
  skeletonPlan: {
    scenes?: Array<unknown>;
    markdown?: string | null;
    outlineSections?: Array<{ kind?: string; items?: Array<Record<string, unknown>> }>;
  } | null | undefined;
  scriptText: string | null | undefined;
  cast: Array<unknown>;
  locations: Array<unknown>;
  props: Array<unknown>;
  storyboardFrames: Array<{ imageUrl?: string | null; thumbnailUrl?: string | null }>;
  timelineFrames: Array<{ imageUrl?: string | null; videoUrl?: string | null }>;
  comicPages: Array<{ imageUrl?: string | null }>;
  finalExport: string | null | undefined;
};

function isMobileTabPopulated(tabId: TabType, ctx: TabPopCtx): boolean {
  switch (tabId) {
    case 'outline': {
      return true;
    }
    case 'script':
    case 'cut':
      return Boolean((ctx.scriptText ?? '').trim()) ||
        Boolean(ctx.skeletonPlan?.outlineSections?.some((section) =>
          section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
        ));
    case 'cast':
      return ctx.cast.length > 0;
    case 'locations':
      return ctx.locations.length > 0;
    case 'props':
      return ctx.props.length > 0;
    case 'storyboard':
      // Story Atom frames are reviewable as prompt-only cards before image
      // rendering completes, matching the desktop Frames tab.
      return ctx.storyboardFrames.length > 0;
    case 'video':
      return Boolean(ctx.finalExport) || ctx.timelineFrames.some((f) => f.videoUrl);
    case 'pages':
      // Same rule as the desktop strip: a page counts once it has been drawn.
      return ctx.comicPages.some((page) => Boolean(page.imageUrl));
    case 'output':
      return (
        Boolean(ctx.finalExport) ||
        ctx.timelineFrames.some((f) => f.videoUrl) ||
        ctx.storyboardFrames.some((f) => f.imageUrl || f.thumbnailUrl)
      );
    default:
      return true;
  }
}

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
    onLongPress: () => onFocus({ type: 'storyboard', id: frame.id, name: `Frame ${frame.sequence}` }),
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
    comicPages,
    reports,
    currentProject,
    setMobileView,
    injectFocusToChat,
    highlightedItem,
  } = useMorpheusStore();

  const [activeTabState, setActiveTabState] = useState<TabType>('outline');
  // Mirror the desktop DetailPanel: at the reference-upload checkpoint,
  // green-highlight the Cast / Locations / Props tabs and surface a compact
  // "Upload references (optional)" nudge.
  const referenceUploadWindow = isReferenceUploadCheckpoint(currentProject?.status);
  // Scope-shaped, like the desktop strip. This was the module-level film
  // default, so it could not have followed the scope even in principle: a
  // comic got Frames and Video on mobile and no way to reach its pages.
  const tabs = projectTabsForScopes(currentProject?.projectScopes);
  const activeTabPopulated = isMobileTabPopulated(activeTabState, {
    skeletonPlan,
    scriptText,
    cast: entities.filter((e) => e.type === 'cast' || e.type === 'cast_variant'),
    locations: entities.filter((e) => e.type === 'location'),
    props: entities.filter((e) => e.type === 'prop'),
    storyboardFrames,
    timelineFrames,
    comicPages,
    finalExport: reports?.finalExport ?? null,
  });
  const visibleActiveTab =
    isTabInteractive(activeTabState, currentProject?.status, activeTabPopulated)
    && tabs.some((tab) => tab.id === activeTabState)
      ? activeTabState
      : 'outline';
  // See LeftPanel.tsx — cast panel includes per-state-tag variant rows.
  const cast = entities.filter(
    (e): e is Entity & { type: 'cast' | 'cast_variant' } =>
      e.type === 'cast' || e.type === 'cast_variant',
  );
  const locations = entities.filter((e): e is Entity & { type: 'location' } => e.type === 'location');
  const props = entities.filter((e): e is Entity & { type: 'prop' } => e.type === 'prop');
  // Only nudge when at least one upload category actually has cards to attach
  // references to (mirrors the green-tab gate below).
  const someReferenceUploadTargetPopulated =
    cast.length > 0 || locations.length > 0 || props.length > 0;

  const handleLongPress = (item: FocusTarget) => {
    injectFocusToChat(item);
    setMobileView('chat');
  };

  const renderContent = () => {
    switch (visibleActiveTab) {
      case 'outline': {
        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <OutlineReview />
          </div>
        );
      }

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
      case 'cut': {
        const hasShotListFrames = Boolean(skeletonPlan?.outlineSections?.some((section) =>
          section.kind === 'beats' && Array.isArray(section.items) && section.items.length > 0,
        ));
        return (
          <div
            style={{
              padding: scriptText || hasShotListFrames ? 0 : '14px',
              background: scriptText || hasShotListFrames ? 'transparent' : 'var(--bg-secondary)',
              borderRadius: '10px',
              border: scriptText || hasShotListFrames ? 0 : '1px solid var(--border-subtle)',
            }}
          >
            {scriptText || hasShotListFrames ? (
              <ShotListView
                skeletonPlan={skeletonPlan}
                scriptText={scriptText}
                dialogueBlocks={dialogueBlocks}
                storyboardFrames={storyboardFrames}
                timelineFrames={timelineFrames}
              />
            ) : (
              <p style={{ fontSize: '13px', color: 'var(--text-secondary)', textAlign: 'center' }}>
                Upload or paste script material to see the source text here.
              </p>
            )}
          </div>
        );
      }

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

      case 'video': {
        const playable = timelineFrames.filter((frame) => Boolean(frame.videoUrl));
        const preview = playable[0] ?? null;
        const previewUrl = preview?.videoUrl || reports.finalExport || null;
        if (previewUrl) {
          return (
            <div
              data-testid="mobile-video-preview"
              style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}
            >
              <video
                src={previewUrl}
                poster={preview?.thumbnailUrl || preview?.imageUrl || undefined}
                controls
                playsInline
                preload="metadata"
                aria-label={
                  preview
                    ? `Rendered timeline clip ${preview.sequence}`
                    : 'Rendered final film'
                }
                style={{
                  width: '100%',
                  aspectRatio: '16/9',
                  objectFit: 'contain',
                  background: '#000',
                  borderRadius: '10px',
                }}
              />
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                {preview
                  ? `${playable.length} rendered timeline clip${playable.length === 1 ? '' : 's'}`
                  : 'Final film'}
              </div>
            </div>
          );
        }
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
      }

      case 'pages': {
        // Lettering lives on the panels. Show every dlg_ edged to this
        // page's panel_s, not a page-level rollup.
        if (!comicPages.length) {
          return (
            <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-secondary)' }}>
              <p>Comic pages appear here once the page layout is written.</p>
            </div>
          );
        }
        return (
          <div
            style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}
            data-testid="mobile-comic-pages-grid"
          >
            {comicPages.map((page, index) => {
              const lines = dialogueEntriesForComicPage(
                page,
                dialogueBlocks,
                storyboardFrames,
                timelineFrames,
              );
              return (
                <div
                  key={page.id}
                  data-testid={`comic-page-lettering-${page.id}`}
                  style={{
                    borderRadius: '10px',
                    overflow: 'hidden',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  {page.imageUrl ? (
                    <div style={{ aspectRatio: '3/4' }}>
                      <OverflowMediaImage
                        src={page.thumbnailUrl || page.imageUrl}
                        alt={`Comic page ${page.number}`}
                        eager={index < MOBILE_CARD_PRELOAD_LIMIT}
                      />
                    </div>
                  ) : null}
                  <div style={{ padding: '10px 12px' }}>
                    <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                      Page {page.number} · {page.frameIds.length} panel
                      {page.frameIds.length === 1 ? '' : 's'}
                    </span>
                    <ol
                      data-testid={`comic-page-dialogue-${page.id}`}
                      style={{ margin: '8px 0 0', padding: 0, listStyle: 'none' }}
                    >
                      {lines.length === 0 ? (
                        <li style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                          No lettered lines on these panels.
                        </li>
                      ) : (
                        lines.map((line) => (
                          <li key={`${line.panelId}-${line.dialogueId}`} style={{ marginTop: '8px' }}>
                            <div style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                              P{line.panelIndex}
                              {line.character ? ` · ${line.character}` : ''}
                            </div>
                            <p style={{ margin: '2px 0 0', fontSize: '13px' }}>{line.text}</p>
                          </li>
                        ))
                      )}
                    </ol>
                  </div>
                </div>
              );
            })}
          </div>
        );
      }

      case 'output':
        return <OutputTab />;

      default:
        return (
          <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-secondary)' }}>
            <p>Content for {visibleActiveTab} tab</p>
          </div>
        );
    }
  };

  return (
    <div className="mobile-view" data-testid="mobile-detail-view">
      {/* Header. The title was a hard-coded "Production", which named
          nothing; the project's own name is what tells you where you are.
          The 60px spacer that used to fake-centre it is gone with it. */}
      <header className="mobile-view-header">
        <h2 className="mobile-view-title">
          {currentProject ? projectDisplayName(currentProject) : 'Your project'}
        </h2>
        <button
          type="button"
          className="mobile-view-switch"
          data-testid="mobile-detail-open-chat"
          onClick={() => setMobileView('chat')}
        >
          <MessageSquare size={16} />
          <span>Chat</span>
        </button>
      </header>

      {/* Tabs */}
      <div className="mobile-tab-strip">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = visibleActiveTab === tab.id;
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
            comicPages,
            finalExport: reports?.finalExport ?? null,
          });
          const unlocked = isTabInteractive(tab.id, currentProject?.status, populated);
          const isReferenceUploadTarget =
            referenceUploadWindow && REFERENCE_UPLOAD_TAB_IDS.has(tab.id) && populated;
          return (
            <button
              key={tab.id}
              onClick={() => {
                if (unlocked) setActiveTabState(tab.id);
              }}
              disabled={!unlocked}
              aria-disabled={!unlocked}
              aria-current={isActive ? 'page' : undefined}
              data-populated={populated ? 'true' : 'false'}
              className={[
                'mobile-tab',
                isActive ? 'is-active' : '',
                isReferenceUploadTarget ? 'is-upload-target' : '',
              ].filter(Boolean).join(' ')}
              title={
                isReferenceUploadTarget
                  ? `${tab.label} — add your own images here`
                  : unlocked
                    ? tab.label
                    : `${tab.label} — nothing here yet`
              }
            >
              <Icon size={14} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {referenceUploadWindow && someReferenceUploadTargetPopulated ? (
        <div className="mobile-upload-note" data-testid="reference-upload-nudge-mobile" role="status">
          <Upload size={14} aria-hidden="true" />
          {/* Was "Tap the green Cast, Locations, or Props tabs" — colour was
              the only cue, which is no cue at all for a good number of
              people. The tabs are named instead. */}
          <p>
            <strong>Got your own images?</strong> Add them under Cast, Locations or Props.
            Anything you skip, we make for you.
          </p>
        </div>
      ) : null}

      {/* Content */}
      <div className="mobile-view-body">{renderContent()}</div>
    </div>
  );
}
