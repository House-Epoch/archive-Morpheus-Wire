import { useEffect, useMemo, useState, type ImgHTMLAttributes } from 'react';
import { useInViewport } from '../hooks/useInViewport';
import { loadImageBlobUrl } from '../lib/imageBlobCache';

/**
 * <MediaImage> wraps <img> with an explicit load / error state so cells
 * that are waiting on a Replicate-generated asset show a shimmering
 * gradient overlay instead of reading as "empty / broken / lost".
 *
 * Before: while a frame / cast / location image was streaming in, the
 * card was a solid dark rectangle — indistinguishable from a genuinely
 * missing asset. Users read that as a failure and refreshed.
 *
 * After: the shimmer overlay makes it read as "something is coming";
 * the overlay fades out as soon as the browser decodes the image.
 *
 * Also resets the loading state when `src` actually changes, so the
 * shimmer reappears for a retry-then-new-URL flow (signed-URL refresh,
 * frame regenerate) instead of staying stuck on the previous bytes.
 *
 * CONCURRENCY_ROADMAP C3 — the underlying <img> only mounts once the
 * wrapper enters the viewport (200px root margin), so a workspace
 * with 26 timeline frames doesn't fire 26 CDN fetches up front.
 * The shimmer overlay still renders pre-viewport so the cell looks
 * intentionally empty rather than blank.
 */
export interface MediaImageProps
  extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'onLoad' | 'onError' | 'src'> {
  src: string | null | undefined;
  /**
   * Optional text shown inside the overlay when the image is loading.
   * Leave undefined for a pure gradient shimmer (most cards don't need
   * a label). Keep it short — "Loading…", "Generating…", etc.
   */
  loadingLabel?: string;
  /**
   * Called once after a successful decode. Parent can use this to hide
   * its own placeholder UI when the media is truly painted.
   */
  onLoaded?: () => void;
  /**
   * Called once after a decode failure. Parent can swap to a fallback
   * asset or render an error state.
   */
  onErrored?: () => void;
  /** Extra class applied to the wrapper div (the element that positions the overlay). */
  wrapperClassName?: string;
  /**
   * Force the overlay to render even if the image says it's loaded.
   * Useful for generate-in-progress cards where the *asset* hasn't been
   * produced yet (so `src` is null) but we still want the shimmer
   * affordance. When `src` is null/empty the shimmer always renders.
   */
  forceOverlay?: boolean;
  /**
   * Skip the in-viewport gate and load eagerly. Use for above-the-fold
   * surfaces where lazy loading would just add latency (project hero,
   * detail-pane preview when it's the active surface).
   */
  eager?: boolean;
  /**
   * Opt into the IndexedDB blob cache (lib/imageBlobCache). Use only
   * for small, frequently re-rendered assets — project covers and
   * thumbnails. Frame composites are too large (~18MB each) and
   * shouldn't be cached client-side.
   *
   * On cache hit the blob is rendered via URL.createObjectURL; the
   * blob URL is revoked on src change / unmount. On miss the fetch
   * is one extra round-trip (vs. letting <img> handle it directly)
   * but writes the result into the cache for next time.
   */
  useBlobCache?: boolean;
}

export function MediaImage({
  src,
  loadingLabel,
  onLoaded,
  onErrored,
  wrapperClassName,
  forceOverlay,
  eager = false,
  useBlobCache = false,
  className,
  alt = '',
  style,
  ...imgProps
}: MediaImageProps) {
  // Reset on src change so a regenerate / URL refresh re-shows the shimmer.
  const [state, setState] = useState<'loading' | 'loaded' | 'error'>(() =>
    src ? 'loading' : 'error',
  );
  const [prevSrc, setPrevSrc] = useState(src);
  const [wrapperRef, hasEnteredViewport] = useInViewport<HTMLDivElement>({ eager });
  // When useBlobCache is on, we serve from a blob URL minted off the
  // IndexedDB cache. blobSrc=null means we haven't resolved yet (or
  // the cache miss-write is still in flight) and the <img> falls back
  // to the original src so we never block on the cache.
  const [blobSrc, setBlobSrc] = useState<string | null>(null);

  // Render-time state adjustment: reset loading state when src changes.
  if (prevSrc !== src) {
    setPrevSrc(src);
    setState(src ? 'loading' : 'error');
    setBlobSrc(null);
  }

  // Hydrate from cache (or populate cache on miss) when blob caching
  // is opted in. Effect cleanup revokes the blob URL on unmount/src
  // change so we don't leak the in-memory blob.
  useEffect(() => {
    if (!useBlobCache || !src || !hasEnteredViewport) return;
    let cancelled = false;
    let issuedUrl: string | null = null;
    void loadImageBlobUrl(src).then((url) => {
      if (cancelled) {
        if (url) URL.revokeObjectURL(url);
        return;
      }
      if (url) {
        issuedUrl = url;
        setBlobSrc(url);
      }
    });
    return () => {
      cancelled = true;
      if (issuedUrl) URL.revokeObjectURL(issuedUrl);
    };
  }, [useBlobCache, src, hasEnteredViewport]);

  const effectiveSrc = useBlobCache ? blobSrc ?? src : src;

  const overlayVisible = forceOverlay || !src || !hasEnteredViewport || state === 'loading';

  const overlayClass = useMemo(() => {
    const base = 'media-image-overlay';
    if (state === 'error' && !forceOverlay) return `${base} is-error`;
    return `${base} is-loading`;
  }, [state, forceOverlay]);

  return (
    <div
      ref={wrapperRef}
      className={['media-image-wrapper', wrapperClassName].filter(Boolean).join(' ')}
      style={style}
    >
      {src && hasEnteredViewport ? (
        <img
          {...imgProps}
          src={effectiveSrc ?? src}
          alt={alt}
          className={['media-image', className].filter(Boolean).join(' ')}
          onLoad={() => {
            setState('loaded');
            onLoaded?.();
          }}
          onError={() => {
            setState('error');
            onErrored?.();
          }}
          data-load-state={state}
        />
      ) : null}
      {overlayVisible ? (
        <div className={overlayClass} aria-hidden="true">
          {loadingLabel ? <span className="media-image-overlay-label">{loadingLabel}</span> : null}
        </div>
      ) : null}
    </div>
  );
}

export default MediaImage;
