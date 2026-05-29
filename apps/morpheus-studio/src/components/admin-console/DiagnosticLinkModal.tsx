import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckCircle, Copy, ExternalLink, Link2, Loader2, Sparkles, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';
import {
  generateDiagnosticLink,
  revokeDiagnosticLink,
  type DiagnosticLinkResponse,
  type OperationsSnapshot,
} from '../../lib/adminConsoleApi';

type OperationsEvent = OperationsSnapshot['recent_events'][number];

interface DiagnosticLinkModalProps {
  teamId: string;
  accessToken: string;
  event: OperationsEvent;
  onClose: () => void;
}

function buildAiPrompt(event: OperationsEvent, linkUrl: string): string {
  const summary = {
    event: event.event,
    level: event.level,
    phase: event.phase,
    error_type: event.error_type,
    message: event.message,
    project_id: event.project_id,
    details: event.details,
  };
  return [
    'You are a senior debugging agent. Analyze this diagnostic report and propose a fix.',
    '',
    `Agent feed report (fetch for complete metrics and recent occurrences): ${linkUrl}?format=json`,
    '',
    'Originating error:',
    '```json',
    JSON.stringify(summary, null, 2),
    '```',
  ].join('\n');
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

export function DiagnosticLinkModal({ teamId, accessToken, event, onClose }: DiagnosticLinkModalProps) {
  const [loading, setLoading] = useState(true);
  const [result, setResult] = useState<DiagnosticLinkResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const [copiedTarget, setCopiedTarget] = useState<'link' | 'prompt' | null>(null);
  const [copyError, setCopyError] = useState<string | null>(null);

  const generate = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await generateDiagnosticLink(teamId, event.id, { accessToken });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate link');
    } finally {
      setLoading(false);
    }
  }, [teamId, event.id, accessToken]);

  useEffect(() => {
    void generate();
  }, [generate]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const copy = async (text: string, label: string, target: 'link' | 'prompt') => {
    setCopyError(null);
    try {
      await copyTextToClipboard(text);
      setCopiedTarget(target);
      window.setTimeout(() => {
        setCopiedTarget((current) => (current === target ? null : current));
      }, 1800);
      toast.success(`${label} copied to clipboard`);
    } catch (err) {
      setCopiedTarget(null);
      setCopyError(
        err instanceof Error
          ? `Copy failed: ${err.message}`
          : 'Copy failed. Select the link and copy it manually.',
      );
      toast.error('Clipboard unavailable — copy manually');
    }
  };

  const handleRevoke = async () => {
    if (!result?.report_id) return;
    setRevoking(true);
    try {
      await revokeDiagnosticLink(teamId, result.report_id, { accessToken });
      setRevoked(true);
      toast.success('Diagnostic link revoked');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to revoke link');
    } finally {
      setRevoking(false);
    }
  };

  const expiresLabel = result?.expires_at ? new Date(result.expires_at).toLocaleString() : null;

  return createPortal(
    <div
      className="modal-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Agent feed link"
    >
      <div
        className="admin-console-card"
        onClick={(e) => e.stopPropagation()}
        style={{ width: '100%', maxWidth: 640, maxHeight: '90vh', overflowY: 'auto' }}
      >
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Shareable diagnostic</p>
            <h3>Agent feed link</h3>
            <p>
              A clean, prioritized report for <strong>{event.error_type || event.event}</strong> that an
              external AI agent can fetch directly.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-secondary, #a4b5c8)' }}
          >
            <X size={18} />
          </button>
        </div>

        {loading && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--text-secondary, #a4b5c8)', padding: '12px 0' }}>
            <Loader2 size={16} className="animate-spin" />
            Generating link…
          </div>
        )}

        {error && !loading && (
          <div className="admin-console-usage-error" style={{ marginBottom: 12 }}>
            <span>{error}</span>
            <button
              type="button"
              onClick={() => void generate()}
              style={{ background: 'none', border: 'none', cursor: 'pointer', fontWeight: 700, color: 'var(--text-primary, #eff6ff)' }}
            >
              Retry
            </button>
          </div>
        )}

        {result && !loading && (
          <>
            <div
              className="admin-console-invite-link"
              style={revoked ? { opacity: 0.5, textDecoration: 'line-through' } : undefined}
            >
              <Link2 size={16} />
              <code>{result.link_url}</code>
              <button type="button" disabled={revoked} onClick={() => void copy(result.link_url, 'Link', 'link')}>
                {copiedTarget === 'link' ? <CheckCircle size={14} /> : <Copy size={14} />}
                {copiedTarget === 'link' ? 'Copied' : 'Copy link'}
              </button>
            </div>

            <p className="admin-console-invite-meta">
              {revoked ? 'Revoked · no longer accessible' : expiresLabel ? `Expires ${expiresLabel}` : 'No expiration'}
              {result.occurrence_count ? ` · ${result.occurrence_count} occurrence(s) aggregated` : ''}
            </p>

            {copiedTarget && (
              <p
                role="status"
                style={{
                  marginTop: 8, fontSize: 12, fontWeight: 700,
                  color: '#34d399',
                }}
              >
                {copiedTarget === 'link' ? 'Diagnostic link copied.' : 'AI prompt copied.'}
              </p>
            )}

            {copyError && (
              <p
                role="alert"
                style={{
                  marginTop: 8, fontSize: 12, fontWeight: 700,
                  color: '#f87171',
                }}
              >
                {copyError}
              </p>
            )}

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 14 }}>
              <button
                type="button"
                disabled={revoked}
                onClick={() => void copy(buildAiPrompt(event, result.link_url), 'AI prompt', 'prompt')}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '8px 14px',
                  borderRadius: 8, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
                  color: 'var(--text-primary, #eff6ff)', fontWeight: 700, fontSize: 13,
                  cursor: revoked ? 'not-allowed' : 'pointer', opacity: revoked ? 0.5 : 1,
                }}
              >
                {copiedTarget === 'prompt' ? <CheckCircle size={14} /> : <Sparkles size={14} />}
                {copiedTarget === 'prompt' ? 'Copied' : 'Copy as AI Prompt'}
              </button>
              <a
                href={revoked ? undefined : result.link_url}
                target="_blank"
                rel="noopener noreferrer"
                aria-disabled={revoked}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '8px 14px',
                  borderRadius: 8, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
                  color: 'var(--text-primary, #eff6ff)', fontWeight: 700, fontSize: 13, textDecoration: 'none',
                  cursor: revoked ? 'not-allowed' : 'pointer', opacity: revoked ? 0.5 : 1,
                  pointerEvents: revoked ? 'none' : undefined,
                }}
              >
                <ExternalLink size={14} />
                Open
              </a>
              <button
                type="button"
                disabled={revoked || revoking || !result.report_id}
                onClick={() => void handleRevoke()}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '8px 14px',
                  borderRadius: 8, border: '1px solid rgba(239,68,68,0.4)', background: 'rgba(239,68,68,0.08)',
                  color: '#f87171', fontWeight: 700, fontSize: 13, marginLeft: 'auto',
                  cursor: revoked || revoking ? 'not-allowed' : 'pointer', opacity: revoked ? 0.5 : 1,
                }}
              >
                {revoking ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
                {revoked ? 'Revoked' : 'Revoke'}
              </button>
            </div>

            <p
              style={{
                marginTop: 14, padding: '10px 12px', borderRadius: 8, fontSize: 12,
                background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))', border: '1px solid rgba(14,165,233,0.25)', color: '#38bdf8',
              }}
            >
              This link works without login — safe to paste to an external AI agent. Revoke it here when
              you're done.
            </p>
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
