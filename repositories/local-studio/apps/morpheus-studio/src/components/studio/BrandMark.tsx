import { useId } from 'react';

/** The static 2D Morpheus mark (single-line loop), for avatars and small sizes. */
export function BrandMark({ size = 24, strokeWidth = 150 }: { size?: number; strokeWidth?: number }) {
  const id = `mw-mark-${useId().replace(/:/g, '')}`;
  return (
    <svg width={size} height={size} viewBox="0 0 2048 2048" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id={id} x1="180" y1="1024" x2="1860" y2="1024" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#9B5CFF" />
          <stop offset="0.45" stopColor="#9FB0FF" />
          <stop offset="1" stopColor="#66E8FF" />
        </linearGradient>
      </defs>
      <path
        d="M 756 842 C 640 640 520 410 390 382 C 250 352 222 700 222 1025 C 222 1465 248 1760 318 1820 C 420 1625 590 1080 756 842 C 850 645 930 548 1024 548 C 1118 548 1200 645 1286 842 C 1448 615 1575 400 1686 382 C 1830 358 1814 700 1814 1025 C 1814 1460 1787 1760 1734 1820 C 1610 1625 1468 1080 1286 842 C 1192 1012 1116 1068 1024 1068 C 928 1068 850 1014 756 842 Z"
        stroke={`url(#${id})`}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
