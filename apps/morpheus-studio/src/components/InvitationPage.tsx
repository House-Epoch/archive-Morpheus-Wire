import { useMemo, useState, type CSSProperties } from 'react';
import { ArrowLeft, ArrowRight, Film, FolderKanban, Layers3, MousePointer2, Sparkles, Wand2 } from 'lucide-react';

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
  target: 'brief' | 'world' | 'references' | 'timeline' | 'delivery';
  cursor: { x: string; y: string };
};

export function InvitationPage({ email, supportEmail, onBack }: InvitationPageProps) {
  const demoSteps = useMemo<DemoStep[]>(
    () => [
      {
        id: 'brief',
        title: 'Drop in the story brief',
        summary: 'Scripts, decks, and loose notes get normalized into one production starting point.',
        detail: 'The entry step collapses messy source material into a clean brief so the team sees one aligned kickoff instead of chasing files.',
        target: 'brief',
        cursor: { x: '17%', y: '23%' },
      },
      {
        id: 'world',
        title: 'Lock the creative world',
        summary: 'Morpheus converts the concept into scenes, beats, and world logic before anything visual is generated.',
        detail: 'This is where the pipeline clarifies tone, story scope, and approval gates so production does not drift after kickoff.',
        target: 'world',
        cursor: { x: '51%', y: '23%' },
      },
      {
        id: 'references',
        title: 'Approve cast, locations, and props',
        summary: 'Reference generation is packaged into one review surface instead of separate asset hunts.',
        detail: 'Reviewing entities as a set keeps continuity stable and makes the later storyboard and timeline phases much faster.',
        target: 'references',
        cursor: { x: '84%', y: '23%' },
      },
      {
        id: 'timeline',
        title: 'Shape the storyboard into timing',
        summary: 'Frames, prompts, dialogue, and timing collapse into one timeline review window.',
        detail: 'Instead of jumping between tools, the pipeline lets the team approve motion and sequencing from a single timeline surface.',
        target: 'timeline',
        cursor: { x: '33%', y: '69%' },
      },
      {
        id: 'delivery',
        title: 'Delivery stays gated',
        summary: 'The platform is currently in invite-only rollout while we tighten the production path for approved teams.',
        detail: `Currently invite only. Please contact ${supportEmail}.`,
        target: 'delivery',
        cursor: { x: '73%', y: '69%' },
      },
    ],
    [supportEmail],
  );
  const [stepIndex, setStepIndex] = useState(0);
  const step = demoSteps[stepIndex];
  const isFinalStep = stepIndex === demoSteps.length - 1;

  const stageCards = useMemo(
    () => [
      { id: 'brief', icon: FolderKanban, label: 'Source ingest', body: 'Story brief, deck, or script pages become one starting packet.' },
      { id: 'world', icon: Sparkles, label: 'Concept pass', body: 'Scene logic, world tone, and approvals resolve before image generation.' },
      { id: 'references', icon: Layers3, label: 'Entity review', body: 'Cast, locations, and props resolve in a single reference lane.' },
      { id: 'timeline', icon: Film, label: 'Timeline pass', body: 'Frames, prompts, and dialogue condense into one review rail.' },
      { id: 'delivery', icon: Wand2, label: 'Delivery gate', body: 'Exports and demo access stay behind the invite list during rollout.' },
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
          <p className="access-eyebrow">Invitation page</p>
          <h1 className="invitation-title">The studio is private, but the workflow can still be previewed.</h1>
          <p className="invitation-body">
            {email
              ? `${email} is not on the active whitelist, so we are routing you through a static product walkthrough instead of the live workspace.`
              : 'This host is invite only, so unregistered visitors are routed through a static product walkthrough instead of the live workspace.'}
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
              <h2>Five steps, one pipeline view</h2>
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
                <h3>Currently invite only.</h3>
                <p>Please contact {supportEmail}.</p>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
