// EditMediaModal — prompt + selectable reference images for single-frame
// edit/regenerate operations. The active reference panel is the payload sent
// to the media-tools bridge.

import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, ChevronRight, Loader2, Plus, Upload, X } from 'lucide-react';

import {
  editFrame,
  listEditPresets,
  listFrameReferenceAssets,
  regenerateFrame,
  uploadFrameReferenceAsset,
  type EditPreset,
  type FrameReferenceAsset,
  type FrameMutationResult,
} from '../services/mediaTools';
import {
  DEFAULT_EXPANDED_REFERENCE_CATEGORIES,
  groupedReferenceAssets,
  REFERENCE_LIBRARY_CATEGORIES,
  type ReferenceLibraryCategory,
} from './referenceAssetFilters';
import { useOverlayLock } from '../hooks/useOverlayLock';

type EditMediaMode = 'edit' | 'regenerate';


interface Props {
  projectId: string;
  frameId: string;
  thumbnailUrl: string | null;
  mode?: EditMediaMode;
  initialPrompt?: string;
  onSuccess: (result: FrameMutationResult) => void;
  onClose: () => void;
}

const DRAG_MIME = 'application/x-morpheus-reference-asset';

function assetKey(asset: FrameReferenceAsset): string {
  return asset.id || asset.rel_path;
}

function mergeReferenceAssets(items: FrameReferenceAsset[]): FrameReferenceAsset[] {
  const seen = new Set<string>();
  const merged: FrameReferenceAsset[] = [];
  for (const item of items) {
    const key = assetKey(item);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    merged.push(item);
  }
  return merged;
}

interface PresetChip {
  key: string;
  label: string;
  prompt: string;
}

// Chips are prompt prefills only — free text stays the primary input and the
// editFrame bridge contract is unchanged.
function presetChips(presets: EditPreset[]): PresetChip[] {
  const chips: PresetChip[] = [];
  for (const preset of presets) {
    if (preset.preset_id === 'replace_entity') {
      for (const candidate of preset.prompt_candidates) {
        if (!candidate.prompt) continue;
        chips.push({
          key: `${preset.preset_id}:${candidate.entity_id ?? candidate.entity_name ?? chips.length}`,
          label: `Replace ${candidate.entity_name ?? candidate.entity_id ?? 'entity'}`,
          prompt: candidate.prompt,
        });
      }
    } else if (preset.preset_id === 'edit_textual_difference') {
      chips.push({
        key: preset.preset_id,
        label: 'Describe a difference',
        prompt: preset.template,
      });
    } else if (preset.prompt_candidates.length > 0 && preset.prompt_candidates[0].prompt) {
      chips.push({
        key: preset.preset_id,
        label: preset.preset_id === 'reframe_outpaint' ? 'Extend borders' : preset.preset_id,
        prompt: preset.prompt_candidates[0].prompt,
      });
    }
  }
  return chips;
}


export function EditMediaModal({
  projectId,
  frameId,
  thumbnailUrl,
  mode = 'edit',
  initialPrompt = '',
  onSuccess,
  onClose,
}: Props) {
  useOverlayLock('edit-media', true);
  const [prompt, setPrompt] = useState(initialPrompt);
  const [assets, setAssets] = useState<FrameReferenceAsset[]>([]);
  const [activeIds, setActiveIds] = useState<string[]>([]);
  const [expandedCategories, setExpandedCategories] = useState<Set<ReferenceLibraryCategory>>(
    () => new Set(DEFAULT_EXPANDED_REFERENCE_CATEGORIES),
  );
  const [busy, setBusy] = useState(false);
  const [referencesBusy, setReferencesBusy] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [presets, setPresets] = useState<EditPreset[]>([]);
  const [error, setError] = useState<string | null>(null);
  const ta = useRef<HTMLTextAreaElement | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    // Focus textarea on open. Defer one tick to avoid the click that opened
    // the modal stealing focus back.
    const t = window.setTimeout(() => ta.current?.focus(), 0);
    return () => window.clearTimeout(t);
  }, []);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [busy, onClose]);

  useEffect(() => {
    setPrompt(initialPrompt);
  }, [frameId, initialPrompt]);

  useEffect(() => {
    let cancelled = false;
    setReferencesBusy(true);
    setError(null);
    void (async () => {
      try {
        const payload = await listFrameReferenceAssets(projectId, frameId);
        if (cancelled) return;
        const merged = mergeReferenceAssets([...payload.active, ...payload.available]);
        const nextActive = (payload.active.length > 0 ? payload.active : payload.available.filter((asset) => asset.active))
          .map(assetKey)
          .filter(Boolean);
        setAssets(merged);
        setActiveIds(Array.from(new Set(nextActive)));
      } catch (err) {
        if (!cancelled) {
          setError(`Reference load failed: ${err instanceof Error ? err.message : String(err)}`);
          setAssets([]);
          setActiveIds([]);
        }
      } finally {
        if (!cancelled) setReferencesBusy(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, frameId]);

  useEffect(() => {
    if (mode !== 'edit') {
      setPresets([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const payload = await listEditPresets(projectId, frameId);
        if (!cancelled) setPresets(payload.presets ?? []);
      } catch {
        // Preset chips are an enhancement; the modal works without them.
        if (!cancelled) setPresets([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, frameId, mode]);

  const chips = useMemo(() => presetChips(presets), [presets]);

  const applyChip = useCallback((chip: PresetChip) => {
    setPrompt(chip.prompt);
    ta.current?.focus();
  }, []);

  const assetsById = useMemo(() => {
    const map = new Map<string, FrameReferenceAsset>();
    for (const asset of assets) {
      map.set(assetKey(asset), asset);
    }
    return map;
  }, [assets]);

  const activeAssets = useMemo(
    () => activeIds.map((id) => assetsById.get(id)).filter((asset): asset is FrameReferenceAsset => Boolean(asset)),
    [activeIds, assetsById],
  );

  const activeRelPaths = useMemo(
    () => activeAssets.map((asset) => asset.rel_path).filter(Boolean),
    [activeAssets],
  );

  const libraryAssetGroups = useMemo(
    () => groupedReferenceAssets(assets),
    [assets],
  );

  const toggleReferenceCategory = useCallback((category: ReferenceLibraryCategory) => {
    setExpandedCategories((current) => {
      const next = new Set(current);
      if (next.has(category)) {
        next.delete(category);
      } else {
        next.add(category);
      }
      return next;
    });
  }, []);

  const addActiveAsset = useCallback((id: string) => {
    if (!id || !assetsById.has(id)) return;
    setActiveIds((current) => (current.includes(id) ? current : [...current, id]));
  }, [assetsById]);

  const removeActiveAsset = useCallback((id: string) => {
    setActiveIds((current) => current.filter((item) => item !== id));
  }, []);

  const dragAssetId = useCallback((event: DragEvent<HTMLElement>) => {
    return event.dataTransfer.getData(DRAG_MIME) || event.dataTransfer.getData('text/plain');
  }, []);

  const handleDragStart = useCallback((id: string, event: DragEvent<HTMLElement>) => {
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData(DRAG_MIME, id);
    event.dataTransfer.setData('text/plain', id);
  }, []);

  const allowDrop = useCallback((event: DragEvent<HTMLElement>) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
  }, []);

  const dropIntoActive = useCallback((event: DragEvent<HTMLElement>) => {
    event.preventDefault();
    addActiveAsset(dragAssetId(event));
  }, [addActiveAsset, dragAssetId]);

  const dropIntoLibrary = useCallback((event: DragEvent<HTMLElement>) => {
    event.preventDefault();
    removeActiveAsset(dragAssetId(event));
  }, [dragAssetId, removeActiveAsset]);

  const handleUpload = useCallback(async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || busy || uploadBusy) return;
    setUploadBusy(true);
    setError(null);
    try {
      const result = await uploadFrameReferenceAsset(projectId, frameId, file);
      const uploaded = result.asset;
      const id = assetKey(uploaded);
      setAssets((current) => mergeReferenceAssets([uploaded, ...current]));
      setActiveIds((current) => (current.includes(id) ? current : [...current, id]));
    } catch (err) {
      setError(`Upload failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUploadBusy(false);
    }
  }, [busy, frameId, projectId, uploadBusy]);

  const apply = useCallback(async () => {
    const trimmed = prompt.trim();
    // Wait for the reference load: submitting before it resolves would send
    // an empty reference_rel_paths instead of the server's default active set.
    if (!trimmed || busy || referencesBusy) return;
    setBusy(true);
    setError(null);
    try {
      const result = mode === 'regenerate'
        ? await regenerateFrame(projectId, frameId, {
          prompt: trimmed,
          referenceRelPaths: activeRelPaths,
        })
        : await editFrame(projectId, frameId, trimmed, {
          referenceRelPaths: activeRelPaths,
        });
      onSuccess(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [activeRelPaths, projectId, frameId, prompt, busy, referencesBusy, mode, onSuccess]);

  const title = mode === 'regenerate' ? `Regenerate frame ${frameId}` : `Edit frame ${frameId}`;
  const promptPlaceholder = mode === 'regenerate'
    ? 'Describe the regenerated frame.'
    : "Describe the change. e.g. 'warmer light, tighten composition on the left third'";
  const submitLabel = mode === 'regenerate' ? 'Regenerate' : 'Apply';
  const busyLabel = mode === 'regenerate' ? 'Regenerating...' : 'Editing...';

  const renderAssetCard = (asset: FrameReferenceAsset, active: boolean) => {
    const id = assetKey(asset);
    return (
      <div
        key={id}
        className={`edit-media-reference-card${active ? ' is-active' : ''}`}
        draggable={!busy}
        onDragStart={(event) => handleDragStart(id, event)}
        data-testid={`edit-media-reference-card-${id}`}
      >
        {asset.image_url ? (
          <img
            src={asset.image_url}
            alt={asset.label}
            className="edit-media-reference-thumb"
            draggable={false}
            onError={(event) => {
              const img = event.currentTarget;
              if (asset.full_image_url && img.src !== asset.full_image_url) {
                img.src = asset.full_image_url;
                return;
              }
              if (asset.thumbnail_url && img.src !== asset.thumbnail_url) {
                img.src = asset.thumbnail_url;
              }
            }}
          />
        ) : (
          <div className="edit-media-reference-thumb edit-media-reference-thumb-empty" />
        )}
        <div className="edit-media-reference-meta">
          <span className="edit-media-reference-label" title={asset.label}>{asset.label}</span>
          <span className="edit-media-reference-kind">{asset.kind}</span>
        </div>
        {active ? (
          <button
            type="button"
            className="edit-media-reference-icon-button"
            onClick={() => removeActiveAsset(id)}
            disabled={busy}
            aria-label={`Remove ${asset.label}`}
          >
            <X size={14} />
          </button>
        ) : (
          <button
            type="button"
            className="edit-media-reference-icon-button"
            onClick={() => addActiveAsset(id)}
            disabled={busy}
            aria-label={`Use ${asset.label}`}
          >
            <Plus size={14} />
          </button>
        )}
      </div>
    );
  };

  const renderLibraryCategory = (category: { value: ReferenceLibraryCategory; label: string }) => {
    const categoryAssets = libraryAssetGroups[category.value] || [];
    if (categoryAssets.length === 0) return null;
    const expanded = expandedCategories.has(category.value);
    const categoryId = `edit-media-reference-tab-${category.value}`;
    return (
      <section
        key={category.value}
        className="edit-media-reference-category"
        data-testid={`edit-media-reference-section-${category.value}`}
      >
        <button
          type="button"
          id={categoryId}
          className="edit-media-reference-category-tab"
          onClick={() => toggleReferenceCategory(category.value)}
          aria-expanded={expanded}
          aria-controls={`${categoryId}-panel`}
          data-testid={categoryId}
        >
          {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          <span>{category.label}</span>
          <span className="edit-media-reference-category-count">{categoryAssets.length}</span>
        </button>
        {expanded ? (
          <div
            id={`${categoryId}-panel`}
            className="edit-media-reference-category-grid"
            aria-labelledby={categoryId}
          >
            {categoryAssets.map((asset) => renderAssetCard(asset, activeIds.includes(assetKey(asset))))}
          </div>
        ) : null}
      </section>
    );
  };

  const modal = (
    <div
      className="edit-media-modal-backdrop"
      data-testid="edit-media-modal"
      data-mode={mode}
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div className="edit-media-modal edit-media-reference-modal">
        <div className="edit-media-modal-header">
          <span className="edit-media-modal-title">{title}</span>
          <button
            type="button"
            className="edit-media-modal-close"
            onClick={onClose}
            disabled={busy}
            data-testid="edit-media-modal-close"
            aria-label="Close"
          >
            <X size={16} />
            <span>Close</span>
          </button>
        </div>
        <div className="edit-media-modal-body edit-media-reference-body">
          <section className="edit-media-reference-prompt-panel">
            {thumbnailUrl ? (
              <img
                src={thumbnailUrl}
                alt={`Frame ${frameId} preview`}
                className="edit-media-modal-thumbnail"
                data-testid="edit-media-modal-thumbnail"
              />
            ) : (
              <div className="edit-media-modal-thumbnail edit-media-modal-thumbnail-empty">
                no preview
              </div>
            )}
            {chips.length > 0 ? (
              <div className="edit-media-preset-chips" data-testid="edit-media-preset-chips">
                {chips.map((chip) => (
                  <button
                    key={chip.key}
                    type="button"
                    className="edit-media-preset-chip"
                    onClick={() => applyChip(chip)}
                    disabled={busy}
                    title={chip.prompt}
                    data-testid={`edit-media-preset-chip-${chip.key}`}
                  >
                    {chip.label}
                  </button>
                ))}
              </div>
            ) : null}
            <textarea
              ref={ta}
              className="edit-media-modal-prompt"
              data-testid="edit-media-modal-prompt"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder={promptPlaceholder}
              disabled={busy}
              rows={8}
            />
            {error ? (
              <div className="edit-media-modal-error" data-testid="edit-media-modal-error">
                {error}
              </div>
            ) : null}
          </section>
          <aside className="edit-media-reference-side-column">
            <section
              className="edit-media-reference-panel edit-media-reference-active-panel"
              onDragOver={allowDrop}
              onDrop={dropIntoActive}
              data-testid="edit-media-reference-active"
            >
              <div className="edit-media-reference-panel-header">
                <span>Active references</span>
                <span>{activeAssets.length}</span>
              </div>
              <div className="edit-media-reference-list">
                {referencesBusy ? (
                  <div className="edit-media-reference-empty">
                    <Loader2 size={16} className="edit-media-reference-spinner" />
                    Loading
                  </div>
                ) : activeAssets.length > 0 ? (
                  activeAssets.map((asset) => renderAssetCard(asset, true))
                ) : (
                  <div className="edit-media-reference-empty">No active references</div>
                )}
              </div>
            </section>
            <section
              className="edit-media-reference-panel edit-media-reference-library-panel"
              onDragOver={allowDrop}
              onDrop={dropIntoLibrary}
              data-testid="edit-media-reference-library"
            >
              <div className="edit-media-reference-panel-header">
                <span>Asset library</span>
                <div className="edit-media-reference-header-controls">
                  <button
                    type="button"
                    className="edit-media-reference-upload"
                    onClick={() => fileInput.current?.click()}
                    disabled={busy || uploadBusy}
                    data-testid="edit-media-reference-upload"
                  >
                    {uploadBusy ? <Loader2 size={14} className="edit-media-reference-spinner" /> : <Upload size={14} />}
                    <span>{uploadBusy ? 'Uploading...' : 'Upload'}</span>
                  </button>
                </div>
                <input
                  ref={fileInput}
                  type="file"
                  accept="image/*"
                  className="edit-media-reference-file-input"
                  onChange={handleUpload}
                  disabled={busy || uploadBusy}
                  data-testid="edit-media-reference-upload-input"
                />
              </div>
              <div className="edit-media-reference-grid">
                {referencesBusy ? (
                  <div className="edit-media-reference-empty">
                    <Loader2 size={16} className="edit-media-reference-spinner" />
                    Loading
                  </div>
                ) : assets.length > 0 ? (
                  REFERENCE_LIBRARY_CATEGORIES.map(renderLibraryCategory)
                ) : (
                  <div className="edit-media-reference-empty">No reference assets</div>
                )}
              </div>
            </section>
          </aside>
        </div>
        <div className="edit-media-modal-footer">
          <span className="edit-media-reference-submit-summary">
            <Check size={13} />
            {activeAssets.length} selected
          </span>
          <button
            type="button"
            className="edit-media-modal-cancel"
            onClick={onClose}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            type="button"
            className="edit-media-modal-apply"
            data-testid="edit-media-modal-apply"
            onClick={apply}
            disabled={busy || referencesBusy || !prompt.trim()}
          >
            {busy ? busyLabel : submitLabel}
          </button>
        </div>
      </div>
    </div>
  );

  return createPortal(modal, document.body);
}
