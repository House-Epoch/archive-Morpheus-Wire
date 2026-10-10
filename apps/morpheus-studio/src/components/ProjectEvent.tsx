import type { Entity } from '../types';
import { CollapsibleDetails } from './ui/CollapsibleDetails';
import { EntityPeek } from './EntityPeek';

export interface ProjectDialogueLine {
  id: string;
  speaker: string;
  text: string;
  parenthetical?: string;
}

export interface ProjectEventModel {
  id: string;
  sequence: number;
  title: string;
  dialogue: ProjectDialogueLine[];
  action: string[];
  participants: string[];
  locations: string[];
  props: string[];
  characterVariants?: { castId: string; variantId: string; variantType: 'age' | 'state'; label: string }[];
  propModes?: { propId: string; modeId: string; label: string }[];
  production: string[];
  refining: boolean;
  dialogueState?: 'missing' | 'generating' | 'ready' | 'not_applicable';
}

function entityForLabel(entities: Entity[], label: string): Entity | undefined {
  const normalized = label.trim().toLowerCase();
  return entities.find((entity) =>
    entity.id.toLowerCase() === normalized || entity.name.trim().toLowerCase() === normalized,
  );
}

function EntityLabel({ label, entities }: { label: string; entities: Entity[] }) {
  const entity = entityForLabel(entities, label);
  if (!entity) return <span className="project-event-entity-static">{label}</span>;
  return <EntityPeek entity={entity}>{entity.name}</EntityPeek>;
}

function EntityRow({ label, values, entities }: { label: string; values: string[]; entities: Entity[] }) {
  if (!values.length) return null;
  return (
    <div className="project-event-detail-row">
      <dt>{label}</dt>
      <dd>
        {values.map((value, index) => (
          <span key={`${value}-${index}`}>
            {index ? <span className="project-event-separator"> &middot; </span> : null}
            <EntityLabel label={value} entities={entities} />
          </span>
        ))}
      </dd>
    </div>
  );
}

export function ProjectEvent({ event, entities }: { event: ProjectEventModel; entities: Entity[] }) {
  return (
    <article className="project-event" data-testid="project-event" data-chr-event={event.id}>
      <header className="project-event-header">
        <span className="project-event-index">CHR {String(event.sequence).padStart(2, '0')}</span>
        <h3>{event.title}</h3>
        {event.refining ? <span className="project-event-status">Refining</span> : null}
      </header>

      <div className="project-event-dialogue" data-testid="project-event-dialogue">
        {event.dialogue.length ? event.dialogue.map((line) => {
          const speakerEntity = entityForLabel(entities, line.speaker);
          return (
            <div className="project-dialogue-line" key={line.id} data-dialogue-id={line.id}>
              <div className="project-dialogue-speaker">
                {speakerEntity ? <EntityPeek entity={speakerEntity}>{speakerEntity.name}</EntityPeek> : line.speaker}
                {line.parenthetical ? <span>({line.parenthetical})</span> : null}
              </div>
              <p>{line.text}</p>
            </div>
          );
        }) : (
            <p className="project-event-writing">{event.dialogueState === 'missing' ? 'Dialogue not verified.' : 'No dialogue in this moment.'}</p>
        )}
      </div>

      {(event.action.length || event.participants.length || event.locations.length || event.props.length || event.characterVariants?.length || event.propModes?.length || event.production.length) ? (
        <CollapsibleDetails>
          <dl className="project-event-details-grid">
            <EntityRow label="Characters" values={event.participants} entities={entities} />
            {event.characterVariants?.length ? (
              <div className="project-event-detail-row" data-testid="project-event-variants">
                <dt>Character variants</dt>
                <dd>{event.characterVariants.map((variant) => (
                  <span key={`${variant.castId}:${variant.variantId}`} data-variant-id={variant.variantId}>
                    <EntityLabel label={variant.castId} entities={entities} />
                    <span className="project-event-separator"> · </span>
                    <span>{variant.variantType === 'age' ? 'Age' : 'State'}: {variant.label}</span>
                  </span>
                ))}</dd>
              </div>
            ) : null}
            <EntityRow label="Locations" values={event.locations} entities={entities} />
            <EntityRow label="Props" values={event.props} entities={entities} />
          </dl>
          {event.propModes?.length ? (
            <section className="project-event-detail-block" data-testid="project-event-prop-modes">
              <h4>Prop modes</h4>
              {event.propModes.map((mode) => (
                <p key={`${mode.propId}:${mode.modeId}`} data-mode-id={mode.modeId}>
                  <EntityLabel label={mode.propId} entities={entities} /> · {mode.label}
                </p>
              ))}
            </section>
          ) : null}
          {event.action.length ? (
            <section className="project-event-detail-block">
              <h4>What happens</h4>
              {event.action.map((line, index) => <p key={`${line}-${index}`}>{line}</p>)}
            </section>
          ) : null}
          {event.production.length ? (
            <section className="project-event-detail-block">
              <h4>Production details</h4>
              {event.production.map((line, index) => <p key={`${line}-${index}`}>{line}</p>)}
            </section>
          ) : null}
        </CollapsibleDetails>
      ) : null}
    </article>
  );
}
