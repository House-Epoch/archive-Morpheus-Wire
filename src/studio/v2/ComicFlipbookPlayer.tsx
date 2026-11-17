import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';

export type ComicBalloonPatchItem = {
  contract: 'media.comic_balloon_patch/1';
  patch_id: string;
  projectId: string;
  outputWorkspaceId: string;
  page_shot_id: string;
  patch_mode?: 'native_preserved' | 'graphical_override' | 'text_edit' | 'new_balloon';
  balloon_bbox: {
    x: number;
    y: number;
    width: number;
    height: number;
    unit?: 'px' | 'normalized';
  };
  infill_mode: 'clean_infill' | 'solid_white' | 'sampled_background' | 'patch_mask' | 'none';
  normalized_text: string;
  font_spec: {
    family: string;
    size_px: number;
    weight?: string | number;
    style?: 'normal' | 'italic';
    align?: 'left' | 'center' | 'right';
    color: string;
    letter_spacing?: number;
    line_height?: number;
  };
  contrast_ok: boolean;
  balloon_type?: 'speech' | 'thought' | 'caption' | 'sfx';
  reading_order?: number;
  speaker_entity_id?: string | null;
};

export type FlipbookAudioSegment = {
  segment_id: string;
  start_seconds: number;
  end_seconds: number;
  speaker_entity_id?: string | null;
  speaker_label?: string;
  audio_asset_id: string;
  audio_url?: string | null;
  text?: string;
};

export type FlipbookPage = {
  page_shot_id: string;
  page_number: number;
  tp_span: [string, string];
  duration_seconds: number;
  clean_art_asset_id: string;
  composited_asset_id: string;
  image_url?: string | null;
  audio_anchor_asset_id?: string | null;
  audio_segments: FlipbookAudioSegment[];
};

export type ComicFlipbookData = {
  contract: 'media.comic_flipbook/1';
  flipbook_id: string;
  projectId: string;
  outputWorkspaceId: string;
  presentation_plan_revision: number;
  timeAnchorMode: 'opus_context' | 'audio_first_tts' | 'supplied_audio';
  aspect_ratio: '2:3';
  total_duration_seconds: number;
  pages: FlipbookPage[];
  export_formats: Array<'mp4' | 'interactive_flipbook'>;
  output_asset_id?: string | null;
  mp4_url?: string | null;
};

type Props = {
  projectId: string;
  outputWorkspaceId: string;
  flipbook: ComicFlipbookData | null;
  balloonPatches: ComicBalloonPatchItem[];
  onSaveBalloonPatch?: (patch: ComicBalloonPatchItem) => void | Promise<void>;
  onExportMp4?: () => void | Promise<void>;
};

const INFILL_MODES: ComicBalloonPatchItem['infill_mode'][] = [
  'clean_infill',
  'solid_white',
  'sampled_background',
  'patch_mask',
  'none',
];

const BALLOON_TYPES: NonNullable<ComicBalloonPatchItem['balloon_type']>[] = [
  'speech',
  'thought',
  'caption',
  'sfx',
];

/**
 * Interactive Animated Voiced Comic Flipbook player (`media.comic_flipbook/1`)
 * paired with Graphical Comic Correction balloon overlay editor (`media.comic_balloon_patch/1`).
 * Edits dialogue balloons cleanly in place without regenerating artwork.
 */
export function ComicFlipbookPlayer({
  projectId,
  outputWorkspaceId,
  flipbook,
  balloonPatches,
  onSaveBalloonPatch,
  onExportMp4,
}: Props) {
  const pages = useMemo(
    () => (flipbook?.pages ?? []).slice().sort((a, b) => a.page_number - b.page_number),
    [flipbook],
  );
  const [pageIdx, setPageIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [elapsedInPage, setElapsedInPage] = useState(0);
  const [editingPatchId, setEditingPatchId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState('');
  const [draftInfill, setDraftInfill] = useState<ComicBalloonPatchItem['infill_mode']>('clean_infill');
  const [draftType, setDraftType] = useState<NonNullable<ComicBalloonPatchItem['balloon_type']>>('speech');
  const [draftFontSize, setDraftFontSize] = useState(14);
  const [savingPatch, setSavingPatch] = useState(false);
  const [patchError, setPatchError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    setPageIdx((i) => (pages.length ? Math.min(i, pages.length - 1) : 0));
    setElapsedInPage(0);
    setPlaying(false);
  }, [flipbook?.flipbook_id, pages.length]);

  const currentPage = pages[pageIdx] ?? null;

  const pagePatches = useMemo(
    () =>
      currentPage
        ? balloonPatches
            .filter((p) => p.page_shot_id === currentPage.page_shot_id)
            .sort((a, b) => (a.reading_order ?? 0) - (b.reading_order ?? 0))
        : [],
    [balloonPatches, currentPage],
  );

  const activeSegment = useMemo(() => {
    if (!currentPage) return null;
    return (
      currentPage.audio_segments.find(
        (seg) => elapsedInPage >= seg.start_seconds && elapsedInPage < seg.end_seconds,
      ) ?? currentPage.audio_segments[0] ?? null
    );
  }, [currentPage, elapsedInPage]);

  // Synchronized page playback clock: advances through spoken segments and transitions page-by-page.
  useEffect(() => {
    if (!playing || !currentPage) return;
    const stepMs = 100;
    const timer = window.setInterval(() => {
      setElapsedInPage((prev) => {
        const next = Number((prev + stepMs / 1000).toFixed(2));
        if (next >= currentPage.duration_seconds) {
          if (pageIdx < pages.length - 1) {
            setPageIdx((p) => p + 1);
            return 0;
          }
          setPlaying(false);
          return currentPage.duration_seconds;
        }
        return next;
      });
    }, stepMs);
    return () => window.clearInterval(timer);
  }, [playing, currentPage, pageIdx, pages.length]);

  // Sync HTMLAudioElement when active segment has an audio URL.
  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    const url = activeSegment?.audio_url;
    if (!url) {
      el.pause();
      return;
    }
    if (el.getAttribute('src') !== url) {
      el.setAttribute('src', url);
      el.load();
    }
    if (playing) {
      el.play().catch(() => undefined);
    } else {
      el.pause();
    }
  }, [activeSegment?.audio_url, playing]);

  const selectPatchToEdit = (patch: ComicBalloonPatchItem) => {
    setEditingPatchId(patch.patch_id);
    setDraftText(patch.normalized_text);
    setDraftInfill(patch.infill_mode);
    setDraftType(patch.balloon_type ?? 'speech');
    setDraftFontSize(patch.font_spec.size_px);
    setPatchError(null);
  };

  const addNewBalloon = () => {
    if (!currentPage) return;
    const newId = `patch_${currentPage.page_shot_id}_${Date.now()}`;
    const created: ComicBalloonPatchItem = {
      contract: 'media.comic_balloon_patch/1',
      patch_id: newId,
      projectId,
      outputWorkspaceId,
      page_shot_id: currentPage.page_shot_id,
      patch_mode: 'new_balloon',
      balloon_bbox: { x: 0.1, y: 0.08, width: 0.45, height: 0.14, unit: 'normalized' },
      infill_mode: 'clean_infill',
      normalized_text: '',
      font_spec: { family: 'Segoe UI Variable Display, Segoe UI, system-ui, sans-serif', size_px: 14, color: '#111111', align: 'center' },
      contrast_ok: true,
      balloon_type: 'speech',
      reading_order: pagePatches.length + 1,
    };
    selectPatchToEdit(created);
  };

  const saveBalloon = async (e: FormEvent) => {
    e.preventDefault();
    if (!currentPage || !editingPatchId || !onSaveBalloonPatch) return;
    const existing = pagePatches.find((p) => p.patch_id === editingPatchId);
    const updated: ComicBalloonPatchItem = existing
      ? {
          ...existing,
          patch_mode: existing.patch_mode === 'new_balloon' ? 'new_balloon' : 'text_edit',
          normalized_text: draftText,
          infill_mode: draftInfill,
          balloon_type: draftType,
          font_spec: {
            ...existing.font_spec,
            size_px: Math.max(8, Number(draftFontSize) || 14),
          },
        }
      : {
          contract: 'media.comic_balloon_patch/1',
          patch_id: editingPatchId,
          projectId,
          outputWorkspaceId,
          page_shot_id: currentPage.page_shot_id,
          patch_mode: 'new_balloon',
          balloon_bbox: { x: 0.1, y: 0.08, width: 0.45, height: 0.14, unit: 'normalized' },
          infill_mode: draftInfill,
          normalized_text: draftText,
          font_spec: { family: 'Segoe UI Variable Display, Segoe UI, system-ui, sans-serif', size_px: Math.max(8, Number(draftFontSize) || 14), color: '#111111', align: 'center' },
          contrast_ok: true,
          balloon_type: draftType,
          reading_order: pagePatches.length + 1,
        };

    setSavingPatch(true);
    setPatchError(null);
    try {
      await onSaveBalloonPatch(updated);
      setEditingPatchId(null);
    } catch (err) {
      setPatchError(err instanceof Error ? err.message : 'Failed to save balloon patch.');
    } finally {
      setSavingPatch(false);
    }
  };

  if (!flipbook || !pages.length || !currentPage) {
    return (
      <section className="st-approve" data-testid="flipbook-player">
        <strong>Animated Voiced Comic Flipbook</strong>
        <p className="splash-hint">No flipbook pages</p>
      </section>
    );
  }

  return (
    <section
      className="st-approve"
      aria-label="Animated Voiced Comic Flipbook Player"
      data-testid="flipbook-player"
      style={{ display: 'grid', gap: 12, padding: 12, borderRadius: 10 }}
    >
      <div className="st-card-head" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <div>
          <strong>Animated Voiced Comic Flipbook</strong>
          <div style={{ fontSize: 12, opacity: 0.8 }}>
            Page {pageIdx + 1} of {pages.length} · Anchor: {flipbook.timeAnchorMode} · Total {flipbook.total_duration_seconds}s
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            className="cc-btn-quiet"
            data-testid="flipbook-add-balloon"
            disabled={!onSaveBalloonPatch}
            onClick={addNewBalloon}
          >
            + Add balloon overlay
          </button>
          {onExportMp4 ? (
            <button
              type="button"
              className="splash-button"
              data-testid="flipbook-export-mp4"
              onClick={() => void onExportMp4()}
            >
              Export MP4
            </button>
          ) : null}
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 16, alignItems: 'start' }}>
        <div
          data-testid="flipbook-stage"
          style={{
            position: 'relative',
            aspectRatio: '2 / 3',
            width: '100%',
            background: '#0b1020',
            borderRadius: 8,
            overflow: 'hidden',
            border: '1px solid rgba(255,255,255,0.12)',
          }}
        >
          {currentPage.image_url ? (
            <img
              src={currentPage.image_url}
              alt={`Flipbook page ${currentPage.page_number}`}
              style={{ width: '100%', height: '100%', objectFit: 'contain', display: 'block' }}
            />
          ) : (
            <div style={{ display: 'grid', placeItems: 'center', height: '100%', fontSize: 13, opacity: 0.75 }}>
              Page {currentPage.page_number} ({currentPage.page_shot_id})
            </div>
          )}

          {pagePatches.map((patch) => {
            const norm = patch.balloon_bbox.unit !== 'px';
            const style = norm
              ? {
                  left: `${patch.balloon_bbox.x * 100}%`,
                  top: `${patch.balloon_bbox.y * 100}%`,
                  width: `${patch.balloon_bbox.width * 100}%`,
                  height: `${patch.balloon_bbox.height * 100}%`,
                }
              : {
                  left: patch.balloon_bbox.x,
                  top: patch.balloon_bbox.y,
                  width: patch.balloon_bbox.width,
                  height: patch.balloon_bbox.height,
                };
            return (
              <button
                key={patch.patch_id}
                type="button"
                data-testid={`balloon-overlay-${patch.patch_id}`}
                aria-label={`Edit balloon: ${patch.normalized_text}`}
                onClick={() => selectPatchToEdit(patch)}
                style={{
                  position: 'absolute',
                  ...style,
                  background: patch.infill_mode === 'none' ? 'transparent' : '#ffffff',
                  color: patch.font_spec.color || '#111111',
                  fontFamily: patch.font_spec.family,
                  fontSize: Math.max(10, patch.font_spec.size_px * 0.75),
                  border: editingPatchId === patch.patch_id ? '2px solid #5cc8ff' : '1px solid rgba(17,17,17,0.35)',
                  borderRadius: patch.balloon_type === 'caption' ? 3 : 12,
                  padding: '2px 6px',
                  cursor: 'pointer',
                  overflow: 'hidden',
                  textAlign: patch.font_spec.align ?? 'center',
                }}
              >
                {patch.normalized_text}
              </button>
            );
          })}
        </div>

        <div style={{ display: 'grid', gap: 10 }}>
          <audio ref={audioRef} hidden aria-hidden="true" />
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="cc-btn-quiet"
              disabled={pageIdx === 0}
              data-testid="flipbook-prev"
              onClick={() => { setPageIdx((i) => Math.max(0, i - 1)); setElapsedInPage(0); }}
            >
              Prev page
            </button>
            <button
              type="button"
              className="splash-button"
              data-testid="flipbook-play-toggle"
              onClick={() => setPlaying((p) => !p)}
            >
              {playing ? 'Pause' : 'Play voiced'}
            </button>
            <button
              type="button"
              className="cc-btn-quiet"
              disabled={pageIdx >= pages.length - 1}
              data-testid="flipbook-next"
              onClick={() => { setPageIdx((i) => Math.min(pages.length - 1, i + 1)); setElapsedInPage(0); }}
            >
              Next page
            </button>
            <span style={{ fontSize: 12 }} data-testid="flipbook-clock">
              {elapsedInPage.toFixed(1)}s / {currentPage.duration_seconds}s
            </span>
          </div>

          <div data-testid="flipbook-caption" style={{ padding: 10, borderRadius: 8, background: 'rgba(255,255,255,0.05)' }}>
            <div style={{ fontSize: 11, opacity: 0.75 }}>Active dialogue cue</div>
            {activeSegment ? (
              <p style={{ margin: '4px 0 0' }}>
                <strong>{activeSegment.speaker_label ?? activeSegment.speaker_entity_id ?? 'Speaker'}:</strong>{' '}
                {activeSegment.text || '(audio cue)'}
              </p>
            ) : (
              <p className="splash-hint" style={{ margin: '4px 0 0' }}>No spoken cue</p>
            )}
          </div>

          {flipbook.mp4_url ? (
            <div data-testid="flipbook-mp4-container" style={{ display: 'grid', gap: 6 }}>
              <strong style={{ fontSize: 12, color: '#b5f1d1' }}>Voiced Flipbook MP4</strong>
              <video
                controls
                preload="metadata"
                src={flipbook.mp4_url}
                data-testid="flipbook-mp4-video"
                style={{ width: '100%', maxWidth: 320, height: 'auto', borderRadius: 8, background: '#05070b' }}
              />
            </div>
          ) : null}

          {editingPatchId ? (
            <form
              onSubmit={(e) => void saveBalloon(e)}
              data-testid="balloon-editor-form"
              style={{ display: 'grid', gap: 8, padding: 10, borderRadius: 8, border: '1px solid rgba(92,200,255,0.35)' }}
            >
              <strong>Graphical Comic Correction</strong>
              <label style={{ display: 'grid', gap: 4 }}>
                <span>Balloon text</span>
                <textarea
                  rows={2}
                  required
                  value={draftText}
                  data-testid="balloon-text-input"
                  onChange={(e) => setDraftText(e.target.value)}
                />
              </label>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <label style={{ fontSize: 12 }}>
                  <span>Infill: </span>
                  <select
                    value={draftInfill}
                    data-testid="balloon-infill-select"
                    onChange={(e) => setDraftInfill(e.target.value as ComicBalloonPatchItem['infill_mode'])}
                  >
                    {INFILL_MODES.map((m) => (
                      <option key={m} value={m}>{m}</option>
                    ))}
                  </select>
                </label>
                <label style={{ fontSize: 12 }}>
                  <span>Type: </span>
                  <select
                    value={draftType}
                    data-testid="balloon-type-select"
                    onChange={(e) => setDraftType(e.target.value as NonNullable<ComicBalloonPatchItem['balloon_type']>)}
                  >
                    {BALLOON_TYPES.map((t) => (
                      <option key={t} value={t}>{t}</option>
                    ))}
                  </select>
                </label>
                <label style={{ fontSize: 12 }}>
                  <span>Font px: </span>
                  <input
                    type="number"
                    min={8}
                    max={72}
                    value={draftFontSize}
                    data-testid="balloon-font-size"
                    style={{ width: 64 }}
                    onChange={(e) => setDraftFontSize(Number(e.target.value))}
                  />
                </label>
              </div>
              {patchError ? <p className="splash-error" role="alert">{patchError}</p> : null}
              <div style={{ display: 'flex', gap: 8 }}>
                <button type="submit" className="splash-button" disabled={savingPatch || !onSaveBalloonPatch} data-testid="balloon-save-btn">
                  {savingPatch ? 'Applying…' : 'Save text overlay'}
                </button>
                <button type="button" className="cc-btn-quiet" onClick={() => setEditingPatchId(null)}>
                  Cancel
                </button>
              </div>
            </form>
          ) : null}
        </div>
      </div>
    </section>
  );
}
