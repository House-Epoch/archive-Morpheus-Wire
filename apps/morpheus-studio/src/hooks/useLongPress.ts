import { useCallback, useEffect, useRef, useState } from 'react';

interface UseLongPressOptions {
  onLongPress: () => void;
  onClick?: () => void;
  ms?: number;
}

// Touch browsers dispatch compatibility mouse events after touchend. Ignore
// only that short window; a later real mouse press must remain usable.
const COMPATIBILITY_MOUSE_WINDOW_MS = 800;

export function useLongPress({ onLongPress, onClick, ms = 500 }: UseLongPressOptions) {
  const [isPressing, setIsPressing] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const isLongPressRef = useRef(false);
  const activeRef = useRef(false);
  const ignoreMouseUntilRef = useRef(0);

  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);

  const start = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    activeRef.current = true;
    isLongPressRef.current = false;
    setIsPressing(true);
    timerRef.current = setTimeout(() => {
      isLongPressRef.current = true;
      onLongPress();
      setIsPressing(false);
    }, ms);
  }, [onLongPress, ms]);

  const stop = useCallback(() => {
    if (!activeRef.current) return;
    activeRef.current = false;
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setIsPressing(false);
    if (!isLongPressRef.current && onClick) {
      onClick();
    }
  }, [onClick]);

  const cancel = useCallback(() => {
    activeRef.current = false;
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setIsPressing(false);
  }, []);

  return {
    handlers: {
      onMouseDown: () => { if (Date.now() >= ignoreMouseUntilRef.current) start(); },
      onMouseUp: () => { if (Date.now() >= ignoreMouseUntilRef.current) stop(); },
      onMouseLeave: cancel,
      onTouchStart: () => {
        ignoreMouseUntilRef.current = Date.now() + COMPATIBILITY_MOUSE_WINDOW_MS;
        start();
      },
      onTouchEnd: () => {
        ignoreMouseUntilRef.current = Date.now() + COMPATIBILITY_MOUSE_WINDOW_MS;
        stop();
      },
      onTouchMove: () => {
        ignoreMouseUntilRef.current = Date.now() + COMPATIBILITY_MOUSE_WINDOW_MS;
        cancel();
      },
      onTouchCancel: () => {
        ignoreMouseUntilRef.current = Date.now() + COMPATIBILITY_MOUSE_WINDOW_MS;
        cancel();
      },
    },
    isPressing,
  };
}
