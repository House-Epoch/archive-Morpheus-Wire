import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckCircle, Copy, Eye, Link2, Loader2, Plus, Trash2, X } from 'lucide-react';
import { bridgeService, type ProjectShareLink, type ProjectShareLinkCreated } from '../services/bridge';
import { projectDisplayName } from '../lib/projectDisplay';
import type { Project } from '../types';
import { useOverlayLock } from '../hooks/useOverlayLock';

interface ProjectShareModalProps {
  project: Project;
  onClose: () => void;
}

async function copyTextToClipboard(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.left = '-9999px';
  document.body.appendChild(textarea);
  textarea.select();
  try {
    if (!document.execCommand('copy')) {
      throw new Error('copy_command_failed');
    }
  } finally {
    document.body.removeChild(textarea);
  }
}

function formatLinkDate(value: string | null): string {
  if (!value) return '';
  try {
    return new Date(value).toLocaleDateString([], { month: 'short', day: 'numeric' });
  } catch {
    return '';
  }
}

/**
 * Manage observer view links for one project: create a link (URL shown and
 * copyable exactly once), see how often existing links were viewed, and
 * revoke any of them. Anyone with a link sees the project read-only — no
 * account needed.
 */
export function ProjectShareModal({ project, onClose }: ProjectShareModalProps) {
  useOverlayLock('project-share', true);

  const [links, setLinks] = useState<ProjectShareLink[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [created, setCreated] = useState<ProjectShareLinkCreated | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshLinks = useCallback(async () => {
    try {
      const payload = await bridgeService.listShareLinks(project.id);
      setLinks(payload.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load view links.');
    } finally {
      setIsLoading(false);
    }
  }, [project.id]);

  useEffect(() => {
    void refreshLinks();
  }, [refreshLinks]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleCreate = async () => {
    if (isCreating) return;
    setIsCreating(true);
    setError(null);
    try {
      const link = await bridgeService.createShareLink(project.id);
      setCreated(link);
      setCopied(false);
      await refreshLinks();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the view link.');
    } finally {
      setIsCreating(false);
    }
  };

  const handleCopy = async () => {
    if (!created) return;
    try {
      await copyTextToClipboard(created.url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError('Clipboard unavailable — select the link text and copy it manually.');
    }
  };

  const handleRevoke = async (linkId: string) => {
    if (revokingId) return;
    setRevokingId(linkId);
    setError(null);
    try {
      await bridgeService.revokeShareLink(project.id, linkId);
      if (created?.id === linkId) {
        setCreated(null);
      }
      await refreshLinks();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not revoke the view link.');
    } finally {
      setRevokingId(null);
    }
  };

  const activeCount = links.filter((link) => link.status === 'active').length;

  return createPortal(
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="share-project-title"
      onClick={onClose}
    >
      <div
        className="modal-dialog share-project-modal"
        data-testid="share-project-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="share-modal-header">
          <h2 id="share-project-title" className="modal-title">
            Share "{projectDisplayName(project)}"
          </h2>
          <button type="button" className="share-modal-close" aria-label="Close" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        <p className="modal-body-text">
          Create a view link to let anyone watch this project read-only — no account
          needed. Viewers see the workspace, timeline, and media, but can't chat,
          edit, or generate.
        </p>

        {created ? (
          <div className="share-created-link" data-testid="share-created-link">
            <Link2 size={14} />
            <code>{created.url}</code>
            <button type="button" className="btn-secondary" onClick={() => void handleCopy()}>
              {copied ? <CheckCircle size={13} /> : <Copy size={13} />}
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </button>
          </div>
        ) : null}
        {created ? (
          <p className="share-created-note">
            Copy it now — for security this URL is shown only once. You can always
            create another link or revoke this one below.
          </p>
        ) : null}

        {error ? <p className="share-modal-error" role="alert">{error}</p> : null}

        <div className="share-links-list" data-testid="share-links-list">
          {isLoading ? (
            <p className="share-links-empty">
              <Loader2 size={13} className="btn-spinner" /> Loading view links…
            </p>
          ) : links.length === 0 ? (
            <p className="share-links-empty">No view links yet.</p>
          ) : (
            links.map((link) => (
              <div key={link.id} className={`share-link-row is-${link.status}`}>
                <Eye size={13} />
                <span className="share-link-meta">
                  Created {formatLinkDate(link.createdAt)}
                  {' · '}
                  {link.viewCount} view{link.viewCount === 1 ? '' : 's'}
                  {link.status !== 'active' ? ` · ${link.status}` : ''}
                </span>
                {link.status === 'active' ? (
                  <button
                    type="button"
                    className="share-link-revoke"
                    onClick={() => void handleRevoke(link.id)}
                    disabled={Boolean(revokingId)}
                    title="Revoke this view link"
                  >
                    {revokingId === link.id ? (
                      <Loader2 size={13} className="btn-spinner" />
                    ) : (
                      <Trash2 size={13} />
                    )}
                    <span>Revoke</span>
                  </button>
                ) : null}
              </div>
            ))
          )}
        </div>

        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Close
          </button>
          <button
            type="button"
            className="btn-accent"
            data-testid="create-share-link"
            onClick={() => void handleCreate()}
            disabled={isCreating}
          >
            {isCreating ? (
              <>
                <Loader2 size={14} className="btn-spinner" />
                <span>Creating…</span>
              </>
            ) : (
              <>
                <Plus size={14} />
                <span>{activeCount > 0 ? 'New view link' : 'Create view link'}</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
