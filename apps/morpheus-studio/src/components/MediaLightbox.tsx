import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChevronLeft, ChevronRight, X } from 'lucide-react';
import { useOverlayLock } from '../hooks/useOverlayLock';
import { resolveLightboxMediaUrl } from '../services/api';

/**
 * Full-screen media viewer modal — used by Frames, Cast, Location,
 * and Props tabs.
 *
 * Behavior:
 *  - Click any image card → opens here at the right index
 *  - Chevron L/R buttons OR Arrow Left/Right keys OR swipe to navigate
 *  - Esc or backdrop click closes
 *  - The grid background stays visible behind the dim backdrop so the
 *    user remembers which view they came from.
 */

export interface LightboxItem {
  id: string;
  name: string;
  imageUrl?: string | null;
  /** Original API reference, never reconstructed from a transformed signed URL. */
  sourceImageUrl?: string | null;
  /** Optional subtitle line (e.g. "Cast — Mei (hair_untied)"). */
  subtitle?: string;
}

interface MediaLightboxProps {
  items: LightboxItem[];
  startIndex: number;
  isOpen: boolean;
  onClose(): void;
}

const SWIPE_THRESHOLD_PX = 50;

export function MediaLightbox({ items, startIndex, isOpen, onClose }: MediaLightboxProps) {
  useOverlayLock('media-lightbox', isOpen && items.length > 0);

  if (!isOpen || items.length === 0) return null;
  return createPortal(
    <MediaLightboxContent
      key={`${startIndex}:${items.map((item) => item.id).join('|')}`}
      items={items}
      startIndex={startIndex}
      onClose={onClose}
    />,
    document.body,
  );
}

function clampIndex(index: number, itemCount: number) {
  return Math.max(0, Math.min(index, itemCount - 1));
}

function MediaLightboxContent({ items, startIndex, onClose }: Omit<MediaLightboxProps, 'isOpen'>) {
  const [index, setIndex] = useState(() => clampIndex(startIndex, items.length));
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);

  const goPrev = useCallback(() => {
    setIndex((i) => (i <= 0 ? items.length - 1 : i - 1));
  }, [items.length]);

  const goNext = useCallback(() => {
    setIndex((i) => (i >= items.length - 1 ? 0 : i + 1));
  }, [items.length]);

  // Keyboard nav — arrow keys + Esc. Bound only while open so it
  // doesn't fight the rest of the studio's hotkeys.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        goPrev();
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        goNext();
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [goPrev, goNext, onClose]);

  const item = items[clampIndex(index, items.length)];
  const [resolvedSource, setResolvedSource] = useState<{ source: string; url: string } | null>(null);
  useEffect(() => {
    let active = true;
    const source = item.sourceImageUrl;
    if (source) {
      void resolveLightboxMediaUrl(source).then((url) => {
        if (active && url) setResolvedSource({ source, url });
      }).catch(() => {
        // Keep the available preview if its original cannot currently be signed.
      });
    }
    return () => { active = false; };
  }, [item.sourceImageUrl]);
  const viewerImageUrl = resolvedSource && resolvedSource.source === item.sourceImageUrl ? resolvedSource.url : item.imageUrl;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Media viewer — ${item.name}`}
      onClick={onClose}
      onTouchStart={(e) => {
        const t = e.touches[0];
        touchStartRef.current = { x: t.clientX, y: t.clientY };
      }}
      onTouchEnd={(e) => {
        const start = touchStartRef.current;
        touchStartRef.current = null;
        if (!start) return;
        const t = e.changedTouches[0];
        const dx = t.clientX - start.x;
        const dy = t.clientY - start.y;
        // Horizontal swipe wins only when it dominates vertical motion.
        if (Math.abs(dx) > SWIPE_THRESHOLD_PX && Math.abs(dx) > Math.abs(dy)) {
          if (dx > 0) {
            goPrev();
          } else {
            goNext();
          }
        }
      }}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9000,
        background: 'rgba(0, 0, 0, 0.85)',
        backdropFilter: 'blur(2px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {/* Close (X) — top-right */}
      <button
        type="button"
        aria-label="Close media viewer"
        onClick={(e) => {
          e.stopPropagation();
          onClose();
        }}
        style={{
          position: 'absolute',
          top: 16,
          right: 16,
          width: 40,
          height: 40,
          borderRadius: 20,
          border: 'none',
          background: 'rgba(255,255,255,0.08)',
          color: '#fff',
          cursor: 'pointer',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <X size={18} />
      </button>

      {/* Prev chevron */}
      {items.length > 1 ? (
        <button
          type="button"
          aria-label="Previous"
          onClick={(e) => {
            e.stopPropagation();
            goPrev();
          }}
          style={{
            position: 'absolute',
            left: 16,
            top: '50%',
            transform: 'translateY(-50%)',
            width: 48,
            height: 48,
            borderRadius: 24,
            border: 'none',
            background: 'rgba(255,255,255,0.1)',
            color: '#fff',
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <ChevronLeft size={24} />
        </button>
      ) : null}

      {/* Image area — clicks here don't propagate to the backdrop close */}
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          maxWidth: '92vw',
          maxHeight: '88vh',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 12,
        }}
      >
        {viewerImageUrl ? (
          <img
            src={viewerImageUrl}
            alt={item.name}
            draggable={false}
            style={{
              maxWidth: '92vw',
              maxHeight: '78vh',
              objectFit: 'contain',
              borderRadius: 4,
              boxShadow: '0 12px 36px rgba(0,0,0,0.6)',
            }}
          />
        ) : (
          <div
            style={{
              width: '60vw',
              height: '40vh',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'rgba(255,255,255,0.45)',
              fontSize: 14,
              border: '1px dashed rgba(255,255,255,0.15)',
              borderRadius: 6,
            }}
          >
            No image yet
          </div>
        )}
        <div
          style={{
            color: 'rgba(255,255,255,0.85)',
            fontSize: 13,
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            gap: 2,
          }}
        >
          <strong style={{ fontSize: 14, fontWeight: 600 }}>{item.name}</strong>
          {item.subtitle ? <span style={{ opacity: 0.65 }}>{item.subtitle}</span> : null}
          <span style={{ opacity: 0.55, fontSize: 11, marginTop: 4 }}>
            {index + 1} of {items.length} · ← / → to navigate · Esc to close
          </span>
        </div>
      </div>

      {/* Next chevron */}
      {items.length > 1 ? (
        <button
          type="button"
          aria-label="Next"
          onClick={(e) => {
            e.stopPropagation();
            goNext();
          }}
          style={{
            position: 'absolute',
            right: 16,
            top: '50%',
            transform: 'translateY(-50%)',
            width: 48,
            height: 48,
            borderRadius: 24,
            border: 'none',
            background: 'rgba(255,255,255,0.1)',
            color: '#fff',
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <ChevronRight size={24} />
        </button>
      ) : null}
    </div>
  );
}
