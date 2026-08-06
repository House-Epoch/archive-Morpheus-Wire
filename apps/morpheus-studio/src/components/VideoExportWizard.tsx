import { useEffect, useMemo, useRef, useState } from 'react';
import { Archive, BookOpen, Download, Film, X } from 'lucide-react';
import API, { backendConfig } from '../services/api';
import { useMorpheusStore } from '../store';

type ExportSourceOption = {
  id: string;
  label: string;
  title: string;
  description: string;
  extension: string;
  url: string;
  defaultFilename: string;
};

function resolveAssetUrl(url: string): string {
  if (/^(?:https?:)?\/\//i.test(url) || url.startsWith('blob:') || url.startsWith('data:')) {
    return url;
  }
  if (url.startsWith('/')) {
    return `${backendConfig.apiBaseUrl}${url}`;
  }
  return url;
}

function inferExtension(url: string): string {
  try {
    const pathname = new URL(resolveAssetUrl(url), backendConfig.apiBaseUrl).pathname;
    const filename = pathname.split('/').pop() || '';
    const ext = filename.includes('.') ? filename.split('.').pop() : '';
    return ext ? ext.toLowerCase() : 'mp4';
  } catch {
    return 'mp4';
  }
}

function sanitizeFilename(value: string): string {
  const sanitized = value
    .trim()
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/\s+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '');
  return sanitized || 'morpheus-export';
}

export function VideoExportWizard() {
  const {
    currentProject,
    reports,
    timelineFrames,
    storyboardFrames,
    isExportWizardOpen,
    setIsExportWizardOpen,
  } = useMorpheusStore();
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [filename, setFilename] = useState('');
  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const exportSources = useMemo<ExportSourceOption[]>(() => {
    const sources: ExportSourceOption[] = [];
    if (reports.finalExport) {
      const extension = inferExtension(reports.finalExport);
      sources.push({
        id: 'final-export',
        label: 'Final video',
        title: currentProject?.name || 'Final video',
        description: 'Full assembled program — every approved clip stitched in timeline order.',
        extension,
        url: reports.finalExport,
        defaultFilename: `${sanitizeFilename(currentProject?.name || 'morpheus')}-final-export.${extension}`,
      });
    }
    const clipCount = timelineFrames.filter((frame) => Boolean(frame.videoUrl)).length;
    if (currentProject && clipCount > 0) {
      sources.push({
        id: 'clips-zip',
        label: 'Individual clips ZIP',
        title: `${clipCount} rendered clip${clipCount === 1 ? '' : 's'}`,
        description: 'Every available timeline clip as separate files, plus a clip_index.json manifest.',
        extension: 'zip',
        url: API.video.downloadClipsZipUrl(currentProject.id),
        defaultFilename: `${sanitizeFilename(currentProject.name || currentProject.id)}-video-clips.zip`,
      });
    }
    const imageCount = storyboardFrames.filter((frame) => Boolean(frame.imageUrl || frame.thumbnailUrl)).length;
    if (currentProject && imageCount > 0) {
      sources.push({
        id: 'images-zip',
        label: 'Frame images + prompts ZIP',
        title: `${imageCount} frame image${imageCount === 1 ? '' : 's'}`,
        description: 'All approved frame images in story order, each paired with a .txt of its prompt, plus a frame_index.json manifest.',
        extension: 'zip',
        url: API.storyboard.downloadImagesZipUrl(currentProject.id),
        defaultFilename: `${sanitizeFilename(currentProject.name || currentProject.id)}-frame-images.zip`,
      });
      sources.push({
        id: 'storyboard-pdf',
        label: 'Storyboard PDF',
        title: `${imageCount} frame${imageCount === 1 ? '' : 's'} on ${Math.ceil(imageCount / 6)} sheet${Math.ceil(imageCount / 6) === 1 ? '' : 's'}`,
        description: 'Paged storyboard — six captioned frames per sheet, in story order.',
        extension: 'pdf',
        url: API.storyboard.downloadStoryboardPdfUrl(currentProject.id),
        defaultFilename: `${sanitizeFilename(currentProject.name || currentProject.id)}-storyboard.pdf`,
      });
    }
    // Comic deliverables (pages zip + PDF) only appear when the comic scope
    // is active on the project; URLs come from the workspace reports, which
    // resolve the ensemble export pass's comic/export/ artifacts.
    const comicActive = (currentProject?.projectScopes ?? [currentProject?.projectScope]).includes('comic');
    if (currentProject && comicActive) {
      if (reports.comicPagesZip) {
        sources.push({
          id: 'comic-pages-zip',
          label: 'Comic pages ZIP',
          title: currentProject.name || 'Comic pages',
          description: 'Every rendered comic page in reading order, plus a page_index.json manifest.',
          extension: 'zip',
          url: reports.comicPagesZip,
          defaultFilename: `${sanitizeFilename(currentProject.name || currentProject.id)}-comic-pages.zip`,
        });
      }
      if (reports.comicPdf) {
        sources.push({
          id: 'comic-pdf',
          label: 'Comic PDF',
          title: currentProject.name || 'Comic PDF',
          description: 'One sheet per rendered page, assembled for print or sharing.',
          extension: 'pdf',
          url: reports.comicPdf,
          defaultFilename: `${sanitizeFilename(currentProject.name || currentProject.id)}-comic.pdf`,
        });
      }
    }
    return sources;
  }, [currentProject, reports.finalExport, reports.comicPagesZip, reports.comicPdf, storyboardFrames, timelineFrames]);

  const selectedSource =
    exportSources.find((source) => source.id === selectedSourceId) ??
    exportSources[0] ??
    null;

  // Reset only when the wizard OPENS. exportSources gets a new identity on
  // every background workspace hydrate (worker progress, chat replies), and
  // keying this reset on it snapped the filename field back to the default
  // while the user was typing.
  const wasOpenRef = useRef(false);
  useEffect(() => {
    if (!isExportWizardOpen) {
      wasOpenRef.current = false;
      return;
    }
    if (wasOpenRef.current) {
      return;
    }
    setDownloadError(null);
    setIsDownloading(false);
    const initial = exportSources[0] ?? null;
    if (!initial) {
      // Opened before the workspace hydrate delivered any sources — stay
      // uninitialized so the source that arrives still seeds the filename.
      return;
    }
    wasOpenRef.current = true;
    setSelectedSourceId(initial.id ?? null);
    setFilename(initial.defaultFilename ?? '');
  }, [exportSources, isExportWizardOpen]);

  useEffect(() => {
    if (!isExportWizardOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isDownloading) {
        setIsExportWizardOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isDownloading, isExportWizardOpen, setIsExportWizardOpen]);

  if (!isExportWizardOpen || !currentProject) {
    return null;
  }

  const handleSourceSelect = (source: ExportSourceOption) => {
    setSelectedSourceId(source.id);
    setFilename(source.defaultFilename);
    setDownloadError(null);
  };

  const handleDownload = async () => {
    if (!selectedSource || isDownloading) {
      return;
    }

    setDownloadError(null);
    setIsDownloading(true);
    try {
      const response = await fetch(resolveAssetUrl(selectedSource.url));
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      const cleanFilename = sanitizeFilename(filename.replace(/\.[^.]+$/, ''));
      const finalFilename = `${cleanFilename}.${selectedSource.extension}`;
      anchor.href = objectUrl;
      anchor.download = finalFilename;
      anchor.rel = 'noopener';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
      setIsExportWizardOpen(false);
    } catch (error) {
      console.error('Failed to download export:', error);
      setDownloadError(error instanceof Error ? error.message : 'Failed to download export.');
    } finally {
      setIsDownloading(false);
    }
  };

  return (
    <div
      className="modal-overlay"
      data-testid="video-export-wizard"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isDownloading) {
          setIsExportWizardOpen(false);
        }
      }}
    >
      <div className="modal-content export-wizard" role="dialog" aria-modal="true" aria-labelledby="video-export-wizard-title">
        <div className="modal-header export-wizard-header">
          <div className="export-wizard-copy">
            <span className="export-wizard-kicker">Export Wizard</span>
            <h3 id="video-export-wizard-title" className="modal-title">Export</h3>
            <p className="modal-subtitle">
              Download the assembled program, clip and frame-image ZIPs, or comic deliverables.
            </p>
          </div>
          <button
            type="button"
            className="export-wizard-close"
            aria-label="Close export wizard"
            onClick={() => setIsExportWizardOpen(false)}
            disabled={isDownloading}
          >
            <X size={16} />
          </button>
        </div>

        {exportSources.length > 0 ? (
          <>
            <div className="export-wizard-section">
              <span className="export-wizard-step-label">1. Choose source</span>
              <div className="export-wizard-source-grid">
                {exportSources.map((source) => {
                  const isActive = selectedSource?.id === source.id;
                  return (
                    <button
                      key={source.id}
                      type="button"
                      className={`export-source-card ${isActive ? 'is-active' : ''}`.trim()}
                      onClick={() => handleSourceSelect(source)}
                    >
                      <div className="export-source-card-head">
                        <span className="export-source-card-icon">
                          {source.id === 'final-export' ? (
                            <Film size={16} />
                          ) : source.id === 'comic-pdf' ? (
                            <BookOpen size={15} />
                          ) : (
                            <Archive size={15} />
                          )}
                        </span>
                        <span className="export-source-card-badge">{source.extension.toUpperCase()}</span>
                      </div>
                      <strong>{source.label}</strong>
                      <span className="export-source-card-title">{source.title}</span>
                      <span className="export-source-card-description">{source.description}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="export-wizard-section">
              <span className="export-wizard-step-label">2. Name the file</span>
              <label className="modal-form-group" htmlFor="video-export-filename">
                <span className="export-wizard-field-label">Filename</span>
                <input
                  id="video-export-filename"
                  className="export-wizard-input"
                  type="text"
                  value={filename}
                  onChange={(event) => setFilename(event.target.value)}
                  placeholder={selectedSource?.defaultFilename || 'morpheus-export.mp4'}
                  spellCheck={false}
                />
              </label>
              <div className="export-wizard-summary">
                <span className="export-wizard-summary-chip">Download only</span>
                <span className="export-wizard-summary-chip">No re-render</span>
                {selectedSource ? (
                  <span className="export-wizard-summary-chip">.{selectedSource.extension}</span>
                ) : null}
              </div>
            </div>

            {downloadError ? (
              <div className="export-wizard-error" aria-live="polite">
                {downloadError}
              </div>
            ) : null}

            <div className="modal-actions export-wizard-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setIsExportWizardOpen(false)}
                disabled={isDownloading}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-accent export-wizard-download"
                onClick={() => {
                  void handleDownload();
                }}
                disabled={!selectedSource || isDownloading}
              >
                <Download size={16} />
                {isDownloading ? 'Preparing download...' : 'Download export'}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="export-wizard-empty">
              <Film size={20} />
              <p>No rendered clips or final assembled video are ready yet. Finish rendering approved clips, then return here to export.</p>
            </div>
            <div className="modal-actions export-wizard-actions">
              <button type="button" className="btn-accent export-wizard-download" onClick={() => setIsExportWizardOpen(false)}>
                Close
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
