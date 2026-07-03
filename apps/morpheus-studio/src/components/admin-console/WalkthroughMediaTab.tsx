import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Film,
  GripVertical,
  Image as ImageIcon,
  Info,
  RefreshCw,
  Save,
  Upload,
  Users,
  X,
} from 'lucide-react';
import {
  fetchDemoProjectSetting,
  fetchDemoProjectMediaPool,
  updateDemoProjectWalkthroughConfig,
  uploadDemoProjectCoverOverride,
  type DemoMediaPool,
  type DemoMediaPoolEntity,
  type DemoMediaPoolFrame,
  type DemoProjectSetting,
  type DemoWalkthroughConfig,
} from '../../lib/adminConsoleApi';
import { FeaturedDemoPreview, type FeaturedDemoPreviewManifest } from '../FeaturedDemoPreview';

type BlockKey =
  | 'timelineFrameIds'
  | 'clipFrameIds'
  | 'referenceCastIds'
  | 'referenceLocationIds'
  | 'referencePropIds';

interface PoolItem {
  id: string;
  label: string;
  sublabel?: string;
  thumbnailUrl?: string | null;
}

const EMPTY_CONFIG: DemoWalkthroughConfig = {
  timelineFrameIds: [],
  clipFrameIds: [],
  referenceCastIds: [],
  referenceLocationIds: [],
  referencePropIds: [],
  coverImageOverride: null,
};

function frameThumb(frame: DemoMediaPoolFrame): string | null {
  return frame.thumbnailUrl || frame.imageUrl || null;
}

function entityThumb(entity: DemoMediaPoolEntity): string | null {
  return entity.thumbnailUrl || entity.imageUrl || null;
}

function framesToPool(frames: DemoMediaPoolFrame[]): PoolItem[] {
  return frames.map((frame) => ({
    id: frame.id,
    label: frame.label,
    sublabel: frame.beat || `${Math.round(frame.duration || 4)}s`,
    thumbnailUrl: frameThumb(frame),
  }));
}

function clipFramesToPool(frames: DemoMediaPoolFrame[]): PoolItem[] {
  return frames
    .filter((frame) => frame.videoUrl)
    .map((frame) => ({
      id: frame.id,
      label: frame.label,
      sublabel: frame.videoPath || 'Generated clip',
      thumbnailUrl: frameThumb(frame),
    }));
}

function entitiesToPool(entities: DemoMediaPoolEntity[]): PoolItem[] {
  return entities.map((entity) => {
    let sublabel = entity.role || entity.description || '';
    if (entity.parentCastId && entity.stateTag) {
      sublabel = `variant · ${entity.stateTag.replace(/_/g, ' ')}`;
    } else if (entity.isSublocation && entity.parentLocationId) {
      sublabel = `sub-location · ${entity.parentLocationId.replace(/^loc_/, '').replace(/_/g, ' ')}`;
    }
    return {
      id: entity.id,
      label: entity.name,
      sublabel,
      thumbnailUrl: entityThumb(entity),
    };
  });
}

function arraysEqual(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

function configsEqual(a: DemoWalkthroughConfig, b: DemoWalkthroughConfig): boolean {
  return (
    arraysEqual(a.timelineFrameIds, b.timelineFrameIds) &&
    arraysEqual(a.clipFrameIds, b.clipFrameIds) &&
    arraysEqual(a.referenceCastIds, b.referenceCastIds) &&
    arraysEqual(a.referenceLocationIds, b.referenceLocationIds) &&
    arraysEqual(a.referencePropIds, b.referencePropIds) &&
    (a.coverImageOverride ?? null) === (b.coverImageOverride ?? null)
  );
}

export function WalkthroughMediaTab({
  teamId,
  accessToken,
}: {
  teamId: string;
  accessToken: string;
}) {
  const [demoProject, setDemoProject] = useState<DemoProjectSetting | null>(null);
  const [pool, setPool] = useState<DemoMediaPool | null>(null);
  const [config, setConfig] = useState<DemoWalkthroughConfig>(EMPTY_CONFIG);
  const [savedConfig, setSavedConfig] = useState<DemoWalkthroughConfig>(EMPTY_CONFIG);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  const updateBlock = useCallback((key: BlockKey, ids: string[]) => {
    setConfig((current) => ({ ...current, [key]: ids }));
    setSavedMessage(null);
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSavedMessage(null);
    try {
      const settingResult = await fetchDemoProjectSetting(teamId, { accessToken });
      const setting = settingResult.demo_project;
      setDemoProject(setting);
      if (!setting) {
        setPool(null);
        setConfig(EMPTY_CONFIG);
        setSavedConfig(EMPTY_CONFIG);
        return;
      }
      const poolResult = await fetchDemoProjectMediaPool(teamId, { accessToken });
      setPool(poolResult);
      const next: DemoWalkthroughConfig = {
        timelineFrameIds: poolResult.walkthrough_config?.timelineFrameIds ?? [],
        clipFrameIds: poolResult.walkthrough_config?.clipFrameIds ?? [],
        referenceCastIds: poolResult.walkthrough_config?.referenceCastIds ?? [],
        referenceLocationIds: poolResult.walkthrough_config?.referenceLocationIds ?? [],
        referencePropIds: poolResult.walkthrough_config?.referencePropIds ?? [],
        coverImageOverride: poolResult.walkthrough_config?.coverImageOverride ?? null,
      };
      setConfig(next);
      setSavedConfig(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load walkthrough media pool');
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    setError(null);
    setSavedMessage(null);
    try {
      const result = await updateDemoProjectWalkthroughConfig(teamId, config, { accessToken });
      setDemoProject(result.demo_project);
      setSavedConfig(config);
      setSavedMessage('Walkthrough media selections saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save walkthrough configuration');
    } finally {
      setSaving(false);
    }
  }, [accessToken, config, teamId]);

  const handleCoverImageChange = useCallback(
    async (filename: string | null) => {
      const next: DemoWalkthroughConfig = { ...config, coverImageOverride: filename };
      setConfig(next);
      setSaving(true);
      setError(null);
      setSavedMessage(null);
      try {
        const result = await updateDemoProjectWalkthroughConfig(teamId, next, { accessToken });
        setDemoProject(result.demo_project);
        setSavedConfig(next);
        setSavedMessage(filename ? 'Cover image uploaded and saved.' : 'Project cover restored.');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to save cover image selection');
        throw err;
      } finally {
        setSaving(false);
      }
    },
    [accessToken, config, teamId],
  );

  const dirty = !configsEqual(config, savedConfig);

  const framePool = useMemo<PoolItem[]>(() => (pool ? framesToPool(pool.timeline) : []), [pool]);
  const clipPool = useMemo<PoolItem[]>(() => (pool ? clipFramesToPool(pool.timeline) : []), [pool]);
  const castPool = useMemo<PoolItem[]>(() => (pool ? entitiesToPool(pool.entities.cast) : []), [pool]);
  const locationPool = useMemo<PoolItem[]>(
    () => (pool ? entitiesToPool(pool.entities.locations) : []),
    [pool],
  );
  const propPool = useMemo<PoolItem[]>(() => (pool ? entitiesToPool(pool.entities.props) : []), [pool]);

  if (!demoProject && !loading && !error) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Select a landing demo project in Projects before configuring walkthrough media.</p>
      </div>
    );
  }

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Landing walkthrough</p>
          <h3>Walkthrough Media</h3>
          <p>
            Pick which media render in each block of the public landing walkthrough. Drag selections to
            reorder. The first cast selection is the dragged-and-dropped reference image.
          </p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button
            className="admin-console-usage-refresh"
            type="button"
            onClick={() => void loadAll()}
            disabled={loading || saving}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
          <button
            className="admin-console-usage-refresh is-primary"
            type="button"
            onClick={() => void handleSave()}
            disabled={saving || loading || !pool || !dirty}
          >
            <Save size={14} />
            {saving ? 'Saving…' : dirty ? 'Save selections' : 'Saved'}
          </button>
        </div>
      </div>

      {error ? (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      ) : null}
      {savedMessage ? (
        <div className="admin-console-walkthrough-success">
          <CheckCircle2 size={16} />
          {savedMessage}
        </div>
      ) : null}

      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Selected project</p>
            <h3>{pool?.title || demoProject?.title || demoProject?.project_id || 'Featured demo'}</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              {demoProject?.source_type?.replace('_', ' ')} · {pool?.projectPath || demoProject?.project_path}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <span className="admin-console-badge" style={{ background: 'rgba(14,165,233,0.12)', color: '#38bdf8' }}>
              {pool?.timeline.length ?? 0} frames
            </span>
            <span className="admin-console-badge" style={{ background: 'rgba(168,85,247,0.12)', color: '#a78bfa' }}>
              {pool?.entities.cast.length ?? 0} cast
            </span>
          </div>
        </div>
      </section>

      <WalkthroughLivePreview pool={pool} config={config} />

      <CoverImageEditor
        teamId={teamId}
        accessToken={accessToken}
        projectCoverImageUrl={pool?.projectCoverImageUrl ?? null}
        coverImageOverride={config.coverImageOverride}
        saving={saving}
        onChange={handleCoverImageChange}
      />

      <BlockEditor
        eyebrow="Storyboard"
        title="Timeline frames"
        description="Frames rendered in the landing storyboard timeline, in this order."
        pool={framePool}
        selectedIds={config.timelineFrameIds}
        onChange={(ids) => updateBlock('timelineFrameIds', ids)}
        cardKind="frame"
      />
      <BlockEditor
        eyebrow="Video"
        title="Clips for playback"
        description="Generated clips that auto-play in the walkthrough video block."
        pool={clipPool}
        selectedIds={config.clipFrameIds}
        onChange={(ids) => updateBlock('clipFrameIds', ids)}
        cardKind="frame"
        emptyPoolMessage="No frames with generated video are available on this project yet."
      />
      <BlockEditor
        eyebrow="References"
        title="Cast"
        description="First cast member is shown as the dragged reference image; the rest appear as generated references."
        pool={castPool}
        selectedIds={config.referenceCastIds}
        onChange={(ids) => updateBlock('referenceCastIds', ids)}
        cardKind="entity"
        firstSelectedLabel="Dragged reference image"
      />
      <BlockEditor
        eyebrow="References"
        title="Locations"
        description="Locations rendered in the landing reference strip."
        pool={locationPool}
        selectedIds={config.referenceLocationIds}
        onChange={(ids) => updateBlock('referenceLocationIds', ids)}
        cardKind="entity"
      />
      <BlockEditor
        eyebrow="References"
        title="Props"
        description="Props rendered in the landing reference strip."
        pool={propPool}
        selectedIds={config.referencePropIds}
        onChange={(ids) => updateBlock('referencePropIds', ids)}
        cardKind="entity"
      />
    </div>
  );
}

function BlockEditor({
  eyebrow,
  title,
  description,
  pool,
  selectedIds,
  onChange,
  cardKind,
  firstSelectedLabel,
  emptyPoolMessage,
}: {
  eyebrow: string;
  title: string;
  description: string;
  pool: PoolItem[];
  selectedIds: string[];
  onChange(ids: string[]): void;
  cardKind: 'frame' | 'entity';
  firstSelectedLabel?: string;
  emptyPoolMessage?: string;
}) {
  const byId = useMemo(() => new Map(pool.map((item) => [item.id, item])), [pool]);
  const selectedItems = useMemo(
    () => selectedIds.map((id) => byId.get(id)).filter((item): item is PoolItem => Boolean(item)),
    [byId, selectedIds],
  );
  const unselectedItems = useMemo(() => {
    const selectedSet = new Set(selectedIds);
    return pool.filter((item) => !selectedSet.has(item.id));
  }, [pool, selectedIds]);

  const dragIndexRef = useRef<number | null>(null);
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);

  const handleAdd = useCallback(
    (id: string) => {
      if (selectedIds.includes(id)) return;
      onChange([...selectedIds, id]);
    },
    [onChange, selectedIds],
  );
  const handleRemove = useCallback(
    (id: string) => {
      onChange(selectedIds.filter((item) => item !== id));
    },
    [onChange, selectedIds],
  );

  const handleDragStart = useCallback((event: DragEvent<HTMLDivElement>, index: number) => {
    dragIndexRef.current = index;
    event.dataTransfer.effectAllowed = 'move';
    // Required for Firefox to initiate drag
    event.dataTransfer.setData('text/plain', String(index));
  }, []);
  const handleDragOver = useCallback((event: DragEvent<HTMLDivElement>, index: number) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    setDragOverIndex(index);
  }, []);
  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>, dropIndex: number) => {
      event.preventDefault();
      const fromIndex = dragIndexRef.current;
      dragIndexRef.current = null;
      setDragOverIndex(null);
      if (fromIndex == null || fromIndex === dropIndex) return;
      const next = selectedIds.slice();
      const [moved] = next.splice(fromIndex, 1);
      // Removing the dragged item shifts everything after it left by one, so a
      // downward drop targets dropIndex - 1 in the post-splice array.
      const insertAt = fromIndex < dropIndex ? dropIndex - 1 : dropIndex;
      next.splice(insertAt, 0, moved);
      onChange(next);
    },
    [onChange, selectedIds],
  );
  const handleDragEnd = useCallback(() => {
    dragIndexRef.current = null;
    setDragOverIndex(null);
  }, []);

  return (
    <section className="admin-console-card admin-console-block-editor">
      <div className="admin-console-section-heading">
        <div>
          <p className="admin-console-eyebrow">{eyebrow}</p>
          <h3>{title}</h3>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>{description}</p>
        </div>
        <span className="admin-console-badge" style={{ background: 'rgba(34,197,94,0.12)', color: '#4ade80' }}>
          {selectedIds.length} selected
        </span>
      </div>

      <div className="admin-console-block-selected-header">
        <span>Selected (in render order)</span>
        {selectedItems.length === 0 ? <em>None — pick from the pool below.</em> : null}
      </div>
      <div
        className={
          cardKind === 'entity'
            ? 'admin-console-block-selected admin-console-block-selected-entity'
            : 'admin-console-block-selected'
        }
      >
        {selectedItems.map((item, index) => (
          <div
            key={`sel-${item.id}`}
            className={`admin-console-block-selected-chip ${dragOverIndex === index ? 'is-drag-over' : ''}`.trim()}
            draggable
            onDragStart={(event) => handleDragStart(event, index)}
            onDragOver={(event) => handleDragOver(event, index)}
            onDrop={(event) => handleDrop(event, index)}
            onDragEnd={handleDragEnd}
          >
            <GripVertical size={14} className="admin-console-block-grip" />
            <span className="admin-console-block-selected-thumb">
              {item.thumbnailUrl ? (
                <img src={item.thumbnailUrl} alt="" />
              ) : cardKind === 'entity' ? (
                <Users size={14} />
              ) : (
                <Film size={14} />
              )}
            </span>
            <span className="admin-console-block-selected-meta">
              <strong>
                {index + 1}. {item.label}
              </strong>
              <span>{index === 0 && firstSelectedLabel ? firstSelectedLabel : item.sublabel || ''}</span>
            </span>
            <button
              type="button"
              className="admin-console-block-selected-remove"
              onClick={() => handleRemove(item.id)}
              aria-label={`Remove ${item.label}`}
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>

      <div className="admin-console-block-pool-header">
        <span>Pool · click to add</span>
        <em>{unselectedItems.length} available</em>
      </div>
      {pool.length === 0 ? (
        <div className="admin-console-usage-empty">
          {cardKind === 'entity' ? <Users size={20} /> : <Film size={20} />}
          <p>{emptyPoolMessage || 'No items available for this block on the selected project.'}</p>
        </div>
      ) : (
        <div
          className={
            cardKind === 'entity'
              ? 'admin-console-walkthrough-cast-grid'
              : 'admin-console-walkthrough-frame-grid'
          }
        >
          {unselectedItems.map((item) => (
            <button
              key={`pool-${item.id}`}
              type="button"
              className="admin-console-walkthrough-media-card"
              onClick={() => handleAdd(item.id)}
            >
              {item.thumbnailUrl ? (
                <img src={item.thumbnailUrl} alt="" />
              ) : cardKind === 'entity' ? (
                <Users size={18} />
              ) : (
                <Film size={18} />
              )}
              <strong>{item.label}</strong>
              <span>{item.sublabel || ''}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function buildSyntheticManifest(
  pool: DemoMediaPool,
  config: DemoWalkthroughConfig,
): FeaturedDemoPreviewManifest {
  const framesById = new Map(pool.timeline.map((frame) => [frame.id, frame]));
  const castById = new Map(pool.entities.cast.map((entity) => [entity.id, entity]));
  const locationsById = new Map(pool.entities.locations.map((entity) => [entity.id, entity]));
  const propsById = new Map(pool.entities.props.map((entity) => [entity.id, entity]));
  const pickFrames = (ids: string[]) =>
    ids.map((id) => framesById.get(id)).filter((f): f is DemoMediaPoolFrame => Boolean(f));
  const pickEntities = (ids: string[], map: Map<string, DemoMediaPoolEntity>) =>
    ids.map((id) => map.get(id)).filter((e): e is DemoMediaPoolEntity => Boolean(e));

  const timeline = config.timelineFrameIds.length
    ? pickFrames(config.timelineFrameIds)
    : pool.timeline;
  // Match the backend: re-sequence and relabel frames by slot position so the
  // live preview's "Frame N" matches what the public landing render will show.
  const sequencedTimeline = timeline.map((frame, index) => ({
    ...frame,
    sequence: index + 1,
    label: `Frame ${String(index + 1).padStart(3, '0')}`,
  }));
  // Match the backend: clips are derived from the *selected* timeline, not the
  // full pool. A clip frame that isn't part of the selected timeline is dropped
  // on the public page, so exclude it here too to keep the preview faithful.
  const sequencedById = new Map(sequencedTimeline.map((frame) => [frame.id, frame]));
  const clipSource = config.clipFrameIds.length
    ? config.clipFrameIds
        .map((id) => sequencedById.get(id))
        .filter((f): f is DemoMediaPoolFrame => Boolean(f))
    : sequencedTimeline;
  const clipTimeline = clipSource.filter((frame) => frame.videoUrl);
  const referenceCast = config.referenceCastIds.length
    ? pickEntities(config.referenceCastIds, castById)
    : pool.entities.cast;
  const referenceLocations = config.referenceLocationIds.length
    ? pickEntities(config.referenceLocationIds, locationsById)
    : pool.entities.locations;
  const referenceProps = config.referencePropIds.length
    ? pickEntities(config.referencePropIds, propsById)
    : pool.entities.props;

  return {
    version: 1,
    sourceProjectId: pool.sourceProjectId,
    title: pool.title,
    summary: pool.summary,
    mediaStyle: '',
    counts: {
      cast: pool.entities.cast.length,
      locations: pool.entities.locations.length,
      props: pool.entities.props.length,
      frames: sequencedTimeline.length,
    },
    entities: {
      cast: pool.entities.cast,
      locations: pool.entities.locations,
      props: pool.entities.props,
    },
    timeline: sequencedTimeline,
    walkthrough: {
      timelineFrameIds: sequencedTimeline.map((f) => f.id),
      clipFrameIds: clipTimeline.map((f) => f.id),
      referenceCastIds: referenceCast.map((e) => e.id),
      referenceLocationIds: referenceLocations.map((e) => e.id),
      referencePropIds: referenceProps.map((e) => e.id),
      referenceCast,
      referenceLocations,
      referenceProps,
      clips: clipTimeline,
    },
    overviewVideoUrl: clipTimeline[0]?.videoUrl ?? null,
    // Mirror the backend's cover resolution: override filename wins if set,
    // then the project's own cover, then fall back to the first timeline frame.
    coverImageUrl: config.coverImageOverride
      ? `/api/demo/featured/override/cover/${encodeURIComponent(config.coverImageOverride)}`
      : pool.projectCoverImageUrl ?? sequencedTimeline[0]?.imageUrl ?? null,
    posterUrl: sequencedTimeline[0]?.imageUrl ?? null,
  };
}

function WalkthroughLivePreview({
  pool,
  config,
}: {
  pool: DemoMediaPool | null;
  config: DemoWalkthroughConfig;
}) {
  const synthetic = useMemo(
    () => (pool ? buildSyntheticManifest(pool, config) : null),
    [pool, config],
  );

  return (
    <section className="admin-console-card admin-console-walkthrough-preview-card">
      <div className="admin-console-section-heading">
        <div>
          <p className="admin-console-eyebrow">Live preview</p>
          <h3>Walkthrough render preview</h3>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
            Direct mirror of the landing-page walkthrough template, fed unsaved selections.
            The public page will look identical after you save.
          </p>
        </div>
      </div>
      <div className="admin-console-walkthrough-preview-stage">
        {synthetic ? (
          <FeaturedDemoPreview mode="tour" manifestOverride={synthetic} />
        ) : (
          <p className="admin-console-walkthrough-preview-empty">Load a demo project to preview.</p>
        )}
      </div>
    </section>
  );
}

function CoverImageEditor({
  teamId,
  accessToken,
  projectCoverImageUrl,
  coverImageOverride,
  saving,
  onChange,
}: {
  teamId: string;
  accessToken: string;
  projectCoverImageUrl: string | null;
  coverImageOverride: string | null;
  saving?: boolean;
  onChange(filename: string | null): void | Promise<void>;
}) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const overrideUrl = coverImageOverride
    ? `/api/demo/featured/override/cover/${encodeURIComponent(coverImageOverride)}`
    : null;
  const effectiveCoverUrl = overrideUrl || projectCoverImageUrl;
  const isOverrideActive = Boolean(overrideUrl);

  const handleUpload = useCallback(
    async (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      if (!file) return;
      setUploading(true);
      setUploadError(null);
      try {
        const result = await uploadDemoProjectCoverOverride(teamId, file, { accessToken });
        await onChange(result.filename);
      } catch (err) {
        setUploadError(err instanceof Error ? err.message : 'Cover upload failed');
      } finally {
        setUploading(false);
        if (fileInputRef.current) fileInputRef.current.value = '';
      }
    },
    [accessToken, onChange, teamId],
  );

  return (
    <section className="admin-console-card admin-console-block-editor">
      <div className="admin-console-section-heading">
        <div>
          <p className="admin-console-eyebrow">Cover image</p>
          <h3>Landing cover</h3>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
            Upload a custom cover for the landing demo, or use the project's own cover. Uploads are
            stored outside the project — the source project is never modified.
          </p>
        </div>
        <span
          className="admin-console-badge"
          style={{
            background: isOverrideActive ? 'rgba(168,85,247,0.12)' : 'rgba(34,197,94,0.12)',
            color: isOverrideActive ? '#a78bfa' : '#4ade80',
          }}
        >
          {isOverrideActive ? 'override active' : 'project cover'}
        </span>
      </div>

      <div className="admin-console-cover-editor">
        <div className="admin-console-cover-preview">
          {effectiveCoverUrl ? (
            <img src={effectiveCoverUrl} alt="Cover preview" />
          ) : (
            <div className="admin-console-cover-empty">
              <ImageIcon size={28} />
              <span>No cover available</span>
            </div>
          )}
        </div>
        <div className="admin-console-cover-actions">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            style={{ display: 'none' }}
            onChange={(event) => void handleUpload(event)}
          />
          <button
            type="button"
            className="admin-console-usage-refresh is-primary"
            disabled={uploading || saving}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload size={14} />
            {uploading ? 'Uploading…' : saving ? 'Saving…' : 'Upload new cover'}
          </button>
          <button
            type="button"
            className="admin-console-usage-refresh"
            disabled={uploading || saving || !isOverrideActive}
            onClick={() => void onChange(null)}
            title={
              !projectCoverImageUrl
                ? 'Project has no cover image; landing will fall back to first frame.'
                : "Revert to the project's own cover image."
            }
          >
            <ImageIcon size={14} />
            Use project cover
          </button>
          {uploadError ? (
            <div className="admin-console-usage-error" style={{ marginTop: 8 }}>
              <AlertTriangle size={14} />
              <span>{uploadError}</span>
              <button
                onClick={() => setUploadError(null)}
                style={{ background: 'none', border: 'none', cursor: 'pointer' }}
              >
                <X size={12} />
              </button>
            </div>
          ) : null}
          {isOverrideActive ? (
            <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>
              Current override: <code>{coverImageOverride}</code>. Cover changes are saved immediately.
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}
