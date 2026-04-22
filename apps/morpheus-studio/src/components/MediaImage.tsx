import { useEffect, useMemo, useRef, useState, type ImgHTMLAttributes } from 'react';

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
}

export function MediaImage({
  src,
  loadingLabel,
  onLoaded,
  onErrored,
  wrapperClassName,
  forceOverlay,
  className,
  alt = '',
  style,
  ...imgProps
}: MediaImageProps) {
  // Reset on src change so a regenerate / URL refresh re-shows the shimmer.
  const [state, setState] = useState<'loading' | 'loaded' | 'error'>(() =>
    src ? 'loading' : 'error',
  );
  const lastSrcRef = useRef<string | null | undefined>(src);

  useEffect(() => {
    if (lastSrcRef.current === src) return;
    lastSrcRef.current = src;
    setState(src ? 'loading' : 'error');
  }, [src]);

  const overlayVisible = forceOverlay || !src || state === 'loading';

  const overlayClass = useMemo(() => {
    const base = 'media-image-overlay';
    if (state === 'error' && !forceOverlay) return `${base} is-error`;
    return `${base} is-loading`;
  }, [state, forceOverlay]);

  return (
    <div
      className={['media-image-wrapper', wrapperClassName].filter(Boolean).join(' ')}
      style={style}
    >
      {src ? (
        <img
          {...imgProps}
          src={src}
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
