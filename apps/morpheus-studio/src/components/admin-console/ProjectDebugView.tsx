import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  Bug,
  Download,
  FileText,
  Image as ImageIcon,
  Loader2,
  RefreshCw,
  Settings2,
} from 'lucide-react';
import {
  fetchProjectDebug,
  fetchProjectDebugStage,
  formatUsd,
  generateProjectReport,
  updateProjectDebugSettings,
  type DebugAssetRow,
  type DebugMediaRole,
  type DebugStageSummary,
  type LedgerRow,
  type ProjectDebugOverview,
  type ProjectDebugStageDetail,
} from '../../lib/adminConsoleApi';

type StageTabId = 'frames' | 'ledger' | 'processes' | 'media' | 'io' | 'errors' | 'graph';

const STAGE_TABS: { id: StageTabId; label: string }[] = [
  { id: 'frames', label: 'Frames' },
  { id: 'ledger', label: 'Generation ledger' },
  { id: 'processes', label: 'Processes' },
  { id: 'media', label: 'Media browser' },
  { id: 'io', label: 'IO log' },
  { id: 'errors', label: 'Errors' },
  { id: 'graph', label: 'Graph data' },
];

function stageStatusClass(status: string): string {
  switch (status) {
    case 'active':
      return 'is-active-stage';
    case 'complete':
      return 'is-complete';
    case 'errored':
      return 'is-errored';
    default:
      return 'is-pending';
  }
}

function formatWhen(value: string | null | undefined): string {
  if (!value) return '—';
  try {
    return new Date(value).toLocaleString();
  } catch {
    return String(value);
  }
}

function formatLatency(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

function JsonBlock({ value }: { value: unknown }) {
  if (value == null) return null;
  let text: string;
  try {
    text = JSON.stringify(value, null, 2);
  } catch {
    text = String(value);
  }
  return <pre className="admin-console-io-json">{text}</pre>;
}

function LedgerInputStrip({ row }: { row: LedgerRow }) {
  if (!row.inputs.length) {
    return <span className="admin-console-ledger-noinputs">no input images</span>;
  }
  return (
    <div className="admin-console-ledger-inputs">
      {row.inputs.map((input, index) => (
        <button
          key={`${row.id}-in-${index}`}
          type="button"
          className={`admin-console-ledger-input ${input.dropped ? 'is-dropped' : ''}`.trim()}
          title={`${input.kind || 'ref'} · ${input.source || input.label}${input.dropped ? ' (DROPPED from request)' : ''}`}
          onClick={() => {
            if (input.url) window.open(input.url, '_blank', 'noopener');
          }}
        >
          {input.thumb_url ? (
            <img src={input.thumb_url} alt={input.label} loading="lazy" />
          ) : (
            <span className="admin-console-ledger-input-placeholder">
              <ImageIcon size={14} />
            </span>
          )}
          <span className="admin-console-ledger-input-label">
            <strong>{input.dropped ? '✕' : input.position}</strong> {input.label}
          </span>
        </button>
      ))}
    </div>
  );
}

type MediaFilterId = 'all' | DebugMediaRole;

const MEDIA_FILTERS: { id: MediaFilterId; label: string; role?: DebugMediaRole }[] = [
  { id: 'all', label: 'All' },
  { id: 'build_up', label: '3D build-up', role: 'build_up' },
  { id: 'photo_grid', label: 'Photo grid', role: 'photo_grid' },
  { id: 'variant', label: 'Variants', role: 'variant' },
  { id: 'cast', label: 'Cast', role: 'cast' },
  { id: 'prop', label: 'Props', role: 'prop' },
  { id: 'other', label: 'Other', role: 'other' },
];

function mediaRoleBadge(role: string | undefined): string {
  switch (role) {
    case 'build_up':
      return '3D build-up';
    case 'photo_grid':
      return 'Photo grid';
    case 'variant':
      return 'Variant';
    case 'cast':
      return 'Cast';
    case 'prop':
      return 'Prop';
    default:
      return 'Asset';
  }
}

function assetRole(asset: DebugAssetRow): string {
  if (asset.media_role) return asset.media_role;
  const path = (asset.logical_path || '').replace(/\\/g, '/').toLowerCase();
  if (path.includes('/rough_location_') || path.startsWith('locations/rough_location_')) {
    return 'build_up';
  }
  if (path.startsWith('locations/primary/') || /locations\/(?!rough_location_)[^/]+_grid\./.test(path)) {
    return 'photo_grid';
  }
  if (path.startsWith('locations/variants/')) return 'variant';
  if (path.startsWith('cast/')) return 'cast';
  if (path.startsWith('props/')) return 'prop';
  return 'other';
}

function MediaBrowser({
  assets,
  mediaSummary,
  stageIndex,
}: {
  assets: DebugAssetRow[];
  mediaSummary?: ProjectDebugStageDetail['media_summary'];
  stageIndex?: number;
}) {
  const counts = useMemo(() => {
    const base = {
      all: assets.length,
      build_up: 0,
      photo_grid: 0,
      variant: 0,
      cast: 0,
      prop: 0,
      other: 0,
    };
    if (mediaSummary) {
      base.build_up = mediaSummary.build_up ?? 0;
      base.photo_grid = mediaSummary.photo_grid ?? 0;
      base.variant = mediaSummary.variant ?? 0;
      base.cast = mediaSummary.cast ?? 0;
      base.prop = mediaSummary.prop ?? 0;
      base.other = mediaSummary.other ?? 0;
      base.all = mediaSummary.total ?? assets.length;
      return base;
    }
    for (const asset of assets) {
      const role = assetRole(asset) as keyof typeof base;
      if (role !== 'all' && role in base) base[role] += 1;
    }
    return base;
  }, [assets, mediaSummary]);

  const defaultFilter: MediaFilterId =
    stageIndex === 4 && counts.build_up > 0 ? 'build_up' : 'all';
  const [filter, setFilter] = useState<MediaFilterId>(defaultFilter);

  const visibleFilters = MEDIA_FILTERS.filter((f) => {
    if (f.id === 'all') return true;
    return (counts[f.id as keyof typeof counts] ?? 0) > 0;
  });

  const filtered = useMemo(() => {
    if (filter === 'all') return assets;
    return assets.filter((asset) => assetRole(asset) === filter);
  }, [assets, filter]);

  if (!assets.length) {
    return <p className="admin-console-usage-empty">No stored assets for this stage.</p>;
  }

  return (
    <div className="admin-console-media-browser">
      {stageIndex === 4 ? (
        <p className="admin-console-media-hint">
          Phase 4 location media — <strong>3D build-up</strong> is the solid-lit Media3D
          skeleton (<code>rough_location_*_grid.png</code>), matching Studio’s
          “1 · 3D spatial build-up”. Photo grid is the final photographic composite.
        </p>
      ) : null}
      <div className="admin-console-media-filters" role="tablist" aria-label="Media role filter">
        {visibleFilters.map((f) => {
          const count = counts[f.id as keyof typeof counts] ?? 0;
          return (
            <button
              key={f.id}
              type="button"
              role="tab"
              aria-selected={filter === f.id}
              className={`admin-console-media-filter ${filter === f.id ? 'is-active' : ''}${
                f.id === 'build_up' ? ' is-buildup' : ''
              }`}
              onClick={() => setFilter(f.id)}
            >
              {f.label}
              <span className="admin-console-media-filter-count">{count}</span>
            </button>
          );
        })}
      </div>
      {filtered.length ? (
        <div className="admin-console-media-grid">
          {filtered.map((asset) => {
            const role = assetRole(asset);
            const label = asset.display_label || asset.file_name || asset.logical_path;
            const isImage = (asset.content_type || '').startsWith('image/')
              || /\.(png|jpe?g|webp|gif)$/i.test(asset.logical_path || '');
            return (
              <button
                key={asset.id}
                type="button"
                className={`admin-console-media-cell role-${role}`}
                title={asset.logical_path}
                onClick={() => {
                  if (asset.url) window.open(asset.url, '_blank', 'noopener');
                }}
              >
                <span className={`admin-console-media-role-badge role-${role}`}>
                  {mediaRoleBadge(role)}
                </span>
                {asset.thumb_url && isImage ? (
                  <img src={asset.thumb_url} alt={label} loading="lazy" />
                ) : (
                  <span className="admin-console-ledger-input-placeholder"><FileText size={18} /></span>
                )}
                <span className="admin-console-media-cell-label">{label}</span>
                <span className="admin-console-media-cell-path">{asset.logical_path}</span>
              </button>
            );
          })}
        </div>
      ) : (
        <p className="admin-console-usage-empty">No assets in this filter.</p>
      )}
    </div>
  );
}

function LedgerTable({ rows }: { rows: LedgerRow[] }) {
  const [openIo, setOpenIo] = useState<string | null>(null);
  const [openPrompt, setOpenPrompt] = useState<string | null>(null);
  if (!rows.length) {
    return <p className="admin-console-usage-empty">No generation calls recorded for this stage.</p>;
  }
  return (
    <div className="admin-console-jobs-table-wrapper">
      <table className="admin-console-jobs-table admin-console-ledger-table">
        <thead>
          <tr>
            <th>Inputs (request order)</th>
            <th />
            <th>Assembled prompt (shared opt-in)</th>
            <th />
            <th>Output</th>
            <th>Model</th>
            <th>Latency</th>
            <th>Status</th>
            <th>IO</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <Fragment key={row.id}>
              <tr>
                <td><LedgerInputStrip row={row} /></td>
                <td className="admin-console-ledger-arrow"><ArrowRight size={14} /></td>
                <td className="admin-console-ledger-prompt">
                  {row.prompt_text ? (
                    <button
                      type="button"
                      className="admin-console-ledger-prompt-toggle"
                      onClick={() => setOpenPrompt(openPrompt === row.id ? null : row.id)}
                      title="Toggle full prompt"
                    >
                      {openPrompt === row.id
                        ? row.prompt_text
                        : `${row.prompt_text.slice(0, 220)}${row.prompt_text.length > 220 ? '…' : ''}`}
                    </button>
                  ) : (
                    <span className="admin-console-ledger-noinputs">prompt not recorded</span>
                  )}
                  {row.error_message ? (
                    <div className="admin-console-ledger-error">⚠ {row.error_type}: {row.error_message}</div>
                  ) : null}
                </td>
                <td className="admin-console-ledger-arrow"><ArrowRight size={14} /></td>
                <td>
                  {row.output_thumb_url ? (
                    <button
                      type="button"
                      className="admin-console-ledger-output"
                      onClick={() => {
                        if (row.output_url) window.open(row.output_url, '_blank', 'noopener');
                      }}
                      title={row.output_asset_path || ''}
                    >
                      <img src={row.output_thumb_url} alt={row.output_asset_path || 'output'} loading="lazy" />
                      <span>{row.output_asset_path}</span>
                    </button>
                  ) : (
                    <span className="admin-console-ledger-noinputs">{row.output_asset_path || '—'}</span>
                  )}
                </td>
                <td>{row.model || row.api_name || row.provider}</td>
                <td>{formatLatency(row.latency_ms)}</td>
                <td>
                  <span className={`admin-console-status admin-console-status-${row.success ? 'succeeded' : 'failed'}`}>
                    {row.success ? 'ok' : (row.error_type || `http ${row.status_code ?? '?'}`)}
                  </span>
                </td>
                <td>
                  <button
                    type="button"
                    className="admin-console-back"
                    onClick={() => setOpenIo(openIo === row.id ? null : row.id)}
                  >
                    {openIo === row.id ? 'hide' : 'view'}
                  </button>
                </td>
              </tr>
              {openIo === row.id ? (
                <tr>
                  <td colSpan={9}>
                    <div className="admin-console-ledger-io">
                      <p className="admin-console-eyebrow">Request</p>
                      {row.request_payload ? <JsonBlock value={row.request_payload} /> : (
                        <p className="admin-console-usage-empty">
                          {row.raw_payload_captured
                            ? 'Payload capture requires a super-admin session.'
                            : 'Exact IO was not retained. The user must opt in to Share project data.'}
                        </p>
                      )}
                      <p className="admin-console-eyebrow">Response</p>
                      {row.response_payload ? <JsonBlock value={row.response_payload} /> : null}
                      <p className="admin-console-ledger-meta">
                        job {row.job_key || '—'} · correlation {row.correlation_id || '—'} · {formatWhen(row.created_at)}
                      </p>
                    </div>
                  </td>
                </tr>
              ) : null}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StageDetailPanel({
  detail,
  tab,
  onTab,
  onLoadMoreIo,
  ioLoading,
}: {
  detail: ProjectDebugStageDetail;
  tab: StageTabId;
  onTab: (tab: StageTabId) => void;
  onLoadMoreIo: () => void;
  ioLoading: boolean;
}) {
  const visibleTabs = STAGE_TABS.filter((t) => {
    if (t.id === 'graph') return detail.graph != null;
    if (t.id === 'frames') return detail.frames != null;
    return true;
  });
  const activeTab = visibleTabs.some((t) => t.id === tab) ? tab : visibleTabs[0].id;
  return (
    <div className="admin-console-card admin-console-card-wide">
      <div className="admin-console-section-tabs">
        {visibleTabs.map((t) => (
          <button
            key={t.id}
            type="button"
            className={activeTab === t.id ? 'is-active' : ''}
            onClick={() => onTab(t.id)}
          >
            {t.label}
            {t.id === 'frames' ? ` (${detail.frames?.length ?? 0})` : ''}
            {t.id === 'ledger' ? ` (${detail.ledger.length})` : ''}
            {t.id === 'io' ? ` (${detail.io.total})` : ''}
            {t.id === 'errors' ? ` (${detail.events.length})` : ''}
            {t.id === 'media' ? ` (${detail.assets.length})` : ''}
          </button>
        ))}
      </div>

      {activeTab === 'frames' && detail.frames ? (
        detail.frames.length ? (
          <div className="admin-console-jobs-table-wrapper">
            <table className="admin-console-jobs-table">
              <thead>
                <tr>
                  <th>Output</th><th>Frame</th><th>Generation</th><th>Agent runs</th>
                  <th>Video</th><th>Stored</th>
                </tr>
              </thead>
              <tbody>
                {detail.frames.map((frame) => (
                  <tr key={frame.frame_id}>
                    <td>
                      {frame.image_thumb_url ? (
                        <button
                          type="button"
                          className="admin-console-ledger-output"
                          onClick={() => {
                            if (frame.image_url) window.open(frame.image_url, '_blank', 'noopener');
                          }}
                          title={frame.image_path || ''}
                        >
                          <img src={frame.image_thumb_url} alt={frame.frame_id} loading="lazy" />
                        </button>
                      ) : (
                        <span className="admin-console-ledger-noinputs">no stored image</span>
                      )}
                    </td>
                    <td>
                      <strong>{frame.frame_id}</strong>
                      <div className="admin-console-ledger-meta">{frame.image_path || '—'}</div>
                    </td>
                    <td>
                      {frame.generation ? (
                        <>
                          <span className={`admin-console-status admin-console-status-${frame.generation.success ? 'succeeded' : 'failed'}`}>
                            {frame.generation.success ? 'ok' : frame.generation.error_type || 'failed'}
                          </span>
                          <div className="admin-console-ledger-meta">
                            {frame.generation.model || '—'} · {formatLatency(frame.generation.latency_ms)}
                            {frame.generation.prompt_recorded ? ' · prompt recorded' : ''}
                          </div>
                        </>
                      ) : (
                        <span className="admin-console-ledger-noinputs">IO expired / not recorded</span>
                      )}
                    </td>
                    <td>
                      {frame.agent_run_count}
                      {frame.failed_agent_runs ? (
                        <span className="admin-console-ledger-error"> ({frame.failed_agent_runs} failed)</span>
                      ) : null}
                    </td>
                    <td>
                      {frame.video_url ? (
                        <button
                          type="button"
                          className="admin-console-back"
                          onClick={() => window.open(frame.video_url!, '_blank', 'noopener')}
                        >
                          play clip
                        </button>
                      ) : '—'}
                    </td>
                    <td>{formatWhen(frame.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-console-usage-empty">No stored frames for this project yet.</p>
      ) : null}

      {activeTab === 'ledger' ? <LedgerTable rows={detail.ledger} /> : null}

      {activeTab === 'processes' ? (
        detail.processes.length ? (
          <div className="admin-console-jobs-table-wrapper">
            <table className="admin-console-jobs-table">
              <thead>
                <tr>
                  <th>Type</th><th>Process</th><th>Model / handler</th><th>Frame</th>
                  <th>Usage / cost</th><th>Status</th><th>Duration</th><th>When</th>
                </tr>
              </thead>
              <tbody>
                {detail.processes.map((p) => (
                  <tr key={`${p.kind}-${p.id}`}>
                    <td>{p.kind === 'agent_run' ? 'agent' : p.kind === 'token_usage' ? 'meter' : 'job'}</td>
                    <td>
                      {p.label || '—'}
                      {p.error_message ? (
                        <div className="admin-console-ledger-error">⚠ {p.error_type}: {p.error_message}</div>
                      ) : null}
                      {p.prompt_version_hash ? (
                        <div className="admin-console-ledger-meta">prompt {p.prompt_version_hash}</div>
                      ) : null}
                    </td>
                    <td>{p.model || p.handler || p.provider || '—'}</td>
                    <td>{p.frame_id || p.asset_id || p.beat_id || '—'}</td>
                    <td>
                      {typeof p.total_tokens === 'number'
                        ? `${p.total_tokens.toLocaleString()} tok · ${formatUsd(p.cost_usd ?? p.estimated_cost_usd ?? 0, 6)} ${p.cost_source === 'invoice_reconciled' ? 'invoice reconciled' : p.cost_source === 'provider_reported' ? 'provider charged' : p.cost_source === 'rate_card_estimate' ? 'estimated' : 'unpriced'}`
                        : p.token_usage && typeof p.token_usage === 'object'
                          ? `${Number(p.token_usage.input_tokens || 0) + Number(p.token_usage.output_tokens || 0)} tok`
                          : '—'}
                    </td>
                    <td>
                      <span className={`admin-console-status admin-console-status-${p.status === 'succeeded' || p.status === 'completed' ? 'succeeded' : p.status === 'failed' ? 'failed' : 'running'}`}>
                        {p.status || '—'}{p.parse_success === false ? ' · parse✕' : ''}
                      </span>
                    </td>
                    <td>{formatLatency(p.duration_ms ?? p.latency_ms)}</td>
                    <td>{formatWhen(p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="admin-console-usage-empty">No processes recorded for this stage.</p>
      ) : null}

      {activeTab === 'media' ? (
        <MediaBrowser
          key={`${detail.stage?.index ?? 'unknown'}:${detail.assets.length}:${detail.assets[0]?.id ?? ''}`}
          assets={detail.assets}
          mediaSummary={detail.media_summary}
          stageIndex={detail.stage?.index}
        />
      ) : null}

      {activeTab === 'io' ? (
        <>
          {detail.io.rows.length ? (
            <div className="admin-console-jobs-table-wrapper">
              <table className="admin-console-jobs-table">
                <thead>
                  <tr>
                    <th>When</th><th>Provider</th><th>API</th><th>Status</th>
                    <th>Latency</th><th>Error</th><th>Correlation</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.io.rows.map((row) => (
                    <tr key={row.id}>
                      <td>{formatWhen(row.created_at)}</td>
                      <td>{row.provider}</td>
                      <td>{row.api_name || row.endpoint || '—'}</td>
                      <td>
                        <span className={`admin-console-status admin-console-status-${row.success ? 'succeeded' : 'failed'}`}>
                          {row.status_code ?? (row.success ? 'ok' : 'err')}
                        </span>
                      </td>
                      <td>{formatLatency(row.latency_ms)}</td>
                      <td>{row.error_type || '—'}</td>
                      <td className="admin-console-ledger-meta">{row.correlation_id || row.job_key || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="admin-console-usage-empty">No API calls recorded for this stage.</p>}
          {detail.io.rows.length + detail.io.offset < detail.io.total ? (
            <button type="button" className="admin-console-back" onClick={onLoadMoreIo} disabled={ioLoading}>
              {ioLoading ? 'Loading…' : `Load more (${detail.io.total - detail.io.offset - detail.io.rows.length} remaining)`}
            </button>
          ) : null}
        </>
      ) : null}

      {activeTab === 'errors' ? (
        detail.events.length ? (
          <div className="admin-console-permission-table">
            {detail.events.map((event) => (
              <div key={event.id} className="admin-console-permission-row">
                <div>
                  <strong>[{event.level}] {event.event}</strong>
                  <p>{event.message || event.error_type || '—'}</p>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span className={`admin-console-status admin-console-status-${event.resolved_at ? 'succeeded' : 'failed'}`}>
                    {event.resolved_at ? 'resolved' : 'open'}{(event.repeat_count || 1) > 1 ? ` ×${event.repeat_count}` : ''}
                  </span>
                  <p className="admin-console-ledger-meta">{formatWhen(event.created_at)}</p>
                </div>
              </div>
            ))}
          </div>
        ) : <p className="admin-console-usage-empty">No events recorded for this stage.</p>
      ) : null}

      {activeTab === 'graph' && detail.graph ? (
        <div>
          <p className="admin-console-eyebrow">Snapshots</p>
          <JsonBlock value={detail.graph.snapshots} />
          <p className="admin-console-eyebrow">Recent graph ops</p>
          <JsonBlock value={detail.graph.recent_ops} />
        </div>
      ) : null}
    </div>
  );
}

export function ProjectDebugView({
  teamId,
  accessToken,
  projectId,
  projectName,
  onBack,
}: {
  teamId: string;
  accessToken: string;
  projectId: string;
  projectName?: string;
  onBack: () => void;
}) {
  const [overview, setOverview] = useState<ProjectDebugOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedStage, setSelectedStage] = useState<number | null>(null);
  const [stageDetail, setStageDetail] = useState<ProjectDebugStageDetail | null>(null);
  const [stageLoading, setStageLoading] = useState(false);
  const [ioLoading, setIoLoading] = useState(false);
  const [stageTab, setStageTab] = useState<StageTabId>('frames');
  const [reportBusy, setReportBusy] = useState(false);
  const [reportMessage, setReportMessage] = useState<string | null>(null);
  const [settingsBusy, setSettingsBusy] = useState(false);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchProjectDebug(teamId, projectId, { accessToken });
      setOverview(data);
      setError(null);
      setSelectedStage((current) => {
        if (current != null) return current;
        if (data.active_phase != null) return data.active_phase;
        const errored = data.stages.find((s) => s.status === 'errored');
        if (errored) return errored.index;
        const lastActive = [...data.stages].reverse().find((s) => s.status !== 'pending');
        return lastActive ? lastActive.index : 0;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load project debug data');
    } finally {
      setLoading(false);
    }
  }, [teamId, projectId, accessToken]);

  useEffect(() => {
    setLoading(true);
    setOverview(null);
    setSelectedStage(null);
    setStageDetail(null);
    void loadOverview();
  }, [loadOverview]);

  // Light auto-refresh while the pipeline is running.
  useEffect(() => {
    if (!overview || overview.active_phase == null) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return;
      void loadOverview();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [overview, loadOverview]);

  const loadStage = useCallback(
    async (stage: number, offset = 0, append = false) => {
      if (append) setIoLoading(true);
      else setStageLoading(true);
      try {
        const detail = await fetchProjectDebugStage(teamId, projectId, stage, {
          accessToken,
          limit: 100,
          offset,
        });
        setStageDetail((current) => {
          if (append && current && current.stage.index === stage) {
            return {
              ...detail,
              io: { ...detail.io, rows: [...current.io.rows, ...detail.io.rows] },
            };
          }
          return detail;
        });
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load stage detail');
      } finally {
        setStageLoading(false);
        setIoLoading(false);
      }
    },
    [teamId, projectId, accessToken],
  );

  useEffect(() => {
    if (selectedStage != null) void loadStage(selectedStage);
  }, [selectedStage, loadStage]);

  const stageByIndex = useMemo(() => {
    const map = new Map<number, DebugStageSummary>();
    overview?.stages.forEach((s) => map.set(s.index, s));
    return map;
  }, [overview]);

  const runPrivacyAction = async (action: 'suppress_capture' | 'purge_improvement_samples') => {
    if (!overview || settingsBusy) return;
    setSettingsBusy(true);
    try {
      const { settings } = await updateProjectDebugSettings(
        teamId,
        projectId,
        { [action]: true },
        { accessToken },
      );
      setOverview((current) => (current ? { ...current, settings } : current));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update debug settings');
    } finally {
      setSettingsBusy(false);
    }
  };

  const exportReport = async () => {
    if (reportBusy) return;
    setReportBusy(true);
    setReportMessage(null);
    try {
      const result = await generateProjectReport(teamId, projectId, { accessToken });
      if (result.download_url) {
        window.open(result.download_url, '_blank', 'noopener');
        setReportMessage(`Report generated (${Math.round(result.pdf_size_bytes / 1024)} KB).`);
      } else {
        setReportMessage('Report stored — download it from the Reports tab.');
      }
    } catch (err) {
      setReportMessage(err instanceof Error ? err.message : 'Report generation failed');
    } finally {
      setReportBusy(false);
    }
  };

  if (loading && !overview) {
    return (
      <div className="admin-console-card">
        <Loader2 size={16} className="admin-console-usage-refresh is-spinning" /> Loading project debug view…
      </div>
    );
  }
  if (!overview) {
    return (
      <div className="admin-console-card admin-console-card-error">
        {error || 'Project debug data unavailable.'}
        <div style={{ marginTop: 8 }}>
          <button type="button" className="admin-console-back" onClick={onBack}>
            <ArrowLeft size={14} /> All projects
          </button>
        </div>
      </div>
    );
  }

  const project = overview.project;
  return (
    <div className="admin-console-usage-hub">
      <button type="button" className="admin-console-back" onClick={onBack}>
        <ArrowLeft size={14} /> All projects
      </button>

      <header className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Project debug view</p>
          <h3><Bug size={16} /> {project.name || projectName || project.id}</h3>
          <p>
            {project.owner_email || project.owner_user_id || 'unknown owner'} · {project.status} ·
            {' '}created {formatWhen(project.created_at)} · {formatUsd(overview.totals.cost_usd, 4)} recorded API cost
            {typeof overview.totals.token_count === 'number' ? ` · ${overview.totals.token_count.toLocaleString()} tokens` : ''}
            {typeof overview.totals.unattributed_cost_usd === 'number' && overview.totals.unattributed_cost_usd > 0
              ? ` · ${formatUsd(overview.totals.unattributed_cost_usd, 4)} unattributed`
              : ''}
            {' '} · Share project data <strong>{overview.settings.improvement_capture_active ? 'USER OPTED IN' : 'OFF'}</strong> ·
            {' '}{overview.settings.improvement_sample_count} sample(s), {overview.settings.improvement_retention_days}-day maximum
            {typeof overview.totals.provider_reported_cost_calls === 'number'
              ? ` · ${overview.totals.provider_reported_cost_calls} provider-charged / ${overview.totals.estimated_cost_calls ?? 0} estimated cost call(s)`
              : ''}
            {' '} · <strong>{overview.workflow.commits.length}</strong> transactional commit(s)
            {overview.workflow.anomalies.length ? ` · ${overview.workflow.anomalies.length} workflow anomaly(s)` : ''}
          </p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button
            type="button"
            className="admin-console-back"
            onClick={() => void runPrivacyAction('suppress_capture')}
            disabled={settingsBusy || !overview.settings.improvement_capture_active}
            title="Stop future shared project-data samples. Staff cannot enable user sharing."
          >
            <Settings2 size={14} /> Suppress capture
          </button>
          <button
            type="button"
            className="admin-console-back"
            onClick={() => void runPrivacyAction('purge_improvement_samples')}
            disabled={settingsBusy || overview.settings.improvement_sample_count < 1}
            title="Mark current improvement samples for immediate purge"
          >
            <Settings2 size={14} /> Purge samples
          </button>
          <button
            type="button"
            className="admin-console-usage-refresh"
            onClick={() => void loadOverview()}
            title="Refresh"
          >
            <RefreshCw size={14} />
          </button>
          <button
            type="button"
            className="admin-console-export-button"
            onClick={() => void exportReport()}
            disabled={reportBusy}
          >
            {reportBusy ? <Loader2 size={14} className="is-spinning" /> : <Download size={14} />}
            {reportBusy ? 'Generating…' : 'Export Full Report (PDF)'}
          </button>
        </div>
      </header>

      {error ? <div className="admin-console-usage-error">{error}</div> : null}
      {reportMessage ? <div className="admin-console-usage-empty is-success">{reportMessage}</div> : null}
      {overview.totals.io_rows_truncated ? (
        <div className="admin-console-usage-error">
          IO history exceeds the 5,000-row window — oldest calls are not shown.
        </div>
      ) : null}

      <div className="admin-console-stage-strip">
        {overview.stages.map((stage) => (
          <button
            key={stage.index}
            type="button"
            className={`admin-console-stage ${stageStatusClass(stage.status)} ${selectedStage === stage.index ? 'is-selected' : ''}`.trim()}
            onClick={() => {
              setSelectedStage(stage.index);
              setStageTab(stage.index === 5 || stage.index === 6 ? 'frames' : 'ledger');
            }}
          >
            <span className="admin-console-stage-n">{stage.index}</span>
            <span className="admin-console-stage-label">
              {stage.label}
              {stage.status === 'errored' ? ' ⚠' : stage.status === 'active' ? ' ▶' : ''}
            </span>
            <span className="admin-console-stage-meta">
              {stage.generation_count > 0 ? `${stage.generation_count} gen · ` : ''}
              {stage.api_call_count} calls
              {stage.token_call_count ? ` · ${stage.token_call_count} llm` : ''}
              {stage.token_count ? ` · ${stage.token_count.toLocaleString()} tok` : ''}
              {stage.error_count ? ` · ${stage.error_count} err` : ''}
            </span>
            <span className="admin-console-stage-meta">{formatUsd(stage.cost_usd, 2)}</span>
          </button>
        ))}
      </div>

      {selectedStage != null ? (
        <>
          <div className="admin-console-section-heading">
            <p className="admin-console-eyebrow">
              Stage {selectedStage} · {stageByIndex.get(selectedStage)?.label} —
              {' '}{stageByIndex.get(selectedStage)?.process_count ?? 0} processes ·
              {' '}{stageByIndex.get(selectedStage)?.api_call_count ?? 0} API calls ·
              {' '}{(stageByIndex.get(selectedStage)?.token_count ?? 0).toLocaleString()} tokens ·
              {' '}{formatUsd(stageByIndex.get(selectedStage)?.cost_usd ?? 0, 4)}
            </p>
          </div>
          {stageLoading && (!stageDetail || stageDetail.stage.index !== selectedStage) ? (
            <div className="admin-console-card">Loading stage detail…</div>
          ) : stageDetail && stageDetail.stage.index === selectedStage ? (
            <StageDetailPanel
              detail={stageDetail}
              tab={stageTab}
              onTab={setStageTab}
              ioLoading={ioLoading}
              onLoadMoreIo={() =>
                void loadStage(selectedStage, stageDetail.io.offset + stageDetail.io.rows.length, true)
              }
            />
          ) : null}
        </>
      ) : null}
    </div>
  );
}
