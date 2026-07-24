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

function dialogueLines(scene: Scene): OutlineDialogueLine[] {
  // Scene-level lines already roll up beat dialogue. Prefer them exclusively
  // so we do not also paint the same lines from nested beat frames.
  const graphLines = (scene.dialogueLines ?? [])
    .map((line) => ({
      dialogueId: textValue(line.dialogueId) || textValue((line as { dialogue_id?: string }).dialogue_id) || undefined,
      speaker: textValue(line.speaker) || textValue((line as { speaker_id?: string }).speaker_id) || 'Dialogue',
      text:
        textValue(line.text) ||
        textValue((line as { line?: string }).line) ||
        textValue((line as { dialogue?: string }).dialogue),
      performanceDirection:
        textValue(line.performanceDirection) ||
        textValue((line as { performanceNote?: string }).performanceNote) ||
        undefined,
    }))
    .filter((line) => line.text);
  if (graphLines.length > 0) return dedupeOutlineDialogue(graphLines);

  if (scene.dialogueExcerpt?.text?.trim()) {
    return dedupeOutlineDialogue([{
      speaker: scene.dialogueExcerpt.speaker?.trim() || 'Dialogue',
      text: scene.dialogueExcerpt.text.trim(),
    }]);
  }
  const fallback: OutlineDialogueLine[] = [];
  for (const beat of scene.frames ?? []) {
    for (const line of beat.dialogueLines ?? []) {
      const text = textValue(line.text) || textValue(line.dialogue) || textValue(line.line);
      if (!text) continue;
      fallback.push({
        dialogueId: textValue(line.dialogueId) || undefined,
        speaker: textValue(line.speaker) || textValue(line.speaker_id) || textValue(line.character) || 'Dialogue',
        text,
        performanceDirection: textValue(line.performanceDirection) || undefined,
      });
    }
    // Skip free-text beat.dialogue when structured lines already contributed —
    // it is often a collapsed copy of the first structured line.
    if (!beat.dialogueLines?.length && beat.dialogue?.trim()) {
      fallback.push({ speaker: 'Dialogue', text: beat.dialogue.trim() });
    }
  }
  return dedupeOutlineDialogue(fallback);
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
  const dialogue = dialogueLines(scene);

  return (
    <article className="scene-outline-card" data-testid={`scene-outline-card-${scene.id}`}>
      <div className="scene-card-main">
        <div className="scene-card-copy">
          <div className="scene-card-eyebrow">Scene {scene.number}</div>
          <h3 className="scene-card-title">{title}</h3>
          {synopsis ? <p className="scene-card-synopsis">{synopsis}</p> : null}
        </div>
        {entityIds.length > 0 ? (
          <div className="scene-card-entity-rail" aria-label="Scene entities">
            {entityIds.slice(0, 12).map((entityId) => (
              <span key={entityId} className="outline-entity-pill">
                <span>{displayName(entityId, names)}</span>
                <small>{entityTypes[entityId] || (entityId.startsWith('prop_') ? 'prop' : entityId.startsWith('loc_') ? 'location' : 'cast')}</small>
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {dialogue.length > 0 ? (
        <div className="scene-dialogue-block" data-testid={`scene-dialogue-${scene.id}`}>
          <div className="scene-dialogue-lines">
            {dialogue.map((line, index) => (
              <div className="scene-dialogue-line" key={line.dialogueId || `${line.speaker}-${index}`}>
                <span>{displayName(line.speaker, names)}</span>
                <p>
                  {line.text}
                  {line.performanceDirection ? <em>{line.performanceDirection}</em> : null}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </article>
  );
}
