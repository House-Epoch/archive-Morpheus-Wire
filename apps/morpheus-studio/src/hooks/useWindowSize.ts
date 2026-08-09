import { useState, useEffect } from 'react';

interface WindowSize {
  width: number;
  height: number;
  isMobile: boolean;
  isTablet: boolean;
  isDesktop: boolean;
}

/** One place that turns a width into the three flags, used by the initial
 *  state and by every measurement after it. */
function classify(width: number, height: number): WindowSize {
  return {
    width,
    height,
    isMobile: width < 768,
    isTablet: width >= 768 && width < 1024,
    isDesktop: width >= 1024,
  };
}

function readWindowSize(): WindowSize {
  if (typeof window === 'undefined') return classify(1200, 800);
  return classify(window.innerWidth, window.innerHeight);
}

export function useWindowSize(): WindowSize {
  // The seed used to take the real innerWidth/innerHeight but hard-code
  // isMobile:false / isDesktop:true. The mount-time measure() below then
  // short-circuited on `prev.width === width` — the dimensions already
  // matched — so the flags were never corrected and a phone rendered the
  // DESKTOP studio: a two-pane grid crushed into 390px, with the mobile
  // layout only appearing if the window was resized after load, which on a
  // phone never happens. Seeding through the same classifier as measure()
  // means the very first render is already right.
  const [windowSize, setWindowSize] = useState<WindowSize>(readWindowSize);

  useEffect(() => {
    let frame: number | null = null;

    function measure() {
      frame = null;
      const width = window.innerWidth;
      const height = window.innerHeight;

      // Skip identical updates so consumers (ProjectWorkspace, TimelineBar)
      // don't re-render for resize events that changed nothing.
      setWindowSize((prev) =>
        prev.width === width && prev.height === height ? prev : classify(width, height),
      );
    }

    function handleResize() {
      // Coalesce the resize stream (dozens of events/sec during a drag)
      // into one setState per animation frame.
      if (frame !== null) return;
      frame = window.requestAnimationFrame(measure);
    }

    measure();
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (frame !== null) window.cancelAnimationFrame(frame);
    };
  }, []);

  return windowSize;
}

// Modal constraints based on viewport
export function getModalConstraints(windowHeight: number) {
  const maxHeight = Math.min(windowHeight * 0.9, 700);
  const contentMaxHeight = maxHeight - 140; // Account for header/footer
  
  return {
    maxHeight,
    contentMaxHeight,
    padding: windowHeight < 600 ? '16px' : '24px',
  };
}

// Responsive grid columns based on width
export function getGridColumns(width: number): number {
  if (width < 480) return 1;
  if (width < 768) return 2;
  if (width < 1200) return 3;
  return 4;
}
