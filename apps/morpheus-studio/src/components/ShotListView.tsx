import type { DialogueBlock, SkeletonPlan, StoryboardFrame, TimelineFrame } from '../types';
import { denoiseScript } from '../lib/scriptFormatter';
import { fullDialogueForOutlineItem } from '../lib/dialogueDisplay';

interface ShotListViewProps {
  skeletonPlan?: SkeletonPlan | null;
  scriptText?: string | null;
  dialogueBlocks?: DialogueBlock[];
  storyboardFrames?: StoryboardFrame[];
  timelineFrames?: TimelineFrame[];
  showRaw?: boolean;
  onToggleRaw?: () => void;
}

function textValue(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (Array.isArray(value)) return value.map(textValue).filter(Boolean).join(', ');
  if (typeof value === 'object') return '';
  return String(value).trim();
}

function listValue(value: unknown): string[] {
  if (!Array.isArray(value)) {
    const text = textValue(value);
    return text ? [text] : [];
  }
  return value.map(textValue).filter(Boolean);
}

interface ScriptDialogueTurn {
  speaker: string;
  tone: string;
  text: string;
}

function dialogueTurnsFromRecords(records: unknown): ScriptDialogueTurn[] {
  if (!Array.isArray(records)) return [];
  return records
    .map((record) => {
      if (!record || typeof record !== 'object') return null;
      const item = record as Record<string, unknown>;
      const text =
        textValue(item.line) ||
        textValue(item.text) ||
        textValue(item.dialogue) ||
        textValue(item.rawLine);
      if (!text) return null;
      return {
        speaker:
          textValue(item.speaker) ||
          textValue(item.speaker_tag) ||
          textValue(item.character) ||
          textValue(item.castId) ||
          textValue(item.cast_id),
        tone:
          textValue(item.performanceNote) ||
          textValue(item.tone_delivery) ||
          textValue(item.performanceDirection),
        text,
      };
    })
    .filter((turn): turn is ScriptDialogueTurn => Boolean(turn));
}

function dialogueTurnsFromText(value: string): ScriptDialogueTurn[] {
  const text = value.trim();
  if (!text) return [];

  const matches = [...text.matchAll(/(?:^|\s)([A-Za-z][A-Za-z0-9 _.'-]{0,48}):\s*/g)];
  if (matches.length === 0) {
    return [{ speaker: '', tone: '', text }];
  }

  return matches
    .map((match, index) => {
      const start = (match.index ?? 0) + match[0].length;
      const end = index + 1 < matches.length ? matches[index + 1].index ?? text.length : text.length;
      const line = text.slice(start, end).trim();
      if (!line) return null;
      return {
        speaker: match[1].trim(),
        tone: '',
        text: line,
      };
    })
    .filter((turn): turn is ScriptDialogueTurn => Boolean(turn));
}

function dialogueTurnsForItem(
  item: Record<string, unknown>,
  dialogueBlocks: DialogueBlock[],
  storyboardFrames: StoryboardFrame[],
  timelineFrames: TimelineFrame[],
): ScriptDialogueTurn[] {
  const fromRecords = dialogueTurnsFromRecords(item.dialogueLines);
  if (fromRecords.length > 0) return fromRecords;
  const dialogue =
    fullDialogueForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames) ||
    textValue(item.dialogue);
  return dialogueTurnsFromText(dialogue);
}

function sceneKey(item: Record<string, unknown>): string {
  return textValue(item.sceneId) || `scene-${textValue(item.sceneNumber) || 'unknown'}`;
}

function sceneLabel(item: Record<string, unknown>): string {
  const number = textValue(item.sceneNumber);
  const base = number ? `Beat ${number}` : textValue(item.sceneId) || 'Beat';
  const timeOfDay = textValue(item.beatTimeOfDay);
  const location = textValue(item.beatPrimaryLocation) || textValue(item.locationId);
  return [base, timeOfDay, location].filter(Boolean).join(' · ');
}

export function ShotListView({
  skeletonPlan,
  scriptText,
  dialogueBlocks = [],
  storyboardFrames = [],
  timelineFrames = [],
  showRaw = false,
  onToggleRaw,
}: ShotListViewProps) {
  const beatItems =
    skeletonPlan?.outlineSections
      ?.find((section) => section.kind === 'beats')
      ?.items
      ?.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) ?? [];

  const grouped = beatItems.reduce<Array<{ key: string; label: string; items: Record<string, unknown>[] }>>((acc, item) => {
    const key = sceneKey(item);
    let group = acc.find((entry) => entry.key === key);
    if (!group) {
      group = { key, label: sceneLabel(item), items: [] };
      acc.push(group);
    }
    group.items.push(item);
    return acc;
  }, []);

  if (showRaw && scriptText) {
    return (
      <div className="shot-list-view">
        <div className="shot-list-toolbar">
          <span>Raw creative output</span>
          {onToggleRaw ? (
            <button type="button" onClick={onToggleRaw}>
              Script
            </button>
          ) : null}
        </div>
        <pre className="shot-list-raw">{scriptText}</pre>
      </div>
    );
  }

  if (grouped.length === 0 && scriptText) {
    return (
      <div className="shot-list-view">
        <div className="shot-list-toolbar">
          <span>Prose pass</span>
          {onToggleRaw ? (
            <button type="button" onClick={onToggleRaw}>
              Show raw
            </button>
          ) : null}
        </div>
        <pre className="shot-list-raw">{denoiseScript(scriptText, dialogueBlocks, storyboardFrames)}</pre>
      </div>
    );
  }

  return (
    <div className="shot-list-view">
      <div className="shot-list-toolbar">
        <span>{beatItems.length} frame{beatItems.length === 1 ? '' : 's'}</span>
        {scriptText && onToggleRaw ? (
          <button type="button" onClick={onToggleRaw}>
            Show raw
          </button>
        ) : null}
      </div>
      {grouped.map((group) => (
        <section key={group.key} className="shot-list-scene" aria-label={group.label}>
          <div className="shot-list-scene-title">{group.label}</div>
          <div className="shot-list-cards">
            {group.items.map((item, index) => {
              const localFrame = textValue(item.localFrame) || String(index + 1);
              const shotDescription = textValue(item.shotDescription);
              const shotTypeTag = textValue(item.shotTypeTag);
              const shot = shotTypeTag && shotTypeTag !== shotDescription
                ? shotTypeTag
                : textValue(item.camera);
              const location = textValue(item.locationId);
              const cast = listValue(item.cast);
              const props = listValue(item.props);
              const dialogueTurns = dialogueTurnsForItem(item, dialogueBlocks, storyboardFrames, timelineFrames);
              const blocking = textValue(item.blocking);
              const description =
                shotDescription ||
                textValue(item.description) ||
                textValue(item.camera) ||
                'Frame direction pending.';
              return (
                <article key={`${group.key}-${localFrame}-${index}`} className="shot-list-card">
                  <div className="shot-list-card-topline">
                    <span>F{localFrame}</span>
                    {shot ? <strong>{shot}</strong> : null}
                    {location ? <em>{location}</em> : null}
                  </div>
                  <p className="shot-list-card-action">{description}</p>
                  {dialogueTurns.length > 0 ? (
                    <div className="shot-list-dialogue-blocks" aria-label={`Dialogue for frame ${localFrame}`}>
                      {dialogueTurns.map((turn, turnIndex) => (
                        <div key={`${group.key}-${localFrame}-dialogue-${turnIndex}`} className="shot-list-dialogue-turn">
                          {turn.speaker ? <div className="shot-list-dialogue-speaker">{turn.speaker}</div> : null}
                          {turn.tone ? <div className="shot-list-dialogue-parenthetical">({turn.tone})</div> : null}
                          <p className="shot-list-dialogue-line">{turn.text}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {blocking ? <p className="shot-list-blocking">{blocking}</p> : null}
                  {(cast.length > 0 || props.length > 0) ? (
                    <div className="shot-list-pills">
                      {cast.slice(0, 5).map((name) => <span key={`cast-${name}`}>{name}</span>)}
                      {props.slice(0, 4).map((name) => <span key={`prop-${name}`}>{name}</span>)}
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
