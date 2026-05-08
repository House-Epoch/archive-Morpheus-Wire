import { useMemo, useState, type CSSProperties } from 'react';
import { ArrowLeft, ArrowRight, Clapperboard, Film, FolderKanban, Layers3, MousePointer2, Sparkles, Wand2 } from 'lucide-react';

interface InvitationPageProps {
  email: string;
  supportEmail: string;
  onBack(): void;
}

type DemoStep = {
  id: string;
  title: string;
  summary: string;
  detail: string;
  target: 'brief' | 'world' | 'references' | 'storyboard' | 'timeline' | 'delivery';
  cursor: { x: string; y: string };
};

export function InvitationPage({ email, supportEmail, onBack }: InvitationPageProps) {
  const demoSteps = useMemo<DemoStep[]>(
    () => [
      {
        id: 'brief',
        title: 'Upload the source',
        summary: 'Drop in a script, treatment, outline, or sample page. Morpheus ingests dialogue, scene headings, and intent.',
        detail: 'The entry step turns messy source material into one aligned kickoff packet for prompt-to-film creation.',
        target: 'brief',
        cursor: { x: '17%', y: '23%' },
      },
      {
        id: 'world',
        title: 'Extract the production brief',
        summary: 'The agent reads end to end and builds cast, locations, scenes, and beats for review.',
        detail: 'This is where Morpheus Wire clarifies tone, story scope, and approval gates so production does not drift after kickoff.',
        target: 'world',
        cursor: { x: '51%', y: '23%' },
      },
      {
        id: 'references',
        title: 'Approve the reference pack',
        summary: 'Characters and settings render into a visual reference lane you can approve or regenerate.',
        detail: 'Reviewing references as a set keeps continuity stable before storyboard and timeline generation begin.',
        target: 'references',
        cursor: { x: '84%', y: '23%' },
      },
      {
        id: 'storyboard',
        title: 'Render the storyboard',
        summary: 'Approved references become shot-by-shot boards: framing, action, and mood.',
        detail: 'Reorder panels and re-render any frame in place while the production context stays intact.',
        target: 'storyboard',
        cursor: { x: '17%', y: '69%' },
      },
      {
        id: 'timeline',
        title: 'Shape boards into a timeline',
        summary: 'Shot boards become a paced timeline with prompts, dialogue, and beats preserved.',
        detail: 'Trim, rearrange, preview, and refine without leaving the studio.',
        target: 'timeline',
        cursor: { x: '51%', y: '69%' },
      },
      {
        id: 'delivery',
        title: 'Export or hand off production',
        summary: 'Render a final video, PDF lookbook, or production-ready project package.',
        detail: `Morpheus Wire is in private beta. Request access with a sample page; invitations usually follow within a week. Contact ${supportEmail}.`,
        target: 'delivery',
        cursor: { x: '84%', y: '69%' },
      },
    ],
    [supportEmail],
  );
  const [stepIndex, setStepIndex] = useState(0);
  const step = demoSteps[stepIndex];
  const isFinalStep = stepIndex === demoSteps.length - 1;

  const stageCards = useMemo(
    () => [
      { id: 'brief', icon: FolderKanban, label: 'Upload', body: 'Script, treatment, outline, or sample page enters the wire.' },
      { id: 'world', icon: Sparkles, label: 'Extract', body: 'Cast, locations, scenes, and beats become an auditable brief.' },
      { id: 'references', icon: Layers3, label: 'Reference', body: 'Characters and settings render for approval or regeneration.' },
      { id: 'storyboard', icon: Clapperboard, label: 'Storyboard', body: 'References become shot-by-shot boards you can reorder and re-render.' },
      { id: 'timeline', icon: Film, label: 'Timeline', body: 'Boards become a paced cut you can trim and preview.' },
      { id: 'delivery', icon: Wand2, label: 'Export', body: 'Video, lookbook, or production handoff leaves the studio.' },
    ],
    [],
  );

  return (
    <section className="invitation-shell">
      <div className="invitation-backdrop">
        <img src="/closing-bg.jpg" alt="Invite only backdrop" />
      </div>
      <div className="invitation-layout">
        <div className="invitation-copy glass-panel">
          <p className="access-eyebrow">Private beta</p>
          <h1 className="invitation-title">Bring a script. Leave with a production.</h1>
          <p className="invitation-body">
            {email
              ? `${email} is not on the active whitelist yet. If a trial invite brought you here, apply for BETA access while we review continued access.`
              : 'Morpheus Wire is invite-only while the natural-language video engine is in private beta.'}
          </p>

          <div className="invitation-progress">
            {demoSteps.map((item, index) => (
              <button
                key={item.id}
                className={`invitation-progress-dot ${index === stepIndex ? 'active' : ''}`.trim()}
                onClick={() => setStepIndex(index)}
                type="button"
                aria-label={`Open step ${index + 1}`}
              />
            ))}
          </div>

          <div className="invitation-step-card">
            <span className="invitation-step-label">Step {stepIndex + 1} of {demoSteps.length}</span>
            <h2>{step.title}</h2>
            <p>{step.summary}</p>
            <div className="invitation-step-detail">{step.detail}</div>
          </div>

          <div className="invitation-actions">
            <button
              className="btn-secondary"
              disabled={stepIndex === 0}
              onClick={() => setStepIndex((current) => Math.max(current - 1, 0))}
              type="button"
            >
              <ArrowLeft size={16} />
              Back
            </button>
            <button
              className="btn-accent"
              onClick={() => {
                if (isFinalStep) {
                  onBack();
                  return;
                }
                setStepIndex((current) => Math.min(current + 1, demoSteps.length - 1));
              }}
              type="button"
            >
              {isFinalStep ? 'Try another email' : 'Next step'}
              {!isFinalStep ? <ArrowRight size={16} /> : null}
            </button>
          </div>

          <p className="invitation-support">
            Need direct access now? Contact <a href={`mailto:${supportEmail}`}>{supportEmail}</a>.
          </p>
        </div>

        <div className="invitation-stage glass-panel">
          <div className="invitation-stage-header">
            <div>
              <p className="access-eyebrow">Demo snapshot</p>
              <h2>Six steps, one production engine</h2>
            </div>
            <div className="invitation-stage-status">
              <MousePointer2 size={14} />
              Guided cursor preview
            </div>
          </div>

          <div className="invitation-stage-board">
            {stageCards.map((card) => {
              const Icon = card.icon;
              const active = card.id === step.target;
              return (
                <article
                  key={card.id}
                  className={`invitation-stage-card ${active ? 'active' : ''}`.trim()}
                >
                  <div className="invitation-stage-card-icon">
                    <Icon size={16} />
                  </div>
                  <div className="invitation-stage-card-copy">
                    <h3>{card.label}</h3>
                    <p>{card.body}</p>
                  </div>
                </article>
              );
            })}

            <div
              className="invitation-cursor"
              style={
                {
                  '--cursor-x': step.cursor.x,
                  '--cursor-y': step.cursor.y,
                } as CSSProperties
              }
            >
              <MousePointer2 size={18} />
              <span />
            </div>

            {isFinalStep ? (
              <div className="invitation-final-modal">
                <p className="access-eyebrow">Invite only</p>
                <h3>Private beta.</h3>
                <p>Request access with a sample page. We usually reply within a week.</p>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
