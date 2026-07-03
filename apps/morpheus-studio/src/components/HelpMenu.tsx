import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import {
  BookOpen,
  Bug,
  Clapperboard,
  Lightbulb,
  HelpCircle,
  MessageSquarePlus,
  PlayCircle,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import API from '../services/api';
import { useMorpheusStore } from '../store';

type Severity = 'info' | 'suggestion' | 'bug' | 'blocker';

const SEVERITIES: Array<{ value: Severity; label: string; icon: typeof Bug }> = [
  { value: 'info', label: 'Info', icon: Sparkles },
  { value: 'suggestion', label: 'Suggestion', icon: Lightbulb },
  { value: 'bug', label: 'Bug', icon: Bug },
  { value: 'blocker', label: 'Blocker', icon: ShieldAlert },
];

interface HelpMenuProps {
  /** Called when the user picks "Tour the studio" so the parent can boot react-joyride. */
  onStartTour?: () => void;
}

export function HelpMenu({ onStartTour }: HelpMenuProps) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<'menu' | 'note'>('menu');
  const [severity, setSeverity] = useState<Severity>('suggestion');
  const [noteBody, setNoteBody] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const anchorRef = useRef<HTMLDivElement>(null);
  const { currentProject, currentView } = useMorpheusStore();

  // Close on outside-click + Escape so the dropdown doesn't stick
  // around if the user clicks back into the workspace.
  useEffect(() => {
    if (!open) return;
    const onDocClick = (event: MouseEvent) => {
      if (!anchorRef.current) return;
      if (event.target instanceof Node && !anchorRef.current.contains(event.target)) {
        setOpen(false);
        setView('menu');
      }
    };
    const onEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        setView('menu');
      }
    };
    window.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onEsc);
    return () => {
      window.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onEsc);
    };
  }, [open]);

  useEffect(() => {
    const onOpen = () => {
      setView('menu');
      setOpen(true);
    };
    window.addEventListener('morpheus:open-help-menu', onOpen);
    return () => window.removeEventListener('morpheus:open-help-menu', onOpen);
  }, []);

  const handleSubmitNote = async () => {
    const body = noteBody.trim();
    if (!body) {
      toast.warning('Add a note before sending.');
      return;
    }
    setSubmitting(true);
    try {
      await API.feedback.submit({
        note: body,
        severity,
        project_id: currentProject?.id || null,
        surface: window.location.pathname,
        metadata: {
          ua: navigator.userAgent.slice(0, 200),
          screen: `${window.innerWidth}x${window.innerHeight}`,
          ts_local: new Date().toISOString(),
        },
      });
      toast.success('Thanks — note sent to the internal team.');
      setNoteBody('');
      setView('menu');
      setOpen(false);
    } catch (error) {
      console.error('[HelpMenu] feedback submit failed', error);
      toast.error('Could not send note', {
        description: error instanceof Error ? error.message : 'Please try again.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="help-menu-anchor" ref={anchorRef}>
      <button
        type="button"
        className={`help-menu-trigger ${open ? 'is-open' : ''}`.trim()}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Help"
        title="Help & feedback"
        data-tour="help-button"
      >
        <HelpCircle className="help-menu-icon" size={16} aria-hidden="true" />
      </button>

      {open && (
        <div className="help-menu-dropdown" role="menu">
          {view === 'menu' && (
            <>
              <button
                type="button"
                className="help-menu-row"
                onClick={() => {
                  setOpen(false);
                  onStartTour?.();
                }}
              >
                <PlayCircle size={14} />
                <div className="help-menu-row-text">
                  <span className="help-menu-row-title">Tour the studio</span>
                  <span className="help-menu-row-sub">Walk through the workspace</span>
                </div>
              </button>

              {currentView === 'project' ? (
                <button
                  type="button"
                  className="help-menu-row"
                  onClick={() => {
                    setOpen(false);
                    // App boots the timeline media-tools tour; the timeline
                    // bar listens too so it expands before the tour anchors.
                    // Only offered in the project workspace, where the
                    // timeline (and its data-tour anchors) is mounted.
                    window.dispatchEvent(new CustomEvent('morpheus:start-timeline-tour'));
                  }}
                >
                  <Clapperboard size={14} />
                  <div className="help-menu-row-text">
                    <span className="help-menu-row-title">Tour the timeline tools</span>
                    <span className="help-menu-row-sub">Edit, extend, transition, upload &amp; more</span>
                  </div>
                </button>
              ) : null}

              <button
                type="button"
                className="help-menu-row"
                onClick={() => {
                  setOpen(false);
                  // Custom event bus — keeps the help menu decoupled from
                  // wherever the HowItWorksModal happens to live (currently
                  // HomeScreen). Anyone can mount a listener and react.
                  window.dispatchEvent(new CustomEvent('morpheus:show-how-it-works'));
                }}
              >
                <BookOpen size={14} />
                <div className="help-menu-row-text">
                  <span className="help-menu-row-title">How it works</span>
                  <span className="help-menu-row-sub">Pipeline, phases, what to expect</span>
                </div>
              </button>

              <button
                type="button"
                className="help-menu-row"
                onClick={() => setView('note')}
              >
                <MessageSquarePlus size={14} />
                <div className="help-menu-row-text">
                  <span className="help-menu-row-title">Leave a note</span>
                  <span className="help-menu-row-sub">Quick alpha-tester feedback</span>
                </div>
              </button>

              <a
                className="help-menu-row"
                href="mailto:support@morpheuswire.io?subject=Morpheus%20Wire%20support"
              >
                <Send size={14} />
                <div className="help-menu-row-text">
                  <span className="help-menu-row-title">Email support</span>
                  <span className="help-menu-row-sub">support@morpheuswire.io</span>
                </div>
              </a>
            </>
          )}

          {view === 'note' && (
            <div className="help-menu-note">
              <div className="help-menu-note-header">
                <span className="help-menu-note-title">Alpha tester note</span>
                <button
                  type="button"
                  className="help-menu-note-close"
                  onClick={() => setView('menu')}
                  aria-label="Back"
                >
                  <X size={14} />
                </button>
              </div>
              <div className="help-menu-severity-row">
                {SEVERITIES.map(({ value, label, icon: Icon }) => (
                  <button
                    key={value}
                    type="button"
                    className={`help-menu-severity ${severity === value ? 'is-active' : ''}`.trim()}
                    onClick={() => setSeverity(value)}
                  >
                    <Icon size={12} />
                    <span>{label}</span>
                  </button>
                ))}
              </div>
              <textarea
                className="help-menu-note-input"
                placeholder="What's confusing, broken, or missing? The internal team sees this in the Admin Console."
                value={noteBody}
                onChange={(e) => setNoteBody(e.target.value)}
                rows={5}
                autoFocus
              />
              <div className="help-menu-note-meta">
                Surface: <code>{window.location.pathname}</code>
                {currentProject?.id && <> · Project: <code>{currentProject.id}</code></>}
              </div>
              <div className="help-menu-note-actions">
                <button
                  type="button"
                  className="help-menu-note-cancel"
                  onClick={() => setView('menu')}
                  disabled={submitting}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="help-menu-note-submit"
                  onClick={() => void handleSubmitNote()}
                  disabled={submitting || !noteBody.trim()}
                >
                  {submitting ? 'Sending…' : 'Send note'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
