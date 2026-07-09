import { useMemo, useState } from 'react';
import type {
  DialogueBlock,
  SkeletonPlan,
  StoryboardFrame,
  TimelineFrame,
} from '../types';
import {
  dialogueCaptionEntriesForOutlineItem,
  hasDialogueLinkForOutlineItem,
  fullDialogueForOutlineItem,
} from '../lib/dialogueDisplay';
import {
  buildOutlineGroups,
  textValue,
} from '../lib/outlineGroups';

interface ShotListViewProps {
  skeletonPlan?: SkeletonPlan | null;
  scriptText?: string | null;
  dialogueBlocks?: DialogueBlock[];
  storyboardFrames?: StoryboardFrame[];
  timelineFrames?: TimelineFrame[];
}

interface ScriptDialogueTurn {
  speaker: string;
  tone: string;
  text: string;
}

const ACTION_PREVIEW = 220;
const MAX_DIALOGUE_PREVIEW = 4;

function clipText(value: string, max = ACTION_PREVIEW): string {
  const t = (value || '').replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  return `${t.slice(0, max - 1).trimEnd()}…`;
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
        textValue(item.gist) ||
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
          textValue(item.tone) ||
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
  const fromDialogueBlocks = dialogueCaptionEntriesForOutlineItem(
    item,
    dialogueBlocks,
    storyboardFrames,
    timelineFrames,
  ).map((entry) => ({
    speaker: entry.character,
    tone: '',
    text: entry.text,
  }));
  if (fromDialogueBlocks.length > 0) return fromDialogueBlocks;
  if (hasDialogueLinkForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames)) {
    return [];
  }

  const fromGist = dialogueTurnsFromRecords(item.dialogueGist);
  if (fromGist.length > 0) return fromGist;
  const fromRecords = dialogueTurnsFromRecords(item.dialogueLines);
  if (fromRecords.length > 0) return fromRecords;
  const dialogue =
    fullDialogueForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames) ||
    textValue(item.dialogue);
  return dialogueTurnsFromText(dialogue);
}

export function ShotListView({
  skeletonPlan,
  scriptText,
  dialogueBlocks = [],
  storyboardFrames = [],
  timelineFrames = [],
}: ShotListViewProps) {
  const groups = useMemo(() => buildOutlineGroups(skeletonPlan), [skeletonPlan]);
  const beatCount = groups.reduce((sum, g) => sum + g.beats.length, 0);
  const [openScenes, setOpenScenes] = useState<Record<string, boolean>>({});

  const isOpen = (key: string, index: number) => {
    if (Object.prototype.hasOwnProperty.call(openScenes, key)) return openScenes[key];
    // First scene open by default — rest collapsed for digestible scan
    return index === 0;
  };

  const toggleScene = (key: string, index: number) => {
    setOpenScenes((current) => ({
      ...current,
      [key]: !isOpen(key, index),
    }));
  };

  if (groups.length === 0 && scriptText) {
    return (
      <div className="shot-list-view" data-testid="script-shot-list">
        <div className="shot-list-toolbar">
          <span>Script</span>
          <strong>Preparing structure…</strong>
        </div>
        <div className="shot-list-empty">Script structure is being prepared.</div>
      </div>
    );
  }

  if (groups.length === 0) {
    return (
      <div className="shot-list-view" data-testid="script-shot-list">
        <div className="shot-list-empty">No script beats yet. Run Stage 1 to build the outline.</div>
      </div>
    );
  }

  return (
    <div className="shot-list-view" data-testid="script-shot-list">
      <div className="shot-list-toolbar">
        <div className="shot-list-toolbar-copy">
          <span className="shot-list-kicker">Script</span>
          <strong>
            {groups.length} scene{groups.length === 1 ? '' : 's'}
            {beatCount > 0 ? ` · ${beatCount} beat${beatCount === 1 ? '' : 's'}` : ''}
          </strong>
          <p>
            All scenes and their beats (story units — not cameras). Ask Morpheus in chat to revise
            any beat, roster, or dialogue.
          </p>
        </div>
      </div>
      {groups.map((group, groupIndex) => {
        const open = isOpen(group.key, groupIndex);
        return (
          <section
            key={group.key}
            className={`shot-list-scene${open ? ' is-open' : ' is-collapsed'}`}
            aria-label={group.label}
            data-testid={`script-scene-${group.key}`}
          >
            <button
              type="button"
              className="shot-list-scene-toggle"
              aria-expanded={open}
              onClick={() => toggleScene(group.key, groupIndex)}
            >
              <div className="shot-list-scene-title">{group.label}</div>
              <span className="shot-list-scene-count">
                {group.beats.length} beat{group.beats.length === 1 ? '' : 's'}
                {group.location ? ` · ${group.location}` : ''}
              </span>
            </button>
            {(group.intent || group.entryState || group.exitState) && open ? (
              <div className="shot-list-scene-meta">
                {group.intent ? <p className="shot-list-scene-intent">{group.intent}</p> : null}
                {(group.entryState || group.exitState) ? (
                  <p className="shot-list-scene-states">
                    {group.entryState ? <span>In: {clipText(group.entryState, 120)}</span> : null}
                    {group.entryState && group.exitState ? <span aria-hidden="true"> → </span> : null}
                    {group.exitState ? <span>Out: {clipText(group.exitState, 120)}</span> : null}
                  </p>
                ) : null}
              </div>
            ) : null}
            {open ? (
              <div className="shot-list-cards">
                {group.beats.map((beat) => {
                  const dialogueTurns = dialogueTurnsForItem(
                    beat.item,
                    dialogueBlocks,
                    storyboardFrames,
                    timelineFrames,
                  );
                  const shownDialogue = dialogueTurns.slice(0, MAX_DIALOGUE_PREVIEW);
                  const moreDialogue = dialogueTurns.length - shownDialogue.length;
                  const action = clipText(beat.action, ACTION_PREVIEW);
                  const pending = action === 'Beat description pending.';
                  return (
                    <article
                      key={beat.key}
                      className="shot-list-card"
                      data-testid={`script-beat-${beat.key}`}
                    >
                      <div className="shot-list-card-topline">
                        <span>B{beat.beatNumber}</span>
                        <strong>{beat.title}</strong>
                        {beat.location ? <em>{beat.location}</em> : null}
                      </div>
                      {beat.intent && beat.intent !== beat.action ? (
                        <p className="shot-list-beat-intent">{clipText(beat.intent, 160)}</p>
                      ) : null}
                      {!pending ? <p className="shot-list-card-action">{action}</p> : null}
                      {(beat.entryState || beat.exitState) ? (
                        <p className="shot-list-blocking">
                          {beat.entryState ? `Entry: ${clipText(beat.entryState, 100)}` : ''}
                          {beat.entryState && beat.exitState ? ' · ' : ''}
                          {beat.exitState ? `Exit: ${clipText(beat.exitState, 100)}` : ''}
                        </p>
                      ) : null}
                      {shownDialogue.length > 0 ? (
                        <div
                          className="shot-list-dialogue-blocks"
                          aria-label={`Dialogue for beat ${beat.beatNumber}`}
                        >
                          {shownDialogue.map((turn, turnIndex) => (
                            <div
                              key={`${beat.key}-dialogue-${turnIndex}`}
                              className="shot-list-dialogue-turn"
                            >
                              {turn.speaker ? (
                                <div className="shot-list-dialogue-speaker">{turn.speaker}</div>
                              ) : null}
                              {turn.tone ? (
                                <div className="shot-list-dialogue-parenthetical">({turn.tone})</div>
                              ) : null}
                              <p className="shot-list-dialogue-line">{clipText(turn.text, 280)}</p>
                            </div>
                          ))}
                          {moreDialogue > 0 ? (
                            <p className="shot-list-dialogue-more">
                              +{moreDialogue} more line{moreDialogue === 1 ? '' : 's'}
                            </p>
                          ) : null}
                        </div>
                      ) : null}
                      {(beat.cast.length > 0 || beat.props.length > 0) ? (
                        <div className="shot-list-pills">
                          {beat.cast.slice(0, 6).map((name) => (
                            <span key={`cast-${name}`}>{name}</span>
                          ))}
                          {beat.props.slice(0, 3).map((name) => (
                            <span key={`prop-${name}`}>{name}</span>
                          ))}
                        </div>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}
