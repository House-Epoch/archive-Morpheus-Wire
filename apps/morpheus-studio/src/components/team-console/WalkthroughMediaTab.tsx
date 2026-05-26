import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Film,
  GripVertical,
  Info,
  MapPin,
  Package,
  Play,
  RefreshCw,
  Save,
  Users,
  X,
} from 'lucide-react';
import {
  fetchDemoProjectSetting,
  fetchDemoProjectMediaPool,
  updateDemoProjectWalkthroughConfig,
  type DemoMediaPool,
  type DemoMediaPoolEntity,
  type DemoMediaPoolFrame,
  type DemoProjectSetting,
  type DemoWalkthroughConfig,
} from '../../lib/teamConsoleApi';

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
  return entities.map((entity) => ({
    id: entity.id,
    label: entity.name,
    sublabel: entity.role || entity.description || '',
    thumbnailUrl: entityThumb(entity),
  }));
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
    arraysEqual(a.referencePropIds, b.referencePropIds)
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
      <div className="team-console-usage-empty">
        <Info size={20} />
        <p>Select a landing demo project in Projects before configuring walkthrough media.</p>
      </div>
    );
  }

  return (
    <div className="team-console-usage-hub">
      <div className="team-console-usage-header">
        <div>
          <p className="team-console-eyebrow">Landing walkthrough</p>
          <h3>Walkthrough Media</h3>
          <p>
            Pick which media render in each block of the public landing walkthrough. Drag selections to
            reorder. The first cast selection is the dragged-and-dropped reference image.
          </p>
        </div>
        <div className="team-console-usage-header-controls">
          <button
            className="team-console-usage-refresh"
            type="button"
            onClick={() => void loadAll()}
            disabled={loading || saving}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
          <button
            className="team-console-usage-refresh is-primary"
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
        <div className="team-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      ) : null}
      {savedMessage ? (
        <div className="team-console-walkthrough-success">
          <CheckCircle2 size={16} />
          {savedMessage}
        </div>
      ) : null}

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Selected project</p>
            <h3>{pool?.title || demoProject?.title || demoProject?.project_id || 'Featured demo'}</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              {demoProject?.source_type?.replace('_', ' ')} · {pool?.projectPath || demoProject?.project_path}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <span className="team-console-badge" style={{ background: 'rgba(14,165,233,0.12)', color: '#0369a1' }}>
              {pool?.timeline.length ?? 0} frames
            </span>
            <span className="team-console-badge" style={{ background: 'rgba(168,85,247,0.12)', color: '#7c3aed' }}>
              {pool?.entities.cast.length ?? 0} cast
            </span>
          </div>
        </div>
      </section>

      <WalkthroughLivePreview pool={pool} config={config} />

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
      const insertAt = fromIndex < dropIndex ? dropIndex : dropIndex;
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
    <section className="team-console-card team-console-block-editor">
      <div className="team-console-section-heading">
        <div>
          <p className="team-console-eyebrow">{eyebrow}</p>
          <h3>{title}</h3>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>{description}</p>
        </div>
        <span className="team-console-badge" style={{ background: 'rgba(34,197,94,0.12)', color: '#15803d' }}>
          {selectedIds.length} selected
        </span>
      </div>

      <div className="team-console-block-selected-header">
        <span>Selected (in render order)</span>
        {selectedItems.length === 0 ? <em>None — pick from the pool below.</em> : null}
      </div>
      <div
        className={
          cardKind === 'entity'
            ? 'team-console-block-selected team-console-block-selected-entity'
            : 'team-console-block-selected'
        }
      >
        {selectedItems.map((item, index) => (
          <div
            key={`sel-${item.id}`}
            className={`team-console-block-selected-chip ${dragOverIndex === index ? 'is-drag-over' : ''}`.trim()}
            draggable
            onDragStart={(event) => handleDragStart(event, index)}
            onDragOver={(event) => handleDragOver(event, index)}
            onDrop={(event) => handleDrop(event, index)}
            onDragEnd={handleDragEnd}
          >
            <GripVertical size={14} className="team-console-block-grip" />
            <span className="team-console-block-selected-thumb">
              {item.thumbnailUrl ? (
                <img src={item.thumbnailUrl} alt="" />
              ) : cardKind === 'entity' ? (
                <Users size={14} />
              ) : (
                <Film size={14} />
              )}
            </span>
            <span className="team-console-block-selected-meta">
              <strong>
                {index + 1}. {item.label}
              </strong>
              <span>{index === 0 && firstSelectedLabel ? firstSelectedLabel : item.sublabel || ''}</span>
            </span>
            <button
              type="button"
              className="team-console-block-selected-remove"
              onClick={() => handleRemove(item.id)}
              aria-label={`Remove ${item.label}`}
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>

      <div className="team-console-block-pool-header">
        <span>Pool · click to add</span>
        <em>{unselectedItems.length} available</em>
      </div>
      {pool.length === 0 ? (
        <div className="team-console-usage-empty">
          {cardKind === 'entity' ? <Users size={20} /> : <Film size={20} />}
          <p>{emptyPoolMessage || 'No items available for this block on the selected project.'}</p>
        </div>
      ) : (
        <div
          className={
            cardKind === 'entity'
              ? 'team-console-walkthrough-cast-grid'
              : 'team-console-walkthrough-frame-grid'
          }
        >
          {unselectedItems.map((item) => (
            <button
              key={`pool-${item.id}`}
              type="button"
              className="team-console-walkthrough-media-card"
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

function WalkthroughLivePreview({
  pool,
  config,
}: {
  pool: DemoMediaPool | null;
  config: DemoWalkthroughConfig;
}) {
  const resolved = useMemo(() => {
    if (!pool) {
      return {
        frames: [] as DemoMediaPoolFrame[],
        clips: [] as DemoMediaPoolFrame[],
        cast: [] as DemoMediaPoolEntity[],
        locations: [] as DemoMediaPoolEntity[],
        props: [] as DemoMediaPoolEntity[],
      };
    }
    const framesById = new Map(pool.timeline.map((frame) => [frame.id, frame]));
    const castById = new Map(pool.entities.cast.map((entity) => [entity.id, entity]));
    const locationsById = new Map(pool.entities.locations.map((entity) => [entity.id, entity]));
    const propsById = new Map(pool.entities.props.map((entity) => [entity.id, entity]));
    const pick = <T,>(ids: string[], map: Map<string, T>) =>
      ids.map((id) => map.get(id)).filter((item): item is T => Boolean(item));
    const frames = config.timelineFrameIds.length
      ? pick(config.timelineFrameIds, framesById)
      : pool.timeline;
    const clipsSource = config.clipFrameIds.length ? pick(config.clipFrameIds, framesById) : frames;
    return {
      frames,
      clips: clipsSource.filter((frame) => frame.videoUrl),
      cast: config.referenceCastIds.length ? pick(config.referenceCastIds, castById) : pool.entities.cast,
      locations: config.referenceLocationIds.length
        ? pick(config.referenceLocationIds, locationsById)
        : pool.entities.locations,
      props: config.referencePropIds.length
        ? pick(config.referencePropIds, propsById)
        : pool.entities.props,
    };
  }, [config, pool]);

  return (
    <section className="team-console-card team-console-walkthrough-preview-card">
      <div className="team-console-section-heading">
        <div>
          <p className="team-console-eyebrow">Live preview</p>
          <h3>Walkthrough render preview</h3>
          <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
            Reflects unsaved selections. The landing page will render these media after you save.
          </p>
        </div>
      </div>

      <div className="team-console-walkthrough-preview-block">
        <header>
          <Film size={14} />
          <strong>Timeline ({resolved.frames.length})</strong>
        </header>
        {resolved.frames.length === 0 ? (
          <p className="team-console-walkthrough-preview-empty">No timeline frames selected.</p>
        ) : (
          <div className="team-console-walkthrough-preview-strip">
            {resolved.frames.slice(0, 24).map((frame, index) => (
              <div className="team-console-walkthrough-preview-thumb" key={`prev-tl-${frame.id}`}>
                {frameThumb(frame) ? (
                  <img src={frameThumb(frame) || ''} alt="" />
                ) : (
                  <Film size={14} />
                )}
                <span>{String(index + 1).padStart(2, '0')}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="team-console-walkthrough-preview-block">
        <header>
          <Play size={14} />
          <strong>Clip playback ({resolved.clips.length})</strong>
        </header>
        {resolved.clips.length === 0 ? (
          <p className="team-console-walkthrough-preview-empty">No clips selected.</p>
        ) : (
          <div className="team-console-walkthrough-preview-strip">
            {resolved.clips.slice(0, 12).map((frame) => (
              <div
                className="team-console-walkthrough-preview-thumb team-console-walkthrough-preview-thumb-video"
                key={`prev-clip-${frame.id}`}
              >
                {frameThumb(frame) ? (
                  <img src={frameThumb(frame) || ''} alt="" />
                ) : (
                  <Play size={14} />
                )}
                <span>▶</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="team-console-walkthrough-preview-row">
        <PreviewEntityBlock
          icon={<Users size={14} />}
          title="Cast"
          entities={resolved.cast}
          firstLabel="Dragged"
        />
        <PreviewEntityBlock icon={<MapPin size={14} />} title="Locations" entities={resolved.locations} />
        <PreviewEntityBlock icon={<Package size={14} />} title="Props" entities={resolved.props} />
      </div>
    </section>
  );
}

function PreviewEntityBlock({
  icon,
  title,
  entities,
  firstLabel,
}: {
  icon: React.ReactNode;
  title: string;
  entities: DemoMediaPoolEntity[];
  firstLabel?: string;
}) {
  return (
    <div className="team-console-walkthrough-preview-block team-console-walkthrough-preview-block-entity">
      <header>
        {icon}
        <strong>
          {title} ({entities.length})
        </strong>
      </header>
      {entities.length === 0 ? (
        <p className="team-console-walkthrough-preview-empty">None selected.</p>
      ) : (
        <div className="team-console-walkthrough-preview-entity-strip">
          {entities.slice(0, 8).map((entity, index) => (
            <div className="team-console-walkthrough-preview-entity" key={`prev-ent-${entity.id}`}>
              <span className="team-console-walkthrough-preview-entity-thumb">
                {entityThumb(entity) ? (
                  <img src={entityThumb(entity) || ''} alt="" />
                ) : (
                  <Users size={14} />
                )}
              </span>
              <span className="team-console-walkthrough-preview-entity-meta">
                <strong>{entity.name}</strong>
                <span>{index === 0 && firstLabel ? firstLabel : entity.role || ''}</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
