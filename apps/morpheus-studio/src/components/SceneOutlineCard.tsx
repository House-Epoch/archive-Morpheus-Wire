import type { Entity, Scene } from '../types';

function displayName(id: string, names: Record<string, string>): string {
  return names[id] || id
    .replace(/^(cast|prop|loc)_/, '')
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function textValue(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

type OutlineDialogueLine = {
  speaker: string;
  text: string;
  performanceDirection?: string;
  dialogueId?: string;
};

function dedupeOutlineDialogue(lines: OutlineDialogueLine[]): OutlineDialogueLine[] {
  const out: OutlineDialogueLine[] = [];
  const seenIds = new Set<string>();
  const seenBodies = new Set<string>();
  for (const line of lines) {
    const text = textValue(line.text);
    if (!text) continue;
    const dialogueId = textValue(line.dialogueId);
    if (dialogueId) {
      if (seenIds.has(dialogueId)) continue;
      seenIds.add(dialogueId);
    }
    const speaker = textValue(line.speaker) || 'Dialogue';
    const bodyKey = `${speaker.toLowerCase()}|${text.toLowerCase()}`;
    if (seenBodies.has(bodyKey)) continue;
    seenBodies.add(bodyKey);
    out.push({
      dialogueId: dialogueId || undefined,
      speaker,
      text,
      performanceDirection: textValue(line.performanceDirection) || undefined,
    });
  }
  return out;
}

function asDialogueLine(line: Record<string, unknown> | OutlineDialogueLine): OutlineDialogueLine | null {
  const text =
    textValue((line as OutlineDialogueLine).text) ||
    textValue((line as { line?: string }).line) ||
    textValue((line as { dialogue?: string }).dialogue);
  if (!text) return null;
  return {
    dialogueId:
      textValue((line as OutlineDialogueLine).dialogueId) ||
      textValue((line as { dialogue_id?: string }).dialogue_id) ||
      textValue((line as { dlgId?: string }).dlgId) ||
      textValue((line as { dlg_id?: string }).dlg_id) ||
      undefined,
    speaker:
      textValue((line as OutlineDialogueLine).speaker) ||
      textValue((line as { speaker_id?: string }).speaker_id) ||
      textValue((line as { speakerId?: string }).speakerId) ||
      textValue((line as { spkId?: string }).spkId) ||
      textValue((line as { spk_id?: string }).spk_id) ||
      'Dialogue',
    text,
    performanceDirection:
      textValue((line as OutlineDialogueLine).performanceDirection) ||
      textValue((line as { performanceNote?: string }).performanceNote) ||
      undefined,
  };
}

interface SceneOutlineCardProps {
  scene: Scene;
  entities?: Entity[];
}

/** Outline-only scene card. Beat, frame, and staging detail belongs downstream. */
export function SceneOutlineCard({ scene, entities = [] }: SceneOutlineCardProps) {
  const names = Object.fromEntries(entities.map((entity) => [entity.id, entity.name || entity.id]));
  const entityTypes = Object.fromEntries(entities.map((entity) => [entity.id, entity.type]));
  const entityIds = Array.from(new Set([
    ...(scene.presentEntityIds ?? []),
    ...(scene.characters ?? []),
    ...(scene.propsPresent ?? []),
    ...(scene.locationId ? [scene.locationId] : []),
  ].filter(Boolean)));
  const title = textValue(scene.title) || textValue(scene.heading) || `Scene ${scene.number}`;
  const synopsis = textValue(scene.summary) || textValue(scene.synopsis) || textValue(scene.description) || textValue(scene.start);
  const eventItems = (scene.eventItems ?? []).map((event) => ({
    chrId: textValue(event.chrId),
    eventId: textValue(event.eventId),
    text: textValue(event.text),
    dialogue: dedupeOutlineDialogue(
      (event.dialogue ?? [])
        .map((line) => asDialogueLine(line as OutlineDialogueLine))
        .filter((line): line is OutlineDialogueLine => Boolean(line)),
    ),
  }));
  const chronicle = eventItems.length > 0
    ? eventItems
    : (scene.events ?? []).map((text) => ({
      chrId: '',
      eventId: '',
      text: textValue(text),
      dialogue: [] as OutlineDialogueLine[],
    }));
  const leftoverDialogue = chronicle.length === 0
    ? dedupeOutlineDialogue(
      (scene.dialogueLines ?? [])
        .map((line) => asDialogueLine(line as OutlineDialogueLine))
        .filter((line): line is OutlineDialogueLine => Boolean(line)),
    )
    : [];

  return (
    <article className="scene-outline-card" data-testid={`scene-outline-card-${scene.id}`}>
      <div className="scene-card-main">
        <div className="scene-card-copy">
          <div className="scene-card-eyebrow">Scene {scene.number}</div>
          <h3 className="scene-card-title">{title}</h3>
          {synopsis && chronicle.length === 0 ? <p className="scene-card-synopsis">{synopsis}</p> : null}
        </div>
        {entityIds.length > 0 ? (
          <div className="scene-card-entity-rail" aria-label="Scene entities">
            {entityIds.slice(0, 12).map((entityId) => {
              const kind = entityTypes[entityId] || (entityId.startsWith('prop_') ? 'prop' : entityId.startsWith('loc_') ? 'location' : 'cast');
              return (
                <span key={entityId} className={`outline-entity-pill entity-${kind}`}>
                  {displayName(entityId, names)}
                </span>
              );
            })}
          </div>
        ) : null}
      </div>

      {chronicle.length > 0 ? (
        <div className="scene-chronicle" data-testid={`scene-chronicle-${scene.id}`}>
          {chronicle.map((event, index) => (
            <div
              className="scene-chronicle-event"
              key={event.eventId || event.chrId || `${scene.id}-event-${index}`}
              data-testid="outline-chr-event"
            >
              {event.text ? <p className="scene-chronicle-text">{event.text}</p> : null}
              {event.dialogue.map((line, lineIndex) => (
                <div className="scene-dialogue-line" data-dialogue-id={line.dialogueId} key={line.dialogueId || `${event.eventId}-dialogue-${lineIndex}`}>
                  <span>{displayName(line.speaker, names)}</span>
                  <p>
                    {line.text}
                    {line.performanceDirection ? <em>{line.performanceDirection}</em> : null}
                  </p>
                </div>
              ))}
            </div>
          ))}
        </div>
      ) : leftoverDialogue.length > 0 ? (
        <div className="scene-chronicle" data-testid={`scene-chronicle-${scene.id}`}>
          {leftoverDialogue.map((line, lineIndex) => (
            <div className="scene-dialogue-line" key={line.dialogueId || `${line.speaker}-${lineIndex}`}>
              <span>{displayName(line.speaker, names)}</span>
              <p>
                {line.text}
                {line.performanceDirection ? <em>{line.performanceDirection}</em> : null}
              </p>
            </div>
          ))}
        </div>
      ) : null}
    </article>
  );
}
