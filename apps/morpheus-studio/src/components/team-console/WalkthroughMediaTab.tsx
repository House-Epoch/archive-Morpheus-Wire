import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Film, Info, RefreshCw, Save, Users, X } from 'lucide-react';
import {
  fetchDemoProjectSetting,
  updateDemoProjectWalkthroughConfig,
  type DemoProjectSetting,
  type DemoWalkthroughConfig,
} from '../../lib/teamConsoleApi';

interface FeaturedDemoEntity {
  id: string;
  name: string;
  role?: string;
  description?: string;
  imageUrl?: string | null;
  thumbnailUrl?: string | null;
  imageKind?: string;
}

interface FeaturedDemoFrame {
  id: string;
  sequence: number;
  label: string;
  beat?: string;
  imageUrl?: string | null;
  thumbnailUrl?: string | null;
  videoPath?: string | null;
  videoUrl?: string | null;
  duration?: number;
}

interface FeaturedDemoManifest {
  title: string;
  sourceProjectId?: string;
  projectPath?: string;
  entities: {
    cast: FeaturedDemoEntity[];
    locations: FeaturedDemoEntity[];
    props: FeaturedDemoEntity[];
  };
  timeline: FeaturedDemoFrame[];
  walkthrough?: {
    timelineFrameIds?: string[];
    clipFrameIds?: string[];
    referenceCastIds?: string[];
  };
}

const DEMO_MANIFEST_URLS = ['/api/demo/featured', '/demo/featured/manifest.json'];

function thumbnailForFrame(frame: FeaturedDemoFrame): string | null {
  return frame.thumbnailUrl || frame.imageUrl || null;
}

function thumbnailForEntity(entity: FeaturedDemoEntity): string | null {
  return entity.thumbnailUrl || entity.imageUrl || null;
}

function idsFromMetadata(setting: DemoProjectSetting | null): DemoWalkthroughConfig {
  const metadata = setting?.metadata && typeof setting.metadata === 'object' ? setting.metadata : {};
  const rawConfig = metadata.walkthrough_config;
  const config = rawConfig && typeof rawConfig === 'object' && !Array.isArray(rawConfig)
    ? rawConfig as Record<string, unknown>
    : {};
  const list = (value: unknown) => Array.isArray(value)
    ? value.map((item) => String(item || '').trim()).filter(Boolean)
    : [];
  return {
    timelineFrameIds: list(config.timelineFrameIds),
    clipFrameIds: list(config.clipFrameIds),
    referenceCastIds: list(config.referenceCastIds),
  };
}

function mergeManifestFallback(setting: DemoProjectSetting | null, manifest: FeaturedDemoManifest | null): DemoWalkthroughConfig {
  const saved = idsFromMetadata(setting);
  return {
    timelineFrameIds: saved.timelineFrameIds.length
      ? saved.timelineFrameIds
      : manifest?.walkthrough?.timelineFrameIds ?? manifest?.timeline.map((frame) => frame.id) ?? [],
    clipFrameIds: saved.clipFrameIds.length
      ? saved.clipFrameIds
      : manifest?.walkthrough?.clipFrameIds ?? manifest?.timeline.filter((frame) => frame.videoUrl).map((frame) => frame.id) ?? [],
    referenceCastIds: saved.referenceCastIds.length
      ? saved.referenceCastIds
      : manifest?.walkthrough?.referenceCastIds ?? manifest?.entities.cast.slice(0, 4).map((entity) => entity.id) ?? [],
  };
}

function toggleId(ids: string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id];
}

export function WalkthroughMediaTab({
  teamId,
  accessToken,
}: {
  teamId: string;
  accessToken: string;
}) {
  const [demoProject, setDemoProject] = useState<DemoProjectSetting | null>(null);
  const [manifest, setManifest] = useState<FeaturedDemoManifest | null>(null);
  const [config, setConfig] = useState<DemoWalkthroughConfig>({
    timelineFrameIds: [],
    clipFrameIds: [],
    referenceCastIds: [],
  });
  const [timelineStart, setTimelineStart] = useState(0);
  const [timelineEnd, setTimelineEnd] = useState(0);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  const frames = useMemo(() => manifest?.timeline ?? [], [manifest]);
  const cast = useMemo(() => manifest?.entities.cast ?? [], [manifest]);
  const videoFrames = useMemo(() => frames.filter((frame) => frame.videoUrl), [frames]);

  const loadConfiguration = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSavedMessage(null);
    try {
      const settingResult = await fetchDemoProjectSetting(teamId, { accessToken });
      const nextSetting = settingResult.demo_project;
      setDemoProject(nextSetting);
      if (!nextSetting) {
        setManifest(null);
        setConfig({ timelineFrameIds: [], clipFrameIds: [], referenceCastIds: [] });
        setTimelineStart(0);
        setTimelineEnd(0);
        return;
      }

      let lastError: Error | null = null;
      let nextManifest: FeaturedDemoManifest | null = null;
      for (const url of DEMO_MANIFEST_URLS) {
        try {
          const response = await fetch(url);
          if (!response.ok) throw new Error(`${url} HTTP ${response.status}`);
          nextManifest = await response.json() as FeaturedDemoManifest;
          break;
        } catch (err) {
          lastError = err as Error;
        }
      }
      if (!nextManifest) {
        throw lastError || new Error('Featured demo manifest unavailable');
      }
      setManifest(nextManifest);
      const nextConfig = mergeManifestFallback(nextSetting, nextManifest);
      setConfig(nextConfig);
      const indexes = nextConfig.timelineFrameIds
        .map((id) => nextManifest.timeline.findIndex((frame) => frame.id === id))
        .filter((index) => index >= 0);
      setTimelineStart(indexes.length ? Math.min(...indexes) : 0);
      setTimelineEnd(indexes.length ? Math.max(...indexes) : Math.max(0, nextManifest.timeline.length - 1));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load walkthrough configuration');
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    void loadConfiguration();
  }, [loadConfiguration]);

  const applyTimelineRange = useCallback((start: number, end: number) => {
    const min = Math.min(start, end);
    const max = Math.max(start, end);
    setTimelineStart(min);
    setTimelineEnd(max);
    setConfig((current) => ({
      ...current,
      timelineFrameIds: frames.slice(min, max + 1).map((frame) => frame.id),
    }));
    setSavedMessage(null);
  }, [frames]);

  const handleSave = useCallback(async () => {
    setSaving(true);
    setError(null);
    setSavedMessage(null);
    try {
      const result = await updateDemoProjectWalkthroughConfig(teamId, config, { accessToken });
      setDemoProject(result.demo_project);
      setSavedMessage('Walkthrough media selections saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save walkthrough configuration');
    } finally {
      setSaving(false);
    }
  }, [accessToken, config, teamId]);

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
          <p>Select which project frames, clips, and cast references appear in the public walkthrough blocks.</p>
        </div>
        <div className="team-console-usage-header-controls">
          <button className="team-console-usage-refresh" type="button" onClick={() => void loadConfiguration()} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
          <button className="team-console-usage-refresh is-primary" type="button" onClick={() => void handleSave()} disabled={saving || loading || !manifest}>
            <Save size={14} />
            {saving ? 'Saving…' : 'Save selections'}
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
            <h3>{manifest?.title || demoProject?.title || demoProject?.project_id || 'Featured demo'}</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              {demoProject?.source_type?.replace('_', ' ')} · {manifest?.projectPath || demoProject?.project_path}
            </p>
          </div>
          <span className="team-console-badge" style={{ background: 'rgba(14,165,233,0.12)', color: '#0369a1' }}>
            {frames.length} frames
          </span>
        </div>
      </section>

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Timeline block</p>
            <h3>Frame range</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Choose the contiguous storyboard range shown in the landing timeline.
            </p>
          </div>
        </div>
        <div className="team-console-walkthrough-range-grid">
          <label>
            Start frame
            <input
              type="range"
              min={0}
              max={Math.max(0, frames.length - 1)}
              value={timelineStart}
              onChange={(event) => applyTimelineRange(Number(event.target.value), timelineEnd)}
              disabled={frames.length === 0}
            />
            <span>{frames[timelineStart]?.label || 'No frames'}</span>
          </label>
          <label>
            End frame
            <input
              type="range"
              min={0}
              max={Math.max(0, frames.length - 1)}
              value={timelineEnd}
              onChange={(event) => applyTimelineRange(timelineStart, Number(event.target.value))}
              disabled={frames.length === 0}
            />
            <span>{frames[timelineEnd]?.label || 'No frames'}</span>
          </label>
        </div>
        <div className="team-console-walkthrough-frame-grid">
          {frames.map((frame) => {
            const selected = config.timelineFrameIds.includes(frame.id);
            return (
              <button
                className={`team-console-walkthrough-media-card ${selected ? 'is-selected' : ''}`.trim()}
                type="button"
                key={frame.id}
                onClick={() => {
                  setConfig((current) => ({
                    ...current,
                    timelineFrameIds: toggleId(current.timelineFrameIds, frame.id),
                  }));
                  setSavedMessage(null);
                }}
              >
                {thumbnailForFrame(frame) ? <img src={thumbnailForFrame(frame) || ''} alt="" /> : <Film size={18} />}
                <strong>{frame.label}</strong>
                <span>{frame.beat || `${Math.round(frame.duration || 4)}s`}</span>
              </button>
            );
          })}
        </div>
      </section>

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Clip playback</p>
            <h3>Video clips</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Select the generated clips that auto-play in the walkthrough video block.
            </p>
          </div>
        </div>
        <div className="team-console-walkthrough-frame-grid">
          {videoFrames.length ? videoFrames.map((frame) => {
            const selected = config.clipFrameIds.includes(frame.id);
            return (
              <button
                className={`team-console-walkthrough-media-card ${selected ? 'is-selected' : ''}`.trim()}
                type="button"
                key={`clip-${frame.id}`}
                onClick={() => {
                  setConfig((current) => ({
                    ...current,
                    clipFrameIds: toggleId(current.clipFrameIds, frame.id),
                  }));
                  setSavedMessage(null);
                }}
              >
                {thumbnailForFrame(frame) ? <img src={thumbnailForFrame(frame) || ''} alt="" /> : <Film size={18} />}
                <strong>{frame.label}</strong>
                <span>{frame.videoPath || 'Generated clip'}</span>
              </button>
            );
          }) : (
            <div className="team-console-usage-empty">
              <Film size={20} />
              <p>No generated clips are available on this demo project yet.</p>
            </div>
          )}
        </div>
      </section>

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">Reference block</p>
            <h3>Cast references</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              The first selected cast member becomes the dragged-and-dropped image; following selections render as generated references.
            </p>
          </div>
        </div>
        <div className="team-console-walkthrough-cast-grid">
          {cast.map((entity) => {
            const selected = config.referenceCastIds.includes(entity.id);
            const firstSelected = config.referenceCastIds[0] === entity.id;
            return (
              <button
                className={`team-console-walkthrough-media-card ${selected ? 'is-selected' : ''}`.trim()}
                type="button"
                key={entity.id}
                onClick={() => {
                  setConfig((current) => ({
                    ...current,
                    referenceCastIds: toggleId(current.referenceCastIds, entity.id),
                  }));
                  setSavedMessage(null);
                }}
              >
                {thumbnailForEntity(entity) ? <img src={thumbnailForEntity(entity) || ''} alt="" /> : <Users size={18} />}
                <strong>{entity.name}</strong>
                <span>{firstSelected ? 'Dragged image' : entity.imageKind === 'reference' ? 'Reference' : entity.role || 'Cast'}</span>
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
