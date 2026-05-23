import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentType,
  type CSSProperties,
  type MouseEvent,
} from 'react';
import {
  ArrowRight,
  Check,
  ChevronDown,
  Clock3,
  Download,
  Film,
  Image,
  MapPin,
  MousePointer2,
  Package,
  Play,
  Upload,
  Users,
  Video,
} from 'lucide-react';
import { MEDIA_STYLES } from '../types';

type DemoTab = 'timeline' | 'cast' | 'locations' | 'props' | 'clip';

interface FeaturedDemoEntity {
  id: string;
  name: string;
  role?: string;
  description?: string;
  imageUrl?: string | null;
  imageKind?: 'reference' | 'representative_frame' | string;
}

interface FeaturedDemoDialogue {
  speakerTag?: string;
  castId?: string;
  delivery?: string;
  text: string;
}

interface FeaturedDemoFrame {
  id: string;
  sequence: number;
  label: string;
  beat?: string;
  imageUrl?: string | null;
  duration?: number;
  castIds?: string[];
  locationId?: string | null;
  propIds?: string[];
  emotion?: string;
  dialogue?: FeaturedDemoDialogue[];
}

interface FeaturedDemoManifest {
  version: number;
  sourceProjectId?: string;
  title: string;
  summary?: string;
  mediaStyle?: string;
  counts?: {
    cast?: number;
    locations?: number;
    props?: number;
    frames?: number;
  };
  entities: {
    cast: FeaturedDemoEntity[];
    locations: FeaturedDemoEntity[];
    props: FeaturedDemoEntity[];
  };
  timeline: FeaturedDemoFrame[];
  overviewVideoUrl?: string | null;
  posterUrl?: string | null;
}

interface TabItem {
  id: DemoTab;
  label: string;
  count: number;
  icon: ComponentType<{ size?: number; strokeWidth?: number }>;
}

interface FeaturedDemoPreviewProps {
  mode?: 'timeline' | 'tabs' | 'tour';
}

const FEATURED_DEMO_MANIFEST_URLS = [
  '/api/demo/featured',
  '/demo/featured/manifest.json',
];

function namesForIds(ids: string[] | undefined, lookup: Map<string, string>): string[] {
  return (ids || []).map((id) => lookup.get(id) || id).filter(Boolean);
}

function isReferenceImage(entity: FeaturedDemoEntity): boolean {
  return entity.imageKind === 'reference';
}

function formatDuration(seconds: number | undefined): string {
  if (!seconds || !Number.isFinite(seconds)) {
    return '4s';
  }
  return `${Math.round(seconds)}s`;
}

export function FeaturedDemoPreview(props: FeaturedDemoPreviewProps) {
  return <FeaturedDemoProjectShowcase {...props} />;
}

export function FeaturedDemoProjectShowcase({ mode = 'tabs' }: FeaturedDemoPreviewProps) {
  const [demo, setDemo] = useState<FeaturedDemoManifest | null>(null);
  const [activeTab, setActiveTab] = useState<DemoTab>(mode === 'tabs' ? 'cast' : 'timeline');
  const [activeFrameId, setActiveFrameId] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const timelineRailRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function loadDemo() {
      try {
        let payload: FeaturedDemoManifest | null = null;
        let lastError: Error | null = null;
        for (const url of FEATURED_DEMO_MANIFEST_URLS) {
          try {
            const response = await fetch(url, {
              cache: 'no-cache',
            });
            if (!response.ok) {
              throw new Error(`${url} HTTP ${response.status}`);
            }
            payload = (await response.json()) as FeaturedDemoManifest;
            break;
          } catch (error) {
            lastError = error as Error;
            if (cancelled) return;
          }
        }
        if (!payload) {
          throw lastError || new Error('Featured demo manifest unavailable');
        }
        if (!cancelled) {
          setDemo(payload);
          setActiveFrameId(payload.timeline?.[0]?.id ?? null);
          setLoadFailed(false);
        }
      } catch (error) {
        if (!cancelled) {
          console.warn('Featured demo manifest unavailable:', error);
          setLoadFailed(true);
        }
      }
    }
    void loadDemo();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleTimelineHoverScroll = useCallback((event: MouseEvent<HTMLDivElement>) => {
    const rail = timelineRailRef.current;
    if (!rail || rail.scrollWidth <= rail.clientWidth) {
      return;
    }
    const rect = rail.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const edge = Math.min(130, rect.width * 0.22);
    let delta = 0;
    if (x < edge) {
      delta = -Math.ceil((1 - x / edge) * 34);
    } else if (x > rect.width - edge) {
      delta = Math.ceil((1 - (rect.width - x) / edge) * 34);
    }
    if (delta !== 0) {
      rail.scrollBy({ left: delta, behavior: 'smooth' });
    }
  }, []);

  const frames = demo?.timeline ?? [];
  const cast = demo?.entities.cast ?? [];
  const locations = demo?.entities.locations ?? [];
  const props = demo?.entities.props ?? [];
  const activeFrame =
    frames.find((frame) => frame.id === activeFrameId) ?? frames[0] ?? null;
  const activeImageUrl = activeFrame?.imageUrl || demo?.posterUrl || frames[0]?.imageUrl || null;

  const castNameById = useMemo(() => new Map(cast.map((item) => [item.id, item.name])), [cast]);
  const locationNameById = useMemo(
    () => new Map(locations.map((item) => [item.id, item.name])),
    [locations],
  );
  const propNameById = useMemo(() => new Map(props.map((item) => [item.id, item.name])), [props]);

  const tabItems: TabItem[] = useMemo(
    () => [
      { id: 'timeline', label: 'Timeline', count: frames.length, icon: Clock3 },
      { id: 'cast', label: 'Cast', count: cast.length, icon: Users },
      { id: 'locations', label: 'Location', count: locations.length, icon: MapPin },
      { id: 'props', label: 'Props', count: props.length, icon: Package },
      { id: 'clip', label: 'Clip', count: demo?.overviewVideoUrl ? 1 : 0, icon: Video },
    ],
    [cast.length, demo?.overviewVideoUrl, frames.length, locations.length, props.length],
  );

  const activeFrameCast = namesForIds(activeFrame?.castIds, castNameById);
  const activeFrameLocation = activeFrame?.locationId
    ? locationNameById.get(activeFrame.locationId) || activeFrame.locationId
    : null;
  const activeFrameProps = namesForIds(activeFrame?.propIds, propNameById);

  const entityRows =
    activeTab === 'cast'
      ? cast
      : activeTab === 'locations'
        ? locations
        : activeTab === 'props'
          ? props
          : [];
  const entityBlocks = [
    { id: 'cast', label: 'Cast', icon: Users, items: cast },
    { id: 'locations', label: 'Locations', icon: MapPin, items: locations },
    { id: 'props', label: 'Props', icon: Package, items: props },
  ];
  const tourItems = [
    {
      id: 'cast',
      label: 'Cast field',
      item: cast[0],
      fallback: 'Cast reference',
    },
    {
      id: 'location',
      label: 'Location field',
      item: locations[0],
      fallback: 'Location plate',
    },
    {
      id: 'prop',
      label: 'Prop field',
      item: props[0],
      fallback: 'Prop asset',
    },
  ];
  const isTimelineMode = mode === 'timeline';
  const showcaseLabel = isTimelineMode
    ? 'Timeline hover rail'
    : mode === 'tour'
      ? 'Project operations tour'
      : 'Project tabs';

  if (!demo) {
    return (
      <div className={`featured-demo-preview ${loadFailed ? 'is-unavailable' : 'is-loading'}`.trim()}>
        <div className="featured-demo-loading-shell">
          <div className="featured-demo-loading-bars" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <p>{loadFailed ? 'Featured demo bundle is not published.' : 'Loading featured project demo.'}</p>
        </div>
      </div>
    );
  }

  if (mode === 'tour') {
    return (
      <FeaturedDemoTour
        demo={demo}
        frames={frames}
        cast={cast}
        locations={locations}
        props={props}
        activeFrame={activeFrame}
        activeImageUrl={activeImageUrl}
        onFrameActivate={setActiveFrameId}
      />
    );
  }

  return (
    <div
      className={`featured-demo-preview featured-demo-preview-${mode}`.trim()}
      aria-label={`${showcaseLabel} from featured Morpheus Wire demo`}
    >
      <div className="featured-demo-toolbar">
        <div className="featured-demo-title-block">
          <span>{showcaseLabel}</span>
          <strong>{demo.title}</strong>
        </div>
        {isTimelineMode ? (
          <div className="featured-demo-mode-pills" aria-label="Timeline source counts">
            <span>{frames.length} frames</span>
            <span>{cast.length} cast</span>
            <span>{locations.length} locations</span>
            <span>{props.length} props</span>
          </div>
        ) : (
          <div className="featured-demo-tabs" role="tablist" aria-label="Featured demo sections">
            {tabItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`featured-demo-tab ${isActive ? 'is-active' : ''}`.trim()}
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveTab(item.id)}
                  title={item.label}
                >
                  <Icon size={15} strokeWidth={1.8} />
                  <span>{item.label}</span>
                  <b>{item.count}</b>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="featured-demo-grid">
        <div className="featured-demo-stage">
          <div className="featured-demo-media">
            {activeTab === 'clip' && demo.overviewVideoUrl ? (
              <video
                key={demo.overviewVideoUrl}
                src={demo.overviewVideoUrl}
                poster={demo.posterUrl || activeImageUrl || undefined}
                className="featured-demo-video"
                muted
                autoPlay
                loop
                playsInline
                preload="metadata"
              />
            ) : activeImageUrl ? (
              <img src={activeImageUrl} alt={activeFrame?.label || demo.title} />
            ) : (
              <div className="featured-demo-empty-frame">
                <Film size={28} strokeWidth={1.6} />
              </div>
            )}
            <div className="featured-demo-media-shade" />
            <div className="featured-demo-media-caption">
              <span>{activeTab === 'clip' ? 'Silent clip view' : activeFrame?.label || 'Frame preview'}</span>
              <strong>{activeFrame?.emotion || demo.mediaStyle || 'Visual continuity'}</strong>
            </div>
          </div>

          <div className="featured-demo-frame-meta">
            <span>{demo.counts?.frames ?? frames.length} frames</span>
            <span>{demo.counts?.cast ?? cast.length} cast</span>
            <span>{demo.counts?.locations ?? locations.length} location</span>
            <span>{demo.counts?.props ?? props.length} props</span>
          </div>
        </div>

        <aside className="featured-demo-inspector">
          {activeTab === 'timeline' ? (
            <>
              <div className="featured-demo-inspector-head">
                <span>{activeFrame?.label || 'Timeline'}</span>
                <strong>{formatDuration(activeFrame?.duration)}</strong>
              </div>
              <p>{activeFrame?.beat || demo.summary || 'Timeline frame ready for review.'}</p>
              <div className="featured-demo-chip-grid">
                {activeFrameCast.map((name) => (
                  <span key={`cast-${name}`}>
                    <Users size={13} /> {name}
                  </span>
                ))}
                {activeFrameLocation ? (
                  <span>
                    <MapPin size={13} /> {activeFrameLocation}
                  </span>
                ) : null}
                {activeFrameProps.map((name) => (
                  <span key={`prop-${name}`}>
                    <Package size={13} /> {name}
                  </span>
                ))}
              </div>
            </>
          ) : null}

          {entityRows.length > 0 ? (
            <div className="featured-demo-entity-list">
              {entityRows.map((entity) => (
                <article className="featured-demo-entity" key={entity.id}>
                  <div className="featured-demo-entity-thumb">
                    {entity.imageUrl ? <img src={entity.imageUrl} alt={entity.name} /> : <Film size={18} />}
                  </div>
                  <div>
                    <span>{isReferenceImage(entity) ? 'Reference' : 'Frame sample'}</span>
                    <strong>{entity.name}</strong>
                    <p>{entity.description || entity.role || entity.id}</p>
                  </div>
                </article>
              ))}
            </div>
          ) : null}

          {activeTab === 'clip' ? (
            <div className="featured-demo-clip-panel">
              <div className="featured-demo-inspector-head">
                <span>Video clip view</span>
                <strong>No audio</strong>
              </div>
              <p>{demo.summary || 'The selected project is rendered as a muted public landing-page demo.'}</p>
              <div className="featured-demo-clip-stats">
                <span>
                  <Play size={13} /> {frames.length} frame run
                </span>
                <span>Muted MP4</span>
              </div>
            </div>
          ) : null}
        </aside>
      </div>

      <div className="featured-demo-timeline" aria-label="Featured demo timeline">
        {frames.map((frame) => {
          const isActive = frame.id === activeFrame?.id;
          return (
            <button
              key={frame.id}
              type="button"
              className={`featured-demo-frame-tile ${isActive ? 'is-active' : ''}`.trim()}
              onMouseEnter={() => setActiveFrameId(frame.id)}
              onClick={() => setActiveFrameId(frame.id)}
              title={frame.label}
            >
              {frame.imageUrl ? <img src={frame.imageUrl} alt="" aria-hidden="true" /> : null}
              <span>{String(frame.sequence).padStart(2, '0')}</span>
            </button>
          );
        })}
      </div>

      <div
        className="featured-demo-timeline-rail"
        aria-label="Hover-scrolling project timeline rail"
        ref={timelineRailRef}
        onMouseMove={handleTimelineHoverScroll}
      >
        {frames.map((frame) => {
          const isActive = frame.id === activeFrame?.id;
          return (
            <button
              key={`rail-${frame.id}`}
              type="button"
              className={`featured-demo-rail-frame ${isActive ? 'is-active' : ''}`.trim()}
              onMouseEnter={() => setActiveFrameId(frame.id)}
              onFocus={() => setActiveFrameId(frame.id)}
              onClick={() => setActiveFrameId(frame.id)}
            >
              <span>{String(frame.sequence).padStart(2, '0')}</span>
              {frame.imageUrl ? <img src={frame.imageUrl} alt="" aria-hidden="true" /> : <Film size={18} />}
              <strong>{formatDuration(frame.duration)}</strong>
            </button>
          );
        })}
      </div>

      {!isTimelineMode ? (
        <>
          <div className="featured-demo-reference-blocks" aria-label="Project material blocks">
            {entityBlocks.map((block) => {
              const Icon = block.icon;
              return (
                <article className="featured-demo-reference-block" key={block.id}>
                  <div className="featured-demo-reference-head">
                    <Icon size={15} strokeWidth={1.8} />
                    <span>{block.label}</span>
                    <b>{block.items.length}</b>
                  </div>
                  <div className="featured-demo-reference-strip">
                    {block.items.slice(0, 4).map((item) => (
                      <div className="featured-demo-reference-thumb" key={`${block.id}-${item.id}`}>
                        {item.imageUrl ? <img src={item.imageUrl} alt={item.name} /> : <Film size={16} />}
                        <span>{item.name}</span>
                      </div>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>

          <div className="featured-demo-drag-tour" aria-label="Animated project operations tour">
            <div className="featured-demo-drag-source">
              <span>Incoming materials</span>
              <strong>{demo.title}</strong>
            </div>
            <div className="featured-demo-drop-fields">
              {tourItems.map((item) => (
                <div className={`featured-demo-drop-field is-${item.id}`} key={item.id}>
                  <span>{item.label}</span>
                  <strong>{item.item?.name || item.fallback}</strong>
                </div>
              ))}
            </div>
            {tourItems.map((item, index) => (
              <div
                className={`featured-demo-drag-chip is-${item.id}`}
                key={`drag-${item.id}`}
                style={{ animationDelay: `${index * 1.15}s` }}
              >
                {item.item?.imageUrl ? <img src={item.item.imageUrl} alt="" aria-hidden="true" /> : null}
                <span>{item.item?.name || item.fallback}</span>
              </div>
            ))}
          </div>
        </>
      ) : null}
    </div>
  );
}

interface FeaturedDemoTourProps {
  demo: FeaturedDemoManifest;
  frames: FeaturedDemoFrame[];
  cast: FeaturedDemoEntity[];
  locations: FeaturedDemoEntity[];
  props: FeaturedDemoEntity[];
  activeFrame: FeaturedDemoFrame | null;
  activeImageUrl: string | null;
  onFrameActivate(frameId: string): void;
}

function FeaturedDemoTour({
  demo,
  frames,
  cast,
  activeFrame,
  activeImageUrl,
  onFrameActivate,
}: FeaturedDemoTourProps) {
  const selectedStyle =
    MEDIA_STYLES.find((style) => style.id === demo.mediaStyle) ??
    MEDIA_STYLES.find((style) => style.name.toLowerCase() === String(demo.mediaStyle || '').toLowerCase()) ??
    MEDIA_STYLES[0];
  const styleOptions = [
    selectedStyle,
    ...MEDIA_STYLES.filter((style) => style.id !== selectedStyle.id),
  ].slice(0, 4);
  const visibleFrames = frames.slice(0, 6);
  const incomingCast = cast[0] ?? null;
  const generatedCast = cast.slice(1, 4);
  const dialogueFrame = frames.find((frame) => frame.dialogue?.length) ?? activeFrame ?? frames[1] ?? frames[0] ?? null;
  const dialogue = dialogueFrame?.dialogue?.[0] ?? null;
  const videoPoster = demo.posterUrl || activeImageUrl || visibleFrames[0]?.imageUrl || undefined;

  return (
    <div className="featured-demo-preview featured-demo-tour" aria-label="Featured project workflow tour">
      <div className="featured-demo-tour-stack">
        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Onboard the project"
            body="Bring in the script, treatment or outline. Pick the visual style and the project starts with one clear creative direction."
            result="The demo shows the same intake surface the studio uses before extraction begins."
          />
            <div className="featured-demo-tour-panel featured-demo-tour-onboarding-panel">
            <div className="onboarding-wizard featured-demo-onboarding-mini">
              <div className="wizard-content">
                <div className="wizard-surface glass-panel">
                  <div className="wizard-step">
                    <p className="step-label">Project setup</p>
                    <h3 className="step-title">{demo.title}</h3>
                    <div className="story-intake is-dragging">
                      <div className="featured-demo-story-text">
                        {demo.summary || 'Project source material is ready for extraction.'}
                      </div>
                      <div className="story-upload-row">
                        <button className="story-upload-btn" type="button">
                          <Upload size={14} />
                          Upload source
                        </button>
                        <span className="story-upload-caption">Script, treatment, outline, or images</span>
                      </div>
                    </div>
                    <div className="media-style-field">
                      <button className="media-style-trigger open" type="button">
                        <span className="media-style-trigger-preview">
                          {selectedStyle.thumbnailUrl ? <img src={selectedStyle.thumbnailUrl} alt="" /> : null}
                        </span>
                        <span className="media-style-trigger-copy">
                          <span className="media-style-trigger-kicker">Media style</span>
                          <span className="media-style-trigger-name">{selectedStyle.name}</span>
                          <span className="media-style-trigger-description">{selectedStyle.description}</span>
                        </span>
                        <span className="media-style-trigger-action">
                          Change <ChevronDown size={14} />
                        </span>
                      </button>
                      <div className="media-style-grid media-style-modal-grid featured-demo-media-style-menu">
                        {styleOptions.map((style) => (
                          <button
                            className={`media-style-option ${style.id === selectedStyle.id ? 'selected' : ''}`.trim()}
                            type="button"
                            key={style.id}
                          >
                            <span className="media-style-preview">
                              {style.thumbnailUrl ? (
                                <img className="media-style-preview-image" src={style.thumbnailUrl} alt="" />
                              ) : null}
                            </span>
                            <span className="media-style-name">{style.name}</span>
                            {style.id === selectedStyle.id ? (
                              <span className="media-style-selected-mark">
                                <Check size={13} />
                              </span>
                            ) : null}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
              <MousePointer2 className="featured-demo-tour-cursor is-media-click" size={22} />
            </div>
          </div>
        </section>

        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Organize references"
            body="Let Morpheus generate your story materials or use your own. A portrait drops into an open cast card, then the rest of the cast begins filling in."
            result="Morpheus is generating the supporting character cards while your uploaded reference stays connected to the project."
          />
          <div className="featured-demo-tour-panel featured-demo-project-panel">
            <div className="detail-content">
              <div className="entity-grid featured-demo-tour-reference-grid featured-demo-cast-reference-grid">
                <DemoEntityProjectCard entity={incomingCast} kind="cast" typeLabel="Cast" isReceivingUpload />
                {generatedCast.map((entity, index) => (
                  <DemoEntityProjectCard
                    entity={entity}
                    kind="cast"
                    typeLabel="Cast"
                    key={entity.id}
                    isGenerating
                    generationIndex={index}
                  />
                ))}
              </div>
            </div>
            <div className="featured-demo-reference-upload-chip">
              {incomingCast?.imageUrl ? <img src={incomingCast.imageUrl} alt="" aria-hidden="true" /> : <Image size={16} />}
              <span>{incomingCast?.name || 'Cast portrait'}</span>
            </div>
            <MousePointer2 className="featured-demo-tour-cursor is-upload-drag" size={22} />
          </div>
        </section>

        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Review storyboard and dialogue"
            body="Frames become a storyboard you can scan. Dialogue stays under the frame timeline so the shot and line stay connected."
            result="The storyboard and timeline are pulled from the selected project, not a separate mockup."
          />
          <div className="featured-demo-tour-panel featured-demo-project-panel">
            <div className="detail-content">
              <div className="storyboard-toolbar">
                <span className="storyboard-toolbar-count">
                  {frames.length} frame{frames.length === 1 ? '' : 's'}
                </span>
                <button type="button" className="storyboard-download-link">
                  <Download size={15} />
                  Download ZIP
                </button>
              </div>
              <div className="storyboard-grid featured-demo-storyboard-grid">
                {visibleFrames.slice(0, 3).map((frame, index) => (
                  <DemoStoryboardPanel
                    frame={frame}
                    isSelected={frame.id === dialogueFrame?.id || (!dialogueFrame && index === 1)}
                    key={frame.id}
                    onActivate={onFrameActivate}
                  />
                ))}
              </div>
            </div>
            <DemoTimelineStrip
              frames={visibleFrames}
              activeFrame={dialogueFrame}
              dialogue={dialogue}
              onFrameActivate={onFrameActivate}
            />
          </div>
        </section>

        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Preview video and clip timeline"
            body="The same project turns into a muted clip preview. The clip timeline underneath keeps the frame sequence visible while the video plays."
            result="A finished project becomes a quiet walkthrough of the production flow."
          />
          <div className="featured-demo-tour-panel featured-demo-project-panel">
            <div className="detail-content detail-content-video featured-demo-video-detail">
              <div className="video-panel-shell">
                <div className={`video-panel-stage ${demo.overviewVideoUrl ? 'has-video' : 'is-empty'}`.trim()}>
                  {demo.overviewVideoUrl ? (
                    <div className="video-panel-player-stack">
                      <video
                        className="video-panel-player is-active"
                        src={demo.overviewVideoUrl}
                        poster={videoPoster}
                        muted
                        autoPlay
                        loop
                        playsInline
                        preload="metadata"
                      />
                    </div>
                  ) : (
                    <div className="video-panel-empty-state">
                      <div className="video-panel-empty-icon">
                        <Play size={30} />
                      </div>
                      <div className="video-panel-empty-copy">
                        <h3>Waiting for generated clips</h3>
                        <p>The panel auto-populates once clips are ready.</p>
                      </div>
                    </div>
                  )}
                  <div className="video-panel-overlay">
                    <div className="video-panel-copy">
                      <span className="video-panel-kicker">Silent video preview</span>
                      <strong className="video-panel-title">{activeFrame?.label || 'Clip review'}</strong>
                      <span className="video-panel-description">{demo.summary}</span>
                    </div>
                    <div className="video-panel-actions">
                      <button
                        type="button"
                        className="video-panel-mode-toggle is-playthrough"
                        aria-label="Switch video preview mode"
                      >
                        <span className="video-panel-mode-track" aria-hidden="true">
                          <span className="video-panel-mode-slot video-panel-mode-slot-left">
                            <Video size={14} />
                          </span>
                          <span className="video-panel-mode-slot video-panel-mode-slot-center">
                            <span className="video-panel-mode-center-primary">
                              <Video size={14} />
                            </span>
                            <span className="video-panel-mode-center-secondary">
                              <ArrowRight size={14} />
                            </span>
                          </span>
                          <span className="video-panel-mode-slot video-panel-mode-slot-right">
                            <Video size={14} />
                          </span>
                        </span>
                      </button>
                      <button type="button" className="video-panel-action is-secondary">
                        <Download size={15} />
                        Export
                      </button>
                    </div>
                  </div>
                  <button className="video-panel-playhead" type="button" aria-label="Play video preview">
                    <Play size={24} />
                  </button>
                </div>
              </div>
            </div>
            <DemoVideoClipStrip frames={visibleFrames} videoUrl={demo.overviewVideoUrl || null} posterUrl={videoPoster} />
          </div>
        </section>
      </div>
    </div>
  );
}

function TourStepCopy({
  title,
  body,
  result,
}: {
  title: string;
  body: string;
  result: string;
}) {
  return (
    <div className="featured-demo-tour-copy">
      <h3>{title}</h3>
      <p>{body}</p>
      <small>{result}</small>
    </div>
  );
}

function DemoEntityProjectCard({
  entity,
  kind,
  typeLabel,
  isDragTarget = false,
  isReceivingUpload = false,
  isGenerating = false,
  generationIndex = 0,
}: {
  entity: FeaturedDemoEntity | null;
  kind: 'cast' | 'location' | 'prop';
  typeLabel: string;
  isDragTarget?: boolean;
  isReceivingUpload?: boolean;
  isGenerating?: boolean;
  generationIndex?: number;
}) {
  const hasImage = Boolean(entity?.imageUrl);
  const shouldShowImage = hasImage || isReceivingUpload;
  const isCast = kind === 'cast';
  const isWide = kind === 'location';
  const Icon = kind === 'cast' ? Users : kind === 'location' ? MapPin : Package;
  const name = entity?.name || typeLabel;
  const description = entity?.description || entity?.role || 'Reference asset';

  return (
    <article
      className={`entity-card ${isCast ? 'entity-card-cast' : ''} ${isWide ? 'entity-card-wide' : ''} ${
        shouldShowImage ? 'has-image' : 'no-image'
      } ${isDragTarget ? 'is-drag-over' : ''} ${isReceivingUpload ? 'featured-demo-card-receiving' : ''} ${
        isGenerating ? 'featured-demo-card-generating' : ''
      }`.trim()}
      style={isGenerating ? ({ '--featured-demo-generation-delay': `${generationIndex * 0.34}s` } as CSSProperties) : undefined}
    >
      <div className={`entity-card-image ${isCast ? 'cast' : ''} ${isWide ? 'wide' : ''}`.trim()}>
        <button type="button" className="entity-card-upload-btn" aria-label={`Upload reference image for ${name}`}>
          <Upload size={15} />
        </button>
        {shouldShowImage ? (
          <>
            <div className="overflow-media-slot">
              {entity?.imageUrl ? (
                <img className={isCast ? 'entity-card-img-cast' : undefined} src={entity.imageUrl} alt={name} />
              ) : null}
            </div>
            {isReceivingUpload ? (
              <div className="entity-card-empty-state featured-demo-receiving-state is-active">
                <Icon size={30} style={{ color: 'var(--text-muted)' }} />
                <p className="entity-card-empty-copy">Drop a cast portrait here.</p>
              </div>
            ) : null}
            {isGenerating ? (
              <div className="featured-demo-generating-state" aria-hidden="true">
                <span className="featured-demo-generating-spinner" />
                <span>Morpheus is generating</span>
              </div>
            ) : null}
          </>
        ) : (
          <div className={`entity-card-empty-state ${isDragTarget ? 'is-active' : ''}`.trim()}>
            <Icon size={30} style={{ color: 'var(--text-muted)' }} />
            <p className="entity-card-empty-copy">Drag and drop reference image or let the system decide.</p>
          </div>
        )}
        {shouldShowImage ? (
          <>
            {isCast || kind === 'prop' ? (
              <div className="entity-card-name-pill">
                <span>{name}</span>
              </div>
            ) : null}
            <div className="entity-card-overlay">
              <div className="entity-card-overlay-header">
                <span className="entity-card-name entity-card-name-overlay">{name}</span>
              </div>
              <span className="entity-card-type entity-card-type-overlay">{typeLabel}</span>
              <p className="entity-card-story-summary entity-card-story-summary-overlay">{description}</p>
            </div>
          </>
        ) : null}
      </div>
    </article>
  );
}

function DemoStoryboardPanel({
  frame,
  isSelected,
  onActivate,
}: {
  frame: FeaturedDemoFrame;
  isSelected: boolean;
  onActivate(frameId: string): void;
}) {
  return (
    <button
      type="button"
      className={`storyboard-panel ${frame.imageUrl ? 'has-image' : 'no-image'} ${isSelected ? 'is-selected' : ''}`.trim()}
      onMouseEnter={() => onActivate(frame.id)}
      onFocus={() => onActivate(frame.id)}
    >
      {frame.imageUrl ? (
        <div className="overflow-media-slot">
          <img src={frame.imageUrl} alt={frame.label} />
        </div>
      ) : (
        <div className="storyboard-panel-text">
          <div className="storyboard-panel-meta">
            <span className="storyboard-panel-sequence">#{frame.sequence}</span>
            <span className="storyboard-panel-shot">{frame.label}</span>
          </div>
          <p className="storyboard-panel-copy">{frame.beat}</p>
        </div>
      )}
      {frame.imageUrl ? (
        <div className="storyboard-panel-overlay">
          <div className="storyboard-panel-overlay-meta">
            <span className="storyboard-panel-sequence">#{frame.sequence}</span>
            <span className="storyboard-panel-shot">{frame.label}</span>
          </div>
          <p className="storyboard-panel-overlay-copy">{frame.beat || frame.emotion}</p>
        </div>
      ) : null}
      {isSelected ? (
        <div className="storyboard-panel-selected-mark" aria-hidden="true">
          <Check size={14} style={{ color: 'var(--bg-primary)' }} />
        </div>
      ) : null}
    </button>
  );
}

function DemoTimelineStrip({
  frames,
  activeFrame,
  dialogue,
  onFrameActivate,
}: {
  frames: FeaturedDemoFrame[];
  activeFrame: FeaturedDemoFrame | null;
  dialogue: FeaturedDemoDialogue | null;
  onFrameActivate(frameId: string): void;
}) {
  return (
    <div className="timeline-bar featured-demo-tour-timeline">
      <div className="timeline-bar-header">
        <div className="timeline-bar-side">
          <span className="timeline-bar-title">Timeline</span>
          <span className="timeline-bar-meta">{frames.length} frames</span>
        </div>
        <div className="timeline-minimap" aria-hidden="true">
          <div className="timeline-minimap-track">
            {frames.map((frame) => (
              <span
                key={`mini-${frame.id}`}
                className={`timeline-minimap-segment has-media ${
                  frame.id === activeFrame?.id ? 'is-selected' : ''
                }`.trim()}
              />
            ))}
          </div>
          <span className="timeline-minimap-readout">#{activeFrame?.sequence ?? 1}</span>
        </div>
        <div className="timeline-bar-side timeline-bar-side-right">
          <div className="timeline-media-toggle">
            <button className="timeline-media-pill active" type="button">
              <Image size={12} />
              Image
            </button>
          </div>
        </div>
      </div>
      <div className="timeline-bar-content">
        <div className="timeline-rail timeline-linear-strip">
          {frames.map((frame) => {
            const isSelected = frame.id === activeFrame?.id;
            return (
              <button
                className="timeline-frame compact"
                type="button"
                key={frame.id}
                onMouseEnter={() => onFrameActivate(frame.id)}
                onFocus={() => onFrameActivate(frame.id)}
              >
                <span className="timeline-frame-shell">
                  <span className={`timeline-frame-thumb compact ${isSelected ? 'selected' : ''}`.trim()}>
                    {frame.imageUrl ? <img src={frame.imageUrl} alt="" /> : <Image size={18} />}
                    {isSelected && dialogue ? (
                      <span className="timeline-dialogue-overlay">
                        <span className="timeline-dialogue-stack">
                          <span className="timeline-dialogue-line">
                            <span className="timeline-dialogue-speaker">{dialogue.speakerTag || 'Dialogue'}:</span>{' '}
                            <span className="timeline-dialogue-copy">{dialogue.text}</span>
                          </span>
                        </span>
                      </span>
                    ) : null}
                  </span>
                </span>
                <span className="timeline-frame-number">#{frame.sequence}</span>
              </button>
            );
          })}
        </div>
      </div>
      {dialogue ? (
        <div className="featured-demo-dialogue-strip">
          <div className="timeline-dialogue-line">
            <span className="timeline-dialogue-speaker">{dialogue.speakerTag || 'Dialogue'}:</span>{' '}
            <span className="timeline-dialogue-copy">{dialogue.text}</span>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function DemoVideoClipStrip({
  frames,
  videoUrl,
  posterUrl,
}: {
  frames: FeaturedDemoFrame[];
  videoUrl: string | null;
  posterUrl?: string;
}) {
  const duration = frames.reduce((total, frame) => total + (frame.duration || 4), 0);
  return (
    <div className="timeline-bar featured-demo-video-strip">
      <div className="timeline-bar-header">
        <div className="timeline-bar-side">
          <span className="timeline-bar-title">Clip timeline</span>
          <span className="timeline-bar-meta">1 clip · {duration.toFixed(1)}s</span>
        </div>
        <div className="timeline-bar-side timeline-bar-side-right">
          <div className="timeline-media-toggle">
            <button className="timeline-media-pill active" type="button">
              <Video size={12} />
              Video
            </button>
          </div>
        </div>
      </div>
      <div className="timeline-bar-content">
        <div className="timeline-rail timeline-linear-strip is-video-strip">
          <div className="timeline-video-segment compact bundle" style={{ width: '420px' }}>
            <div className="timeline-video-segment-shell">
              <div className="timeline-video-segment-card selected">
                <div className="timeline-video-segment-media">
                  {videoUrl ? (
                    <video
                      className="timeline-video-segment-preview"
                      src={videoUrl}
                      poster={posterUrl}
                      muted
                      playsInline
                      preload="metadata"
                    />
                  ) : (
                    <div className="timeline-media-window-placeholder">
                      <Play size={16} />
                      <span>Clip pending</span>
                    </div>
                  )}
                  <div className="timeline-video-sheen" />
                  <span className="timeline-video-segment-play">
                    <Play size={14} fill="currentColor" />
                  </span>
                  <div className="timeline-video-segment-stills" aria-hidden="true">
                    {frames.slice(0, 4).map((frame) => (
                      <span className="timeline-video-segment-still" key={`still-${frame.id}`}>
                        {frame.imageUrl ? <img src={frame.imageUrl} alt="" /> : null}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="timeline-video-segment-meta">
                  <span className="timeline-video-segment-kicker">Video Bundle</span>
                  <span className="timeline-video-segment-range">
                    #{frames[0]?.sequence ?? 1}-{frames[frames.length - 1]?.sequence ?? frames.length}
                  </span>
                  <span className="timeline-video-segment-detail">
                    {frames.length} frames · {duration.toFixed(1)}s
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
