import { useEffect, useState } from 'react';

// requestAnimationFrame-driven clock in seconds. Pauses when `running` is
// false while keeping the subscription stable for pause/resume toggles.
export function useTime(running = true) {
  const [t, setT] = useState(0);
  useEffect(() => {
    let raf = 0;
    let last = performance.now();
    const loop = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      if (running) {
        setT((p) => p + dt);
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [running]);
  return t;
}
