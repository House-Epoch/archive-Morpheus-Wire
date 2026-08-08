import { useCallback, useEffect, useState } from 'react';
import { Archive, Download, FileText, Film, RefreshCw } from 'lucide-react';
import API from '../services/api';
import { useMorpheusStore } from '../store';
import type { WorkspaceOutput, WorkspaceOutputItem } from '../types';

// Stage 6 Output tab — renders the workspace_output read model: every
// deliverable the active scope mix can produce (final video, clips zip,
// frame images zip, comic pages zip + PDF), grouped by output form.
// Unavailable items stay visible as pending rows so the user sees what is
// still coming instead of a silently shorter list.

const FORM_LABELS: Record<WorkspaceOutputItem['form'], string> = {
  video: 'Video',
  comic: 'Comic',
  images: 'Images',
  reference: 'Reference',
};

// Scope deliverables first, then the reference material every project has.
const FORM_ORDER: Array<WorkspaceOutputItem['form']> = ['video', 'comic', 'images', 'reference'];

function itemIcon(item: WorkspaceOutputItem) {
  if (item.kind === 'video') return <Film size={16} />;
  if (item.kind === 'document') return <FileText size={16} />;
  return <Archive size={16} />;
}

function sanitizeFilename(value: string): string {
  const sanitized = value
    .trim()
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '');
  return sanitized || 'morpheus-output';
}

export function OutputTab() {
  const { currentProject } = useMorpheusStore();
  const projectId = currentProject?.id ?? null;
  const [output, setOutput] = useState<WorkspaceOutput | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const fetchOutput = useCallback(async () => {
    if (!projectId) return;
    setIsLoading(true);
    setLoadError(null);
    try {
      setOutput(await API.output.get(projectId));
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Could not load your files. Try again.');
    } finally {
      setIsLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void fetchOutput();
  }, [fetchOutput]);

  const handleDownload = async (item: WorkspaceOutputItem) => {
    if (!item.url || downloadingId) return;
    setDownloadError(null);
    setDownloadingId(item.id);
    try {
      const response = await fetch(item.url);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const extension = item.kind === 'archive' ? 'zip' : item.kind === 'document' ? 'pdf' : 'mp4';
      const anchor = document.createElement('a');
      anchor.href = objectUrl;
      anchor.download = `${sanitizeFilename(`${currentProject?.name || 'morpheus'}-${item.id}`)}.${extension}`;
      anchor.rel = 'noopener';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
      console.error('Failed to download output:', error);
      setDownloadError(error instanceof Error ? error.message : 'Could not download that file. Try again.');
    } finally {
      setDownloadingId(null);
    }
  };

  if (!projectId) {
    return null;
  }

  const groups = FORM_ORDER
    .map((form) => ({
      form,
      items: (output?.outputs || []).filter((item) => item.form === form),
    }))
    .filter((group) => group.items.length > 0);

  return (
    <div data-testid="output-tab" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <h3 style={{ margin: 0, fontSize: '15px' }}>Your files</h3>
          <p style={{ margin: '4px 0 0', fontSize: '12px', color: 'var(--text-secondary)' }}>
            Deliverables for the active scope{(output?.scopes.length ?? 0) === 1 ? '' : 's'}
            {output?.scopes.length ? `: ${output.scopes.join(', ')}` : ''}.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => {
            void fetchOutput();
          }}
          disabled={isLoading}
          style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
        >
          <RefreshCw size={13} />
          {isLoading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {loadError ? (
        <div role="alert" style={{ fontSize: '13px', color: 'var(--error, #f87171)' }}>
          {loadError}
        </div>
      ) : null}
      {downloadError ? (
        <div role="alert" style={{ fontSize: '13px', color: 'var(--error, #f87171)' }}>
          {downloadError}
        </div>
      ) : null}

      {groups.length === 0 && !isLoading && !loadError ? (
        <div
          style={{
            padding: '20px',
            background: 'var(--bg-secondary)',
            borderRadius: '10px',
            border: '1px solid var(--border-subtle)',
            textAlign: 'center',
            color: 'var(--text-secondary)',
            fontSize: '13px',
          }}
        >
          No outputs are available yet. Finish rendering to unlock downloads here.
        </div>
      ) : null}

      {groups.map((group) => (
        <section key={group.form} style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <h4 style={{ margin: 0, fontSize: '12px', textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-secondary)' }}>
            {FORM_LABELS[group.form]}
          </h4>
          {group.items.map((item) => (
            <div
              key={item.id}
              data-testid={`output-item-${item.id}`}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
                padding: '12px 14px',
                background: 'var(--bg-secondary)',
                borderRadius: '10px',
                border: '1px solid var(--border-subtle)',
                opacity: item.available ? 1 : 0.6,
              }}
            >
              <span aria-hidden="true" style={{ display: 'inline-flex', color: 'var(--text-secondary)' }}>
                {itemIcon(item)}
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <strong style={{ fontSize: '13px' }}>{item.label}</strong>
                {typeof item.count === 'number' && item.count > 0 ? (
                  <span style={{ marginLeft: '6px', fontSize: '12px', color: 'var(--text-secondary)' }}>
                    ({item.count})
                  </span>
                ) : null}
                <p style={{ margin: '2px 0 0', fontSize: '12px', color: 'var(--text-secondary)' }}>
                  {item.error ? `Export failed: ${item.error}` : item.description}
                </p>
              </div>
              {item.available && item.url ? (
                <button
                  type="button"
                  className="btn-accent"
                  onClick={() => {
                    void handleDownload(item);
                  }}
                  disabled={downloadingId !== null}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', whiteSpace: 'nowrap' }}
                >
                  <Download size={14} />
                  {downloadingId === item.id ? 'Preparing…' : 'Download'}
                </button>
              ) : (
                <span style={{ fontSize: '12px', color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
                  {item.error ? 'Failed' : 'Pending'}
                </span>
              )}
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}
