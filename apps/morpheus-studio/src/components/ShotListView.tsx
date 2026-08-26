import type { DialogueBlock, ScriptProjectionScene, SkeletonPlan, StoryboardFrame, TimelineFrame } from '../types';
import {
  dialogueCaptionEntriesForOutlineItem,
  hasDialogueLinkForOutlineItem,
  fullDialogueForOutlineItem,
} from '../lib/dialogueDisplay';
import { displayName, displayState } from '../lib/entityDisplayNames';

interface ShotListViewProps {
  skeletonPlan?: SkeletonPlan | null;
  scriptText?: string | null;
  dialogueBlocks?: DialogueBlock[];
  storyboardFrames?: StoryboardFrame[];
  timelineFrames?: TimelineFrame[];
  /**
   * Graph id → the name the user gave it. The outline items carry ids
   * (`cast_lyra`, `loc_high_forest`), and printing those raw put database
   * keys on the page. Anything not in here falls back to a readable
   * version of the id rather than the id itself.
   */
  entityNames?: Record<string, string>;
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

function dialogueTurnKey(turn: ScriptDialogueTurn): string {
  return `${turn.speaker.toLowerCase()}|${turn.text.toLowerCase()}`;
}

function dedupeDialogueTurns(turns: ScriptDialogueTurn[]): ScriptDialogueTurn[] {
  const out: ScriptDialogueTurn[] = [];
  const seen = new Set<string>();
  for (const turn of turns) {
    const text = turn.text.trim();
    if (!text) continue;
    const key = dialogueTurnKey({ ...turn, text });
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ ...turn, text });
  }
  return out;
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
  if (fromDialogueBlocks.length > 0) return dedupeDialogueTurns(fromDialogueBlocks);
  if (hasDialogueLinkForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames)) {
    return [];
  }

  const fromRecords = dialogueTurnsFromRecords(item.dialogueLines);
  if (fromRecords.length > 0) return dedupeDialogueTurns(fromRecords);
  // Only fall back to free-text parsing when there are no structured lines —
  // item.dialogue is often a collapsed first-line copy of dialogueLines.
  if (Array.isArray(item.dialogueLines) && item.dialogueLines.length > 0) {
    return [];
  }
  const dialogue =
    fullDialogueForOutlineItem(item, dialogueBlocks, storyboardFrames, timelineFrames) ||
    textValue(item.dialogue);
  return dedupeDialogueTurns(dialogueTurnsFromText(dialogue));
}

function sceneKey(item: Record<string, unknown>): string {
  return textValue(item.sceneId) || `scene-${textValue(item.sceneNumber) || 'unknown'}`;
}

// The graph's `shot_description` is a machine-facing direction prompt: the
// composition values and the directing contract's `key: value` pairs joined
// with "; " (see pipeline/graph/parser/core.py, contract_lines). Rendering it
// raw buries the one readable action line under a wall of duplicated tokens.
// Detect that shape and pull out the structured pieces so the card can show
// a human shot description with the full direction behind a toggle.
const CONTRACT_KEY_RE = /^([a-z][a-z _]{1,30}):\s*(.+)$/;

function parseDirectionContract(value: string): Record<string, string> {
  const fields: Record<string, string> = {};
  for (const segment of value.split(';')) {
    const match = segment.trim().match(CONTRACT_KEY_RE);
    if (match) {
      const key = match[1].trim().replace(/\s+/g, '_');
      if (!(key in fields)) fields[key] = match[2].trim();
    }
  }
  return fields;
}

function looksLikeDirectionContract(value: string): boolean {
  return value.includes('; shot: ') || value.includes('shot type') || (value.length > 240 && value.split(';').length > 6);
}

interface ShotCardText {
  action: string;
  blocking: string;
}

function shotCardText(item: Record<string, unknown>): ShotCardText {
  const rawDescription = textValue(item.description);
  const rawShotDescription = textValue(item.shotDescription) || rawDescription;
  const isContract = looksLikeDirectionContract(rawShotDescription);
  const contract = isContract ? parseDirectionContract(rawShotDescription) : {};
  const blocking = textValue(item.blocking) || contract.blocking || '';

  const action =
    textValue(item.actionSummary) ||
    (!looksLikeDirectionContract(rawDescription) ? rawDescription : '') ||
    blocking ||
    textValue(item.narrativeBeat) ||
    contract.blocking ||
    'Frame direction pending.';

  const blockingIsEcho = !blocking
    || action.toLowerCase().includes(blocking.toLowerCase())
    || blocking.toLowerCase().includes(action.toLowerCase());
  return {
    action,
    blocking: blockingIsEcho ? '' : blocking,
  };
}

function sceneLabel(item: Record<string, unknown>, names?: Record<string, string>): string {
  const number = textValue(item.sceneNumber);
  const base = item.isPanel
    ? (number ? `Page ${number}` : textValue(item.sceneId) || 'Page')
    : number
      ? (item.isBeat || item.frameId ? `Scene ${number}` : `Beat ${number}`)
      : textValue(item.sceneId) || (item.isBeat || item.frameId ? 'Scene' : 'Beat');
  const timeOfDay = textValue(item.beatTimeOfDay);
  const location =
    textValue(item.beatPrimaryLocation) || displayName(textValue(item.locationId), names);
  return [base, timeOfDay, location].filter(Boolean).join(' · ');
}

export function ShotListView({
  skeletonPlan,
  scriptText,
  dialogueBlocks = [],
  storyboardFrames = [],
  timelineFrames = [],
  entityNames,
}: ShotListViewProps) {
  const scriptScenes = skeletonPlan?.scriptProjection?.scenes ?? [];
  const scriptFrameItems = scriptScenes.flatMap((scene: ScriptProjectionScene) => (
    (scene.frames ?? []).map((frame) => ({
      sceneId: scene.sceneId,
      sceneNumber: scene.number,
      beatPrimaryLocation: scene.location,
      locationId: frame.locationId || scene.locationId,
      localFrame: frame.localFrame,
      frameId: frame.frameId,
      description: frame.description,
      actionSummary: frame.actionSummary || frame.description,
      dialogue: frame.dialogue,
      dialogueLines: frame.dialogueLines,
      isBeat: false,
      evtId: frame.evtId,
      chrId: frame.chrId,
    }))
  ));
  const beatItems = scriptFrameItems.length > 0
    ? scriptFrameItems
    : skeletonPlan?.outlineSections
      ?.find((section) => section.kind === 'beats')
      ?.items
      ?.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) ?? [];

  const grouped = beatItems.reduce<Array<{ key: string; label: string; items: Record<string, unknown>[] }>>((acc, item) => {
    const key = sceneKey(item);
    let group = acc.find((entry) => entry.key === key);
    if (!group) {
      group = { key, label: sceneLabel(item, entityNames), items: [] };
      acc.push(group);
    }
    group.items.push(item);
    return acc;
  }, []);

  if (grouped.length === 0) {
    // Prefer scene-level cards when beats/moments have not been projected yet
    // but the skeleton already has authored scenes (SCRIPT REVIEW window).
    const sceneCards = skeletonPlan?.scenes ?? [];
    if (sceneCards.length > 0) {
      return (
        <div className="shot-list-view">
          <div className="shot-list-toolbar">
            <span>{sceneCards.length} scene{sceneCards.length === 1 ? '' : 's'}</span>
          </div>
          <div className="shot-list-cards">
            {sceneCards.map((scene, index) => {
              const number = String(scene.number ?? index + 1);
              const title = scene.title || scene.heading || `Scene ${number}`;
              const synopsis =
                textValue(scene.synopsis)
                || textValue(scene.summary)
                || textValue(scene.description)
                || textValue(scene.entryConditions);
              const location =
                textValue(scene.location)
                || displayName(textValue(scene.locationId), entityNames);
              return (
                <article key={scene.id || `scene-${number}`} className="shot-list-card">
                  <div className="shot-list-card-topline">
                    <span>Scene {number}</span>
                    {location ? <em>{location}</em> : null}
                  </div>
                  <p className="shot-list-card-action">{synopsis || title}</p>
                </article>
              );
            })}
          </div>
        </div>
      );
    }
    return (
      <div className="shot-list-view">
        <div className="shot-list-toolbar">
          <span>0 beats</span>
        </div>
        <div className="shot-list-empty">
          {scriptText
            ? 'Script structure is being prepared.'
            : 'Script cards appear here once scenes and beats are authored.'}
        </div>
      </div>
    );
  }

  const unit = beatItems.some((item) => Boolean(item.isPanel))
    ? 'panel'
    : beatItems.some((item) => Boolean(item.isBeat))
      ? 'beat'
      : 'frame';

  return (
    <div className="shot-list-view">
      <div className="shot-list-toolbar">
        <span>{beatItems.length} {unit}{beatItems.length === 1 ? '' : 's'}</span>
      </div>
      {grouped.map((group) => {
        // Within a scene, each speaker+line paints once. Later beats that
        // re-link the same dialogue stay silent instead of repeating copy.
        const seenSceneDialogue = new Set<string>();
        return (
        <section key={group.key} className="shot-list-scene" aria-label={group.label}>
          <div className="shot-list-scene-title">{group.label}</div>
          <div className="shot-list-cards">
            {group.items.map((item, index) => {
              const localFrame = textValue(item.localFrame) || String(index + 1);
              const location = displayName(textValue(item.locationId), entityNames);
              const cast = listValue(item.cast).map((id) => displayName(id, entityNames));
              const props = listValue(item.props).map((id) => displayName(id, entityNames));
              const dialogueTurns = dialogueTurnsForItem(item, dialogueBlocks, storyboardFrames, timelineFrames)
                .filter((turn) => {
                  const key = dialogueTurnKey(turn);
                  if (seenSceneDialogue.has(key)) return false;
                  seenSceneDialogue.add(key);
                  return true;
                });
              const { action, blocking } = shotCardText(item);
              const narratives = Array.isArray(item.narratives)
                ? item.narratives.map((value) => textValue(value)).filter(Boolean)
                : [];
              const sublocation = displayName(textValue(item.sublocationId), entityNames);
              const stateLabels = [
                ...(Array.isArray(item.castStates) ? item.castStates : []),
                ...(Array.isArray(item.propStates) ? item.propStates : []),
              ].map((state) => {
                if (!state || typeof state !== 'object') return '';
                const value = state as Record<string, unknown>;
                const entity = textValue(value.entityId);
                const stateId = textValue(value.stateId);
                return displayState(entity, stateId, entityNames);
              }).filter(Boolean);
              return (
                <article key={`${group.key}-${localFrame}-${index}`} className="shot-list-card">
                  <div className="shot-list-card-topline">
                    <span>{item.isPanel ? `Panel ${localFrame}` : item.isBeat ? `Beat ${localFrame}` : `F${localFrame}`}</span>
                    {location ? <em>{location}</em> : null}
                  </div>
                  <p className="shot-list-card-action">{action}</p>
                  {(narratives.length > 0 || sublocation) ? (
                    <div className="shot-list-context-line">
                      {narratives.map((narrative) => <span key={`narrative-${narrative}`}>{narrative}</span>)}
                      {sublocation ? <span>{sublocation}</span> : null}
                    </div>
                  ) : null}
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
                  {(cast.length > 0 || props.length > 0 || stateLabels.length > 0) ? (
                    <div className="shot-list-pills">
                      {cast.slice(0, 5).map((name) => <span key={`cast-${name}`}>{name}</span>)}
                      {props.slice(0, 4).map((name) => <span key={`prop-${name}`}>{name}</span>)}
                      {stateLabels.slice(0, 8).map((name) => <span key={`state-${name}`}>{name}</span>)}
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </section>
        );
      })}
    </div>
  );
}
