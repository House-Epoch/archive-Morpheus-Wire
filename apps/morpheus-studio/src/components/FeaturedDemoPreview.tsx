import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentType,
  type CSSProperties,
  type MouseEvent,
  type PointerEvent,
  type WheelEvent,
} from 'react';
import {
  Check,
  ChevronDown,
  Clock3,
  FileText,
  Film,
  Image,
  MapPin,
  MessageSquare,
  MousePointer2,
  Package,
  Play,
  Upload,
  Users,
  Video,
} from 'lucide-react';
import { useInViewport } from '../hooks/useInViewport';
import { MEDIA_STYLES } from '../types';

type DemoTab = 'timeline' | 'cast' | 'locations' | 'props' | 'clip';
type DemoTimelineMediaView = 'image' | 'prompt' | 'video';
type DemoTimelineEdgeDirection = 'left' | 'right' | null;

interface FeaturedDemoEntity {
  id: string;
  name: string;
  role?: string;
  description?: string;
  imageUrl?: string | null;
  thumbnailUrl?: string | null;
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
  thumbnailUrl?: string | null;
  videoPath?: string | null;
  videoUrl?: string | null;
  duration?: number;
  castIds?: string[];
  locationId?: string | null;
  propIds?: string[];
  emotion?: string;
  dialogue?: FeaturedDemoDialogue[];
}

interface FeaturedDemoManifest {
  version: number;
  source?: string;
  sourceType?: string;
  sourceProjectId?: string;
  projectPath?: string;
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
  walkthrough?: {
    timelineFrameIds?: string[];
    clipFrameIds?: string[];
    referenceCastIds?: string[];
    referenceLocationIds?: string[];
    referencePropIds?: string[];
    referenceCast?: FeaturedDemoEntity[];
    referenceLocations?: FeaturedDemoEntity[];
    referenceProps?: FeaturedDemoEntity[];
    clips?: FeaturedDemoFrame[];
  };
  overviewVideoUrl?: string | null;
  coverImageUrl?: string | null;
  coverImageOverrideUrl?: string | null;
  projectCoverImageUrl?: string | null;
  posterUrl?: string | null;
}

interface TabItem {
  id: DemoTab;
  label: string;
  count: number;
  icon: ComponentType<{ size?: number; strokeWidth?: number }>;
}

interface FeaturedDemoPreviewProps {
  mode?: 'timeline' | 'tabs' | 'tour' | 'cover';
  // When provided, skip the network fetch and render against this manifest.
  // Used by Admin Console > Walkthrough Media to live-preview unsaved config.
  manifestOverride?: FeaturedDemoManifest;
}

export type FeaturedDemoPreviewManifest = FeaturedDemoManifest;
export type FeaturedDemoPreviewEntity = FeaturedDemoEntity;
export type FeaturedDemoPreviewFrame = FeaturedDemoFrame;

interface DemoVideoClip {
  key: string;
  src: string;
  poster?: string;
  label: string;
}

// The bundled static snapshot renders immediately, then the live gateway
// manifest replaces it when available. This keeps the landing page responsive
// while still honoring the admin-selected featured project and fresh media URLs.
const STATIC_FEATURED_DEMO_MANIFEST_URL = '/demo/featured/manifest.json';
const LIVE_FEATURED_DEMO_MANIFEST_URL = '/api/demo/featured';
const FEATURED_DEMO_STATIC_FETCH_TIMEOUT_MS = 2000;
const FEATURED_DEMO_LIVE_FETCH_TIMEOUT_MS = 10000;

async function fetchWithTimeout(url: string, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}

const COVER_ART_MEDIA_STYLE: CSSProperties = {
  aspectRatio: 'auto',
  width: 'fit-content',
  maxWidth: '100%',
  maxHeight: 'min(70vh, 640px)',
  marginInline: 'auto',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  background: 'transparent',
  boxShadow: '26px 32px 48px rgba(0, 0, 0, 0.42), 8px 12px 22px rgba(11, 18, 28, 0.32)',
  transform: 'rotate(-1.4deg) translateY(-4px)',
  transformOrigin: 'center',
};

const COVER_ART_IMAGE_STYLE: CSSProperties = {
  width: 'auto',
  height: 'auto',
  maxWidth: '100%',
  maxHeight: 'min(70vh, 640px)',
  objectFit: 'contain',
  aspectRatio: 'auto',
};

const SCROLL_GLOW_REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';
const SCROLL_GLOW_RESTING_SHADOW = {
  x: 12,
  y: 28,
  blur: 46,
  alpha: 0.11,
};

function clampNumber(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function useScrollResponsiveDemoGlow<T extends HTMLElement>() {
  const [root, setRoot] = useState<T | null>(null);
  const rootRef = useCallback((node: T | null) => {
    setRoot(node);
  }, []);

  useEffect(() => {
    if (!root || typeof window === 'undefined') {
      return undefined;
    }

    const reducedMotionQuery = window.matchMedia?.(SCROLL_GLOW_REDUCED_MOTION_QUERY);
    if (reducedMotionQuery?.matches) {
      root.style.setProperty('--demo-scroll-drift-x', '0px');
      root.style.setProperty('--demo-scroll-drift-y', '0px');
      root.style.setProperty('--demo-scroll-glow-opacity', '0');
      root.style.setProperty('--demo-scroll-glow-blur', '18px');
      root.style.setProperty('--demo-scroll-glow-brightness', '1');
      root.style.setProperty('--demo-scroll-purple-shadow', '12px 28px 46px rgba(123, 92, 255, 0.11)');
      root.style.setProperty('--demo-scroll-cyan-shadow', '7px 24px 40px rgba(77, 201, 255, 0.062)');
      root.style.setProperty('--demo-scroll-component-purple-shadow', '12px 28px 46px rgba(123, 92, 255, 0.11)');
      root.style.setProperty('--demo-scroll-component-cyan-shadow', '7px 24px 40px rgba(77, 201, 255, 0.062)');
      root.style.setProperty('--demo-scroll-motion-opacity', '0');
      root.style.setProperty('--demo-scroll-motion-blur', '24px');
      root.style.setProperty('--demo-scroll-motion-scale-x', '1');
      root.style.setProperty('--demo-scroll-motion-scale-y', '1');
      root.style.setProperty('--demo-scroll-motion-origin-y', '50%');
      root.style.setProperty('--demo-scroll-smear-x', '0px');
      root.style.setProperty('--demo-scroll-smear-y', '0px');
      return undefined;
    }

    let frameId = 0;
    let settleTimer = 0;
    let lastScrollY = window.scrollY;
    let lastTimestamp = performance.now();
    const current = {
      x: 0,
      y: 0,
      opacity: 0,
      blur: 18,
      brightness: 1,
      shadowX: SCROLL_GLOW_RESTING_SHADOW.x,
      shadowY: SCROLL_GLOW_RESTING_SHADOW.y,
      shadowBlur: SCROLL_GLOW_RESTING_SHADOW.blur,
      shadowAlpha: SCROLL_GLOW_RESTING_SHADOW.alpha,
      smearX: 0,
      smearY: 0,
      motionOpacity: 0,
      motionBlur: 24,
      motionScaleX: 1,
      motionScaleY: 1,
      motionOriginY: 50,
    };
    const target = { ...current };

    const writeScrollGlowVariables = () => {
      const purpleShadow = `${current.shadowX.toFixed(2)}px ${current.shadowY.toFixed(2)}px ${current.shadowBlur.toFixed(
        2,
      )}px rgba(123, 92, 255, ${current.shadowAlpha.toFixed(3)})`;
      const cyanShadow = `${(current.shadowX * 0.55).toFixed(2)}px ${(current.shadowY * 0.86).toFixed(2)}px ${(
        current.shadowBlur * 0.88
      ).toFixed(2)}px rgba(77, 201, 255, ${(current.shadowAlpha * 0.56).toFixed(3)})`;

      root.style.setProperty('--demo-scroll-drift-x', `${current.x.toFixed(2)}px`);
      root.style.setProperty('--demo-scroll-drift-y', `${current.y.toFixed(2)}px`);
      root.style.setProperty('--demo-scroll-glow-opacity', current.opacity.toFixed(3));
      root.style.setProperty('--demo-scroll-glow-blur', `${current.blur.toFixed(2)}px`);
      root.style.setProperty('--demo-scroll-glow-brightness', current.brightness.toFixed(3));
      root.style.setProperty('--demo-scroll-purple-shadow', purpleShadow);
      root.style.setProperty('--demo-scroll-cyan-shadow', cyanShadow);
      root.style.setProperty('--demo-scroll-component-purple-shadow', purpleShadow);
      root.style.setProperty('--demo-scroll-component-cyan-shadow', cyanShadow);
      root.style.setProperty('--demo-scroll-motion-opacity', current.motionOpacity.toFixed(3));
      root.style.setProperty('--demo-scroll-motion-blur', `${current.motionBlur.toFixed(2)}px`);
      root.style.setProperty('--demo-scroll-motion-scale-x', current.motionScaleX.toFixed(3));
      root.style.setProperty('--demo-scroll-motion-scale-y', current.motionScaleY.toFixed(3));
      root.style.setProperty('--demo-scroll-motion-origin-y', `${current.motionOriginY.toFixed(2)}%`);
      root.style.setProperty('--demo-scroll-smear-x', `${current.smearX.toFixed(2)}px`);
      root.style.setProperty('--demo-scroll-smear-y', `${current.smearY.toFixed(2)}px`);
    };

    const scheduleFrame = () => {
      if (!frameId) {
        frameId = requestAnimationFrame(tickScrollGlow);
      }
    };

    const settleScrollGlow = () => {
      target.x = 0;
      target.y = 0;
      target.opacity = 0;
      target.blur = 18;
      target.brightness = 1;
      target.shadowX = SCROLL_GLOW_RESTING_SHADOW.x;
      target.shadowY = SCROLL_GLOW_RESTING_SHADOW.y;
      target.shadowBlur = SCROLL_GLOW_RESTING_SHADOW.blur;
      target.shadowAlpha = SCROLL_GLOW_RESTING_SHADOW.alpha;
      target.smearX = 0;
      target.smearY = 0;
      target.motionOpacity = 0;
      target.motionBlur = 24;
      target.motionScaleX = 1;
      target.motionScaleY = 1;
      target.motionOriginY = 50;
      scheduleFrame();
    };

    function tickScrollGlow() {
      frameId = 0;
      current.x += (target.x - current.x) * 0.16;
      current.y += (target.y - current.y) * 0.16;
      current.opacity += (target.opacity - current.opacity) * 0.18;
      current.blur += (target.blur - current.blur) * 0.18;
      current.brightness += (target.brightness - current.brightness) * 0.18;
      current.shadowX += (target.shadowX - current.shadowX) * 0.16;
      current.shadowY += (target.shadowY - current.shadowY) * 0.16;
      current.shadowBlur += (target.shadowBlur - current.shadowBlur) * 0.18;
      current.shadowAlpha += (target.shadowAlpha - current.shadowAlpha) * 0.18;
      current.smearX += (target.smearX - current.smearX) * 0.2;
      current.smearY += (target.smearY - current.smearY) * 0.2;
      current.motionOpacity += (target.motionOpacity - current.motionOpacity) * 0.2;
      current.motionBlur += (target.motionBlur - current.motionBlur) * 0.18;
      current.motionScaleX += (target.motionScaleX - current.motionScaleX) * 0.18;
      current.motionScaleY += (target.motionScaleY - current.motionScaleY) * 0.18;
      current.motionOriginY += (target.motionOriginY - current.motionOriginY) * 0.14;
      writeScrollGlowVariables();

      const stillMoving =
        Math.abs(target.x - current.x) > 0.04 ||
        Math.abs(target.y - current.y) > 0.04 ||
        Math.abs(target.opacity - current.opacity) > 0.002 ||
        Math.abs(target.blur - current.blur) > 0.04 ||
        Math.abs(target.brightness - current.brightness) > 0.002 ||
        Math.abs(target.shadowX - current.shadowX) > 0.05 ||
        Math.abs(target.shadowY - current.shadowY) > 0.05 ||
        Math.abs(target.shadowBlur - current.shadowBlur) > 0.05 ||
        Math.abs(target.shadowAlpha - current.shadowAlpha) > 0.002 ||
        Math.abs(target.smearX - current.smearX) > 0.05 ||
        Math.abs(target.smearY - current.smearY) > 0.05 ||
        Math.abs(target.motionOpacity - current.motionOpacity) > 0.002 ||
        Math.abs(target.motionScaleX - current.motionScaleX) > 0.002 ||
        Math.abs(target.motionScaleY - current.motionScaleY) > 0.002 ||
        Math.abs(target.motionOriginY - current.motionOriginY) > 0.05;

      if (stillMoving) {
        scheduleFrame();
      }
    }

    const handleScroll = () => {
      const now = performance.now();
      const scrollY = window.scrollY;
      const deltaY = scrollY - lastScrollY;
      const deltaTime = Math.max(16, now - lastTimestamp);
      const velocity = deltaY / deltaTime;
      const intensity = clampNumber(Math.abs(velocity) / 2.4, 0, 1);
      const direction = velocity === 0 ? 0 : velocity > 0 ? 1 : -1;

      lastScrollY = scrollY;
      lastTimestamp = now;
      target.x = clampNumber(velocity * 4.6, -16, 16);
      target.y = clampNumber(velocity * 14, -54, 54);
      target.opacity = intensity * 0.3;
      target.blur = 18 + intensity * 22;
      target.brightness = 1 + intensity * 0.34;
      target.shadowX = SCROLL_GLOW_RESTING_SHADOW.x + clampNumber(velocity * 14, -38, 38);
      target.shadowY = SCROLL_GLOW_RESTING_SHADOW.y + intensity * 20;
      target.shadowBlur = SCROLL_GLOW_RESTING_SHADOW.blur + intensity * 48;
      target.shadowAlpha = SCROLL_GLOW_RESTING_SHADOW.alpha + intensity * 0.14;
      target.smearX = clampNumber(velocity * 2.8, -12, 12);
      target.smearY = clampNumber(velocity * 28, -96, 96);
      target.motionOpacity = intensity * 0.42;
      target.motionBlur = 24 + intensity * 34;
      target.motionScaleX = 1 + intensity * 0.08;
      target.motionScaleY = 1 + intensity * 1.18;
      target.motionOriginY = direction > 0 ? 16 : direction < 0 ? 84 : 50;
      scheduleFrame();

      if (settleTimer) {
        window.clearTimeout(settleTimer);
      }
      settleTimer = window.setTimeout(settleScrollGlow, 140);
    };

    writeScrollGlowVariables();
    window.addEventListener('scroll', handleScroll, { passive: true });

    return () => {
      window.removeEventListener('scroll', handleScroll);
      if (frameId) {
        cancelAnimationFrame(frameId);
      }
      if (settleTimer) {
        window.clearTimeout(settleTimer);
      }
    };
  }, [root]);

  return rootRef;
}

function namesForIds(ids: string[] | undefined, lookup: Map<string, string>): string[] {
  return (ids || []).map((id) => lookup.get(id) || id).filter(Boolean);
}

function isReferenceImage(entity: FeaturedDemoEntity): boolean {
  return entity.imageKind === 'reference';
}

function entityImageUrl(entity: FeaturedDemoEntity | null | undefined): string | null {
  return entity?.imageUrl || entity?.thumbnailUrl || null;
}

function entityThumbnailUrl(entity: FeaturedDemoEntity | null | undefined): string | null {
  return entity?.thumbnailUrl || entity?.imageUrl || null;
}

function frameThumbnailUrl(frame: FeaturedDemoFrame | null | undefined): string | null {
  return frame?.thumbnailUrl || frame?.imageUrl || null;
}

function demoVideoClips(
  demo: FeaturedDemoManifest,
  frames: FeaturedDemoFrame[],
  fallbackPoster: string | null,
): DemoVideoClip[] {
  const clips: DemoVideoClip[] = [];
  const seen = new Set<string>();
  for (const frame of frames) {
    if (!frame.videoUrl) {
      continue;
    }
    const key = frame.videoPath || frame.videoUrl || frame.id;
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    clips.push({
      key,
      src: frame.videoUrl,
      poster: frameThumbnailUrl(frame) || fallbackPoster || undefined,
      label: frame.label || `Frame ${frame.sequence}`,
    });
  }
  if (clips.length === 0 && demo.overviewVideoUrl) {
    clips.push({
      key: demo.overviewVideoUrl,
      src: demo.overviewVideoUrl,
      poster: demo.posterUrl || fallbackPoster || undefined,
      label: `${demo.title} preview`,
    });
  }
  return clips;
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

function FeaturedDemoProjectShowcase({ mode = 'tabs', manifestOverride }: FeaturedDemoPreviewProps) {
  const [demo, setDemo] = useState<FeaturedDemoManifest | null>(manifestOverride ?? null);
  const [activeTab, setActiveTab] = useState<DemoTab>(mode === 'tabs' ? 'cast' : 'timeline');
  const [activeFrameId, setActiveFrameId] = useState<string | null>(
    manifestOverride?.timeline?.[0]?.id ?? null,
  );
  const [loadFailed, setLoadFailed] = useState(false);
  const previewMotionRef = useScrollResponsiveDemoGlow<HTMLDivElement>();
  const timelineRailRef = useRef<HTMLDivElement | null>(null);

  // When a manifestOverride is supplied (embeds/tests) we render it directly
  // instead of fetching. Sync on change during render rather than inside the
  // effect below — the React-recommended alternative that avoids a
  // setState-in-effect cascade (https://react.dev/learn/you-might-not-need-an-effect).
  const [prevManifestOverride, setPrevManifestOverride] = useState(manifestOverride);
  if (prevManifestOverride !== manifestOverride) {
    setPrevManifestOverride(manifestOverride);
    if (manifestOverride) {
      setDemo(manifestOverride);
      setActiveFrameId(manifestOverride.timeline?.[0]?.id ?? null);
      setLoadFailed(false);
    }
  }

  useEffect(() => {
    if (manifestOverride) {
      return;
    }
    let cancelled = false;
    const applyDemoManifest = (payload: FeaturedDemoManifest) => {
      setDemo(payload);
      setActiveFrameId(payload.timeline?.[0]?.id ?? null);
      setLoadFailed(false);
    };
    const fetchDemoManifest = async (url: string, timeoutMs: number) => {
      const response = await fetchWithTimeout(url, timeoutMs);
      if (!response.ok) {
        throw new Error(`${url} HTTP ${response.status}`);
      }
      return (await response.json()) as FeaturedDemoManifest;
    };
    async function loadDemo() {
      let staticPayload: FeaturedDemoManifest | null = null;
      let staticError: Error | null = null;

      try {
        staticPayload = await fetchDemoManifest(
          STATIC_FEATURED_DEMO_MANIFEST_URL,
          FEATURED_DEMO_STATIC_FETCH_TIMEOUT_MS,
        );
        if (!cancelled) {
          applyDemoManifest(staticPayload);
        }
      } catch (error) {
        staticError = error as Error;
        if (cancelled) return;
      }

      try {
        const livePayload = await fetchDemoManifest(
          LIVE_FEATURED_DEMO_MANIFEST_URL,
          FEATURED_DEMO_LIVE_FETCH_TIMEOUT_MS,
        );
        if (!cancelled) {
          applyDemoManifest(livePayload);
        }
      } catch (error) {
        if (!cancelled) {
          if (!staticPayload) {
            console.warn('Featured demo manifest unavailable:', error || staticError);
            setLoadFailed(true);
          } else {
            console.debug('Live featured demo manifest unavailable; using bundled snapshot:', error);
          }
        }
      }
    }
    void loadDemo();
    return () => {
      cancelled = true;
    };
  }, [manifestOverride]);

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

  const frames = useMemo(() => demo?.timeline ?? [], [demo]);
  const walkthroughClipFrames = useMemo(() => demo?.walkthrough?.clips ?? [], [demo]);
  const cast = useMemo(() => demo?.entities.cast ?? [], [demo]);
  const locations = useMemo(() => demo?.entities.locations ?? [], [demo]);
  const props = useMemo(() => demo?.entities.props ?? [], [demo]);
  const activeFrame = useMemo(
    () => frames.find((frame) => frame.id === activeFrameId) ?? frames[0] ?? null,
    [activeFrameId, frames],
  );
  // Memoize so the derived URL is a stable dependency of previewVideoClips
  // below; a plain const trips the compiler's preserve-manual-memoization rule.
  const activeImageUrl = useMemo(
    () => activeFrame?.imageUrl || demo?.posterUrl || frames[0]?.imageUrl || null,
    [activeFrame, demo, frames],
  );
  const previewVideoClips = useMemo(
    () => (demo ? demoVideoClips(
      demo,
      walkthroughClipFrames.length ? walkthroughClipFrames : frames,
      activeImageUrl,
    ) : []),
    [activeImageUrl, demo, frames, walkthroughClipFrames],
  );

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
      { id: 'clip', label: 'Clip', count: previewVideoClips.length, icon: Video },
    ],
    [cast.length, frames.length, locations.length, previewVideoClips.length, props.length],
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
    ? 'Project Tour'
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
        referenceCast={demo.walkthrough?.referenceCast ?? []}
        activeFrame={activeFrame}
        activeImageUrl={activeImageUrl}
        onFrameActivate={setActiveFrameId}
      />
    );
  }

  if (mode === 'cover') {
    return (
      <FeaturedDemoCoverBlock
        demo={demo}
        frames={frames}
        activeImageUrl={activeImageUrl}
      />
    );
  }

  return (
    <div
      className={`featured-demo-preview featured-demo-preview-${mode} featured-demo-scroll-reactive`.trim()}
      ref={previewMotionRef}
      aria-label={`${showcaseLabel} from featured Morpheus Wire demo`}
    >
      <div className="featured-demo-toolbar">
        <div className="featured-demo-title-block">
          <span>{showcaseLabel}</span>
          <strong>{demo.title}</strong>
        </div>
        {!isTimelineMode ? (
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
        ) : null}
      </div>

      <div className="featured-demo-grid">
        <div className="featured-demo-stage">
          <div className="featured-demo-media">
            {activeTab === 'clip' && previewVideoClips.length > 0 ? (
              <DemoVideoPlaythrough clips={previewVideoClips} className="featured-demo-video" />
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

          {!isTimelineMode ? (
            <div className="featured-demo-frame-meta">
              <span>{demo.counts?.frames ?? frames.length} frames</span>
              <span>{demo.counts?.cast ?? cast.length} cast</span>
              <span>{demo.counts?.locations ?? locations.length} location</span>
              <span>{demo.counts?.props ?? props.length} props</span>
            </div>
          ) : null}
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
                    {entityThumbnailUrl(entity) ? <img src={entityThumbnailUrl(entity) || ''} alt={entity.name} loading="lazy" decoding="async" /> : <Film size={18} />}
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
              {frameThumbnailUrl(frame) ? <img src={frameThumbnailUrl(frame) || ''} alt="" aria-hidden="true" loading="lazy" decoding="async" /> : null}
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
              {frameThumbnailUrl(frame) ? <img src={frameThumbnailUrl(frame) || ''} alt="" aria-hidden="true" loading="lazy" decoding="async" /> : <Film size={18} />}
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
                        {entityThumbnailUrl(item) ? <img src={entityThumbnailUrl(item) || ''} alt={item.name} loading="lazy" decoding="async" /> : <Film size={16} />}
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
                {entityThumbnailUrl(item.item) ? <img src={entityThumbnailUrl(item.item) || ''} alt="" aria-hidden="true" loading="lazy" decoding="async" /> : null}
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
  referenceCast: FeaturedDemoEntity[];
  activeFrame: FeaturedDemoFrame | null;
  activeImageUrl: string | null;
  onFrameActivate(frameId: string): void;
}

function FeaturedDemoCoverBlock({
  demo,
  frames,
  activeImageUrl,
}: {
  demo: FeaturedDemoManifest;
  frames: FeaturedDemoFrame[];
  activeImageUrl: string | null;
}) {
  const coverMotionRef = useScrollResponsiveDemoGlow<HTMLDivElement>();
  const [coverImageFailed, setCoverImageFailed] = useState(false);
  const [prevCoverImageUrl, setPrevCoverImageUrl] = useState(demo.coverImageUrl);
  if (prevCoverImageUrl !== demo.coverImageUrl) {
    setPrevCoverImageUrl(demo.coverImageUrl);
    setCoverImageFailed(false);
  }
  const preferredCoverArtUrl = !coverImageFailed ? demo.coverImageUrl : null;
  const coverArtUrl = preferredCoverArtUrl || demo.posterUrl || activeImageUrl || frames[0]?.imageUrl || null;

  return (
    <div
      className="featured-demo-preview featured-demo-tour featured-demo-cover-block featured-demo-scroll-reactive"
      ref={coverMotionRef}
      aria-label="Featured project cover walkthrough"
    >
      <div className="featured-demo-tour-stack">
        <section className="featured-demo-tour-step">
          <div className="featured-demo-tour-copy">
            <span className="access-section-eyebrow">Project timeline</span>
            <h2 className="access-section-title">
              See how it's built. <em>{demo.title}</em>
            </h2>
            <div className="access-section-lede">
              Follow one project from cover art into references, frames, dialogue and motion.
            </div>
          </div>
          <div className="featured-demo-tour-panel">
            <div className="featured-demo-media" style={COVER_ART_MEDIA_STYLE}>
              {coverArtUrl ? (
                <img
                  src={coverArtUrl}
                  alt={`${demo.title} cover art`}
                  style={COVER_ART_IMAGE_STYLE}
                  loading="eager"
                  decoding="async"
                  onError={() => {
                    if (!coverImageFailed && coverArtUrl === demo.coverImageUrl) {
                      setCoverImageFailed(true);
                    }
                  }}
                />
              ) : null}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

function FeaturedDemoTour({
  demo,
  frames,
  cast,
  referenceCast,
  activeFrame,
  activeImageUrl,
  onFrameActivate,
}: FeaturedDemoTourProps) {
  const tourMotionRef = useScrollResponsiveDemoGlow<HTMLDivElement>();
  const selectedStyle =
    MEDIA_STYLES.find((style) => style.id === demo.mediaStyle) ??
    MEDIA_STYLES.find((style) => style.name.toLowerCase() === String(demo.mediaStyle || '').toLowerCase()) ??
    MEDIA_STYLES[0];
  const styleOptions = [
    selectedStyle,
    ...MEDIA_STYLES.filter((style) => style.id !== selectedStyle.id),
  ].slice(0, 4);
  const visibleFrames = frames.slice(0, 6);
  const selectedReferenceCast = referenceCast.length ? referenceCast : cast;
  const incomingCast = selectedReferenceCast[0] ?? null;
  const generatedCast = selectedReferenceCast.slice(1, 4);
  const selectedStoryFrame = visibleFrames.find((frame) => frame.id === activeFrame?.id) ?? visibleFrames[0] ?? null;
  const dialogue = selectedStoryFrame?.dialogue?.[0] ?? null;
  const videoPoster = demo.posterUrl || activeImageUrl || visibleFrames[0]?.imageUrl || undefined;
  const clips = useMemo(
    () => demoVideoClips(demo, demo.walkthrough?.clips?.length ? demo.walkthrough.clips : frames, videoPoster || null),
    [demo, frames, videoPoster],
  );

  return (
    <div
      className="featured-demo-preview featured-demo-tour featured-demo-scroll-reactive"
      ref={tourMotionRef}
      aria-label="Featured project workflow tour"
    >
      <div className="featured-demo-tour-stack">
        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Onboard the project"
            body="Share your idea, input a prompt or your script, and simply select your visual style to start your production."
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
                              <img className="media-style-provider-logo" src={style.videoProvider === 'Replicate' ? '/model-logos/replicate.svg' : '/model-logos/grok.svg'} alt={`${style.videoProvider} video model`} />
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
            body="BYOA. Bring your own assets. Simply drag and drop your reference images to use, or let Morpheus generate them from your story."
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
              {entityThumbnailUrl(incomingCast) ? <img src={entityThumbnailUrl(incomingCast) || ''} alt="" aria-hidden="true" /> : <Image size={16} />}
              <span>{incomingCast?.name || 'Cast portrait'}</span>
            </div>
            <MousePointer2 className="featured-demo-tour-cursor is-upload-drag" size={22} />
          </div>
        </section>

        <section className="featured-demo-tour-step">
          <TourStepCopy
            title="Review storyboard and dialogue"
            body="Frames become a storyboard you can scan. Dialogue stays under the frame timeline so the shot and line stay connected."
          />
          <div className="featured-demo-tour-panel featured-demo-project-panel">
            <div className="detail-content">
              <DemoStoryboardFocus frame={selectedStoryFrame} dialogue={dialogue} />
            </div>
            <DemoTimelineStrip
              frames={visibleFrames}
              activeFrame={selectedStoryFrame}
              videoUrl={demo.overviewVideoUrl || null}
              posterUrl={videoPoster}
              onFrameActivate={onFrameActivate}
            />
          </div>
        </section>

        <section className="featured-demo-tour-step featured-demo-tour-step-video">
          <TourStepCopy
            title="Preview video and clip timeline"
            body="See your story come to life with motion picture and agentic tailoring."
          />
          <div className="featured-demo-tour-panel featured-demo-project-panel">
            <div className="detail-content detail-content-video featured-demo-video-detail">
              <div className="video-panel-shell">
                <div className={`video-panel-stage ${clips.length > 0 ? 'has-video' : 'is-empty'}`.trim()}>
                  {clips.length > 0 ? (
                    <div className="video-panel-player-stack">
                      <DemoVideoPlaythrough clips={clips} />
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
                </div>
              </div>
            </div>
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
  result?: string;
}) {
  return (
    <div className="featured-demo-tour-copy">
      <h3>{title}</h3>
      <p>{body}</p>
      {result ? <small>{result}</small> : null}
    </div>
  );
}

function DemoVideoPlaythrough({
  clips,
  className = 'video-panel-player is-active',
}: {
  clips: DemoVideoClip[];
  className?: string;
}) {
  const [activeClipIndex, setActiveClipIndex] = useState(0);
  const [videoRef, shouldLoadVideo] = useInViewport<HTMLVideoElement>({ rootMargin: '520px' });
  const clipSignature = clips.map((clip) => clip.key).join('|');
  const [prevClipSignature, setPrevClipSignature] = useState(clipSignature);
  if (prevClipSignature !== clipSignature) {
    setPrevClipSignature(clipSignature);
    setActiveClipIndex(0);
  }
  const activeClip = clips[activeClipIndex] ?? clips[0] ?? null;

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !activeClip || !shouldLoadVideo) {
      return;
    }
    video.currentTime = 0;
    void video.play().catch(() => {
      // Muted autoplay can still be paused by browser policy or tab state.
    });
  }, [activeClip, shouldLoadVideo, videoRef]);

  const advanceClip = useCallback(() => {
    if (clips.length <= 1) {
      return;
    }
    setActiveClipIndex((current) => (current + 1) % clips.length);
  }, [clips.length]);

  if (!activeClip) {
    return null;
  }

  return (
    <video
      className={className}
      data-active-clip={activeClip.key}
      data-clip-count={clips.length}
      data-testid="featured-demo-video-playthrough"
      key={activeClip.key}
      muted
      onEnded={advanceClip}
      onError={advanceClip}
      playsInline
      poster={activeClip.poster}
      preload={shouldLoadVideo ? 'metadata' : 'none'}
      ref={videoRef}
      src={shouldLoadVideo ? activeClip.src : undefined}
      title={activeClip.label}
      autoPlay={shouldLoadVideo}
      loop={clips.length <= 1}
    />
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
  const displayImageUrl = entityImageUrl(entity);
  const hasImage = Boolean(displayImageUrl);
  const shouldShowImage = hasImage || isReceivingUpload;
  const isCast = kind === 'cast';
  const isWide = kind === 'location';
  const isProp = kind === 'prop';
  const Icon = kind === 'cast' ? Users : kind === 'location' ? MapPin : Package;
  const name = entity?.name || typeLabel;
  const description = entity?.description || entity?.role || 'Reference asset';

  return (
    <article
      className={`entity-card ${isCast ? 'entity-card-cast' : ''} ${isWide ? 'entity-card-wide' : ''} ${
        isProp ? 'entity-card-prop' : ''
      } ${shouldShowImage ? 'has-image' : 'no-image'} ${isDragTarget ? 'is-drag-over' : ''} ${isReceivingUpload ? 'featured-demo-card-receiving' : ''} ${
        isGenerating ? 'featured-demo-card-generating' : ''
      }`.trim()}
      style={isGenerating ? ({ '--featured-demo-generation-delay': `${generationIndex * 0.34}s` } as CSSProperties) : undefined}
    >
      <div className={`entity-card-image ${isCast ? 'cast' : ''} ${isWide ? 'wide' : ''} ${isProp ? 'prop' : ''}`.trim()}>
        <button type="button" className="entity-card-upload-btn" aria-label={`Upload reference image for ${name}`}>
          <Upload size={15} />
        </button>
        {shouldShowImage ? (
          <>
            <div className="overflow-media-slot">
              {displayImageUrl ? (
                <img className={isCast ? 'entity-card-img-cast' : undefined} src={displayImageUrl} alt={name} />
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

function DemoStoryboardFocus({
  frame,
  dialogue,
}: {
  frame: FeaturedDemoFrame | null;
  dialogue: FeaturedDemoDialogue | null;
}) {
  if (!frame) {
    return null;
  }

  return (
    <div className="featured-demo-storyboard-focus">
      <div className={`featured-demo-storyboard-focus-media ${frame.imageUrl ? 'has-image' : 'no-image'}`.trim()}>
        {frame.imageUrl ? (
          <img src={frame.imageUrl} alt={frame.label} />
        ) : (
          <div className="timeline-media-window-placeholder">
            <Image size={20} />
            <span>Image pending</span>
          </div>
        )}
      </div>
      <div className="featured-demo-storyboard-focus-copy">
        <span className="featured-demo-storyboard-kicker">Selected frame</span>
        <div className="featured-demo-storyboard-heading">
          <strong>{frame.label}</strong>
          <span>{formatDuration(frame.duration)}</span>
        </div>
        <p>{frame.beat || frame.emotion || 'This selected frame updates as you move through the timeline.'}</p>
        {dialogue ? (
          <div className="featured-demo-storyboard-dialogue">
            <span>{dialogue.speakerTag || 'Dialogue'}</span>
            <p>{dialogue.text}</p>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function DemoTimelineStrip({
  frames,
  activeFrame,
  videoUrl,
  posterUrl,
  onFrameActivate,
}: {
  frames: FeaturedDemoFrame[];
  activeFrame: FeaturedDemoFrame | null;
  videoUrl: string | null;
  posterUrl?: string;
  onFrameActivate(frameId: string): void;
}) {
  const [mediaView, setMediaView] = useState<DemoTimelineMediaView>('image');
  const [showDialogueOverlay, setShowDialogueOverlay] = useState(true);
  const [edgeDirection, setEdgeDirection] = useState<DemoTimelineEdgeDirection>(null);
  const timelineScrollRef = useRef<HTMLDivElement | null>(null);
  const verticalScrollLockRef = useRef<{
    scrollY: number;
    htmlOverflowY: string;
    bodyOverflowY: string;
  } | null>(null);
  const edgeScrollRef = useRef<{
    direction: DemoTimelineEdgeDirection;
    speed: number;
    frame: number;
    lastTimestamp: number;
  }>({
    direction: null,
    speed: 0,
    frame: 0,
    lastTimestamp: 0,
  });
  const selectedFrame = activeFrame ?? frames[0] ?? null;
  const totalDuration = frames.reduce((total, frame) => total + (frame.duration || 4), 0);

  const lockTimelineVerticalScroll = useCallback(() => {
    if (typeof window === 'undefined' || verticalScrollLockRef.current) {
      return;
    }
    verticalScrollLockRef.current = {
      scrollY: window.scrollY,
      htmlOverflowY: document.documentElement.style.overflowY,
      bodyOverflowY: document.body.style.overflowY,
    };
    document.documentElement.style.overflowY = 'hidden';
    document.body.style.overflowY = 'hidden';
  }, []);

  const unlockTimelineVerticalScroll = useCallback(() => {
    const lock = verticalScrollLockRef.current;
    if (!lock || typeof window === 'undefined') {
      return;
    }
    document.documentElement.style.overflowY = lock.htmlOverflowY;
    document.body.style.overflowY = lock.bodyOverflowY;
    if (Math.abs(window.scrollY - lock.scrollY) > 1) {
      window.scrollTo(window.scrollX, lock.scrollY);
    }
    verticalScrollLockRef.current = null;
  }, []);

  const stopTimelineHoverScroll = useCallback(() => {
    const state = edgeScrollRef.current;
    if (state.frame) {
      cancelAnimationFrame(state.frame);
    }
    state.direction = null;
    state.speed = 0;
    state.frame = 0;
    state.lastTimestamp = 0;
    unlockTimelineVerticalScroll();
    setEdgeDirection(null);
  }, [unlockTimelineVerticalScroll]);

  const handleTimelineHoverTick = useCallback((timestamp: number) => {
    const state = edgeScrollRef.current;
    const scroller = timelineScrollRef.current;
    if (!state.direction || !scroller) {
      if (state.frame) {
        cancelAnimationFrame(state.frame);
      }
      state.direction = null;
      state.speed = 0;
      state.frame = 0;
      state.lastTimestamp = 0;
      return;
    }
    const deltaTime = state.lastTimestamp ? Math.min(48, timestamp - state.lastTimestamp) : 16;
    state.lastTimestamp = timestamp;
    const directionMultiplier = state.direction === 'right' ? 1 : -1;
    scroller.scrollLeft += directionMultiplier * state.speed * (deltaTime / 1000);
  }, []);

  const handleTimelineHoverMove = useCallback((event: MouseEvent<HTMLDivElement> | PointerEvent<HTMLDivElement>) => {
    const scroller = timelineScrollRef.current;
    if (!scroller || scroller.scrollWidth <= scroller.clientWidth) {
      stopTimelineHoverScroll();
      return;
    }
    const rect = scroller.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const edgeZone = Math.min(170, rect.width * 0.18);
    let direction: DemoTimelineEdgeDirection = null;
    let intensity = 0;
    if (x < edgeZone) {
      direction = 'left';
      intensity = 1 - x / edgeZone;
    } else if (x > rect.width - edgeZone) {
      direction = 'right';
      intensity = 1 - (rect.width - x) / edgeZone;
    }
    if (!direction || intensity <= 0) {
      stopTimelineHoverScroll();
      return;
    }
    const state = edgeScrollRef.current;
    lockTimelineVerticalScroll();
    state.direction = direction;
    state.speed = 80 + Math.min(1, intensity) * 1170;
    setEdgeDirection(direction);
    if (!state.frame) {
      state.lastTimestamp = performance.now();
      state.frame = requestAnimationFrame(handleTimelineHoverTick);
    }
  }, [handleTimelineHoverTick, lockTimelineVerticalScroll, stopTimelineHoverScroll]);

  const handleTimelineWheel = useCallback((event: WheelEvent<HTMLDivElement>) => {
    if (edgeScrollRef.current.direction) {
      event.preventDefault();
      event.stopPropagation();
      const lock = verticalScrollLockRef.current;
      if (lock && Math.abs(window.scrollY - lock.scrollY) > 1) {
        window.scrollTo(window.scrollX, lock.scrollY);
      }
    }
  }, []);

  useEffect(() => {
    const scroller = timelineScrollRef.current;
    if (!scroller) {
      return undefined;
    }

    const handleLockedWheel = (event: globalThis.WheelEvent) => {
      const lock = verticalScrollLockRef.current;
      if (!edgeScrollRef.current.direction || !lock) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();

      if (event.deltaX !== 0) {
        const maxScrollLeft = Math.max(0, scroller.scrollWidth - scroller.clientWidth);
        scroller.scrollLeft = Math.max(0, Math.min(maxScrollLeft, scroller.scrollLeft + event.deltaX));
      }
      if (Math.abs(window.scrollY - lock.scrollY) > 1) {
        window.scrollTo(window.scrollX, lock.scrollY);
      }
    };

    scroller.addEventListener('wheel', handleLockedWheel, { passive: false, capture: true });
    return () => {
      scroller.removeEventListener('wheel', handleLockedWheel, true);
    };
  }, []);

  useEffect(() => stopTimelineHoverScroll, [stopTimelineHoverScroll]);

  const renderDialogueOverlay = (frame: FeaturedDemoFrame, isSelected: boolean) => {
    if (!showDialogueOverlay || isSelected || !frame.dialogue?.length) {
      return null;
    }
    return (
      <div className="timeline-dialogue-overlay" style={{ '--timeline-dialogue-font-size': '12px' } as CSSProperties}>
        <div className="timeline-dialogue-stack">
          {frame.dialogue.slice(0, 2).map((line, index) => (
            <div className="timeline-dialogue-line" key={`${frame.id}-dialogue-${index}`}>
              <span className="timeline-dialogue-speaker">{line.speakerTag || 'Dialogue'}:</span>{' '}
              <span className="timeline-dialogue-copy">{line.text}</span>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const renderFrameMedia = (frame: FeaturedDemoFrame) => {
    if (mediaView === 'prompt') {
      return (
        <div className="featured-demo-timeline-prompt-card">
          <span>{frame.beat || frame.emotion || 'Prompt material ready for review.'}</span>
        </div>
      );
    }
    const thumbUrl = frameThumbnailUrl(frame);
    return thumbUrl ? (
      <img src={thumbUrl} alt={frame.label} loading="lazy" decoding="async" />
    ) : (
      <div className="timeline-media-window-placeholder">
        <Image size={18} />
        <span>Image pending</span>
      </div>
    );
  };

  const renderFrame = (frame: FeaturedDemoFrame, index: number) => {
    const isSelected = frame.id === selectedFrame?.id;
    const frameWidth = Math.max(110, Math.min(340, Math.round((frame.duration || 4) * 50)));
    return (
      <div className="timeline-frame compact" data-timeline-index={index} data-frame-id={frame.id} key={frame.id}>
        <div className="timeline-frame-shell" style={{ width: `${frameWidth}px`, gridTemplateColumns: `minmax(0, ${frameWidth}px)` }}>
          <button
            type="button"
            aria-label={`Select ${frame.label}`}
            className={`timeline-frame-thumb compact ${isSelected ? 'selected' : ''}`.trim()}
            onMouseEnter={() => onFrameActivate(frame.id)}
            onFocus={() => onFrameActivate(frame.id)}
            onClick={() => onFrameActivate(frame.id)}
          >
            {renderFrameMedia(frame)}
            {mediaView === 'image' ? renderDialogueOverlay(frame, isSelected) : null}
          </button>
        </div>
        <span className="timeline-frame-number">#{frame.sequence}</span>
      </div>
    );
  };

  // Unlike the editor timeline, the demo strip shows a single bundle card,
  // so it sizes to the strip (via .featured-demo-tour-timeline CSS) instead
  // of a duration-derived pixel width that can overflow the tour panel.
  const renderVideoSegment = () => (
    <div className="timeline-video-segment compact bundle">
      <div className="timeline-video-segment-shell">
        <button type="button" className="timeline-video-segment-card selected" aria-label="Review video bundle">
          <div className="timeline-video-segment-media">
            {videoUrl ? (
              <video
                className="timeline-video-segment-preview"
                src={videoUrl}
                poster={posterUrl}
                preload="none"
                muted
                playsInline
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
                <span className="timeline-video-segment-still" key={`tour-still-${frame.id}`}>
                  {frameThumbnailUrl(frame) ? <img src={frameThumbnailUrl(frame) || ''} alt="" loading="lazy" decoding="async" /> : null}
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
              {frames.length} frames · {totalDuration.toFixed(1)}s
            </span>
          </div>
        </button>
      </div>
    </div>
  );

  return (
    <div className="timeline-bar featured-demo-tour-timeline">
      <div className="timeline-bar-header">
        <div className="timeline-bar-side timeline-bar-side-left">
          <span className="timeline-bar-title">Timeline</span>
          <span className="timeline-bar-meta">{frames.length} frames</span>
        </div>

        <div className="timeline-media-toggle">
          {(['image', 'prompt', 'video'] as const).map((view) => (
            <button
              className={`timeline-media-pill ${mediaView === view ? 'active' : ''}`.trim()}
              data-testid={`featured-demo-timeline-media-toggle-${view}`}
              key={view}
              onClick={() => setMediaView(view)}
              type="button"
            >
              {view === 'image' ? <Image size={12} /> : null}
              {view === 'prompt' ? <FileText size={12} /> : null}
              {view === 'video' ? <Play size={12} /> : null}
              {view}
            </button>
          ))}
          <button
            className={`timeline-media-pill ${showDialogueOverlay ? 'active' : ''}`.trim()}
            data-testid="featured-demo-timeline-dialogue-toggle"
            onClick={() => setShowDialogueOverlay((current) => !current)}
            type="button"
          >
            <MessageSquare size={12} />
            Display Dialogue
          </button>
        </div>
      </div>
      <div
        className={[
          'timeline-bar-content',
          edgeDirection === 'left' ? 'is-edge-scroll-left' : '',
          edgeDirection === 'right' ? 'is-edge-scroll-right' : '',
          edgeDirection ? 'is-vertical-scroll-locked' : '',
        ].filter(Boolean).join(' ')}
        onMouseEnter={handleTimelineHoverMove}
        onMouseLeave={stopTimelineHoverScroll}
        onMouseMoveCapture={handleTimelineHoverMove}
        onPointerEnter={handleTimelineHoverMove}
        onPointerLeave={stopTimelineHoverScroll}
        onPointerMoveCapture={handleTimelineHoverMove}
        onWheelCapture={handleTimelineWheel}
        ref={timelineScrollRef}
      >
        <div className={`timeline-rail timeline-linear-strip ${mediaView === 'video' ? 'is-video-strip' : 'is-frame-strip'}`}>
          {mediaView === 'video' ? renderVideoSegment() : frames.map((frame, index) => renderFrame(frame, index))}
        </div>
      </div>
    </div>
  );
}
