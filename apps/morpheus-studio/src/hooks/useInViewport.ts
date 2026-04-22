import { useEffect, useRef, useState } from 'react';

/**
 * Track whether a DOM node has ever entered the viewport.
 *
 * Returns a `[ref, hasEntered]` tuple. Attach the ref to a wrapper
 * element. `hasEntered` flips to true once the node intersects the
 * viewport (with the configured root margin) and stays true for the
 * rest of the component's lifetime — i.e. it's a one-shot signal
 * suitable for "kick off the lazy work" rather than a continuous
 * "is currently visible" check.
 *
 * CONCURRENCY_ROADMAP C3 — used by `<MediaImage>` to defer signed-URL
 * fetches and `<img src>` set until the card is actually about to be
 * drawn. Without this, opening a workspace with 26 timeline frames
 * fires 26 signed-URL endpoint calls + 26 CDN image fetches up
 * front; the user sees the first three frames lay in instantly while
 * everything offscreen is still chewing through the queue.
 */
export interface UseInViewportOptions {
  /**
   * IntersectionObserver rootMargin. Default `200px` so we start the
   * fetch ~200px before the element enters the viewport, giving the
   * network round-trip time to land before scroll catches up.
   */
  rootMargin?: string;
  /**
   * If true, the hook resolves immediately on mount and skips the
   * IntersectionObserver entirely. Useful for above-the-fold images
   * where lazy loading would just add latency. Default false.
   */
  eager?: boolean;
}

export function useInViewport<T extends Element = HTMLDivElement>(
  options: UseInViewportOptions = {},
): [React.MutableRefObject<T | null>, boolean] {
  const { rootMargin = '200px', eager = false } = options;
  const ref = useRef<T | null>(null);
  const [hasEntered, setHasEntered] = useState<boolean>(eager);

  useEffect(() => {
    if (hasEntered) return;
    if (typeof window === 'undefined' || typeof IntersectionObserver === 'undefined') {
      // Fallback: no IntersectionObserver (extremely old browsers,
      // SSR snapshots) — just resolve eagerly so content renders.
      setHasEntered(true);
      return;
    }
    const node = ref.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setHasEntered(true);
            observer.disconnect();
            break;
          }
        }
      },
      { rootMargin },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasEntered, rootMargin]);

  return [ref, hasEntered];
}

export default useInViewport;
