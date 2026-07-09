import type {
  DialogueBlock,
  OutlineTreeBeat,
  OutlineTreeScene,
  SkeletonPlan,
  StoryboardFrame,
  TimelineFrame,
} from '../types';
import {
  dialogueCaptionEntriesForOutlineItem,
  hasDialogueLinkForOutlineItem,
  fullDialogueForOutlineItem,
} from '../lib/dialogueDisplay';

interface ShotListViewProps {
  skeletonPlan?: SkeletonPlan | null;
  scriptText?: string | null;
  dialogueBlocks?: DialogueBlock[];
  storyboardFrames?: StoryboardFrame[];
  timelineFrames?: TimelineFrame[];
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

/** Best narrative body for a beat card (script UI — not camera direction). */
function beatActionText(item: Record<string, unknown>): string {
  return (
    textValue(item.whatHappens) ||
    textValue(item.actionSummary) ||
    textValue(item.beatIntent) ||
    textValue(item.narrativeBeat) ||
    textValue(item.line) ||
    textValue(item.description) ||
    textValue(item.title) ||
    'Beat description pending.'
  );
}

interface ScriptBeatCard {
  key: string;
  beatNumber: number;
  title: string;
  intent: string;
  entryState: string;
  exitState: string;
  action: string;
  location: string;
  cast: string[];
  props: string[];
  cameraCount: number;
  item: Record<string, unknown>;
}

interface ScriptSceneGroup {
  key: string;
  sceneNumber: number;
  label: string;
  intent: string;
  entryState: string;
  exitState: string;
  location: string;
  timeOfDay: string;
  cast: string[];
  beats: ScriptBeatCard[];
}

function sceneHeadingLabel(parts: {
  number: number;
  title?: string;
  timeOfDay?: string;
  location?: string;
}): string {
  const base = parts.number > 0 ? `Scene ${parts.number}` : 'Scene';
  return [base, parts.title, parts.timeOfDay, parts.location].filter(Boolean).join(' · ');
}

function groupsFromOutlineTree(scenes: OutlineTreeScene[]): ScriptSceneGroup[] {
  return scenes.map((scene, sceneIndex) => {
    const sceneNumber = scene.number ?? sceneIndex + 1;
    const location = textValue(scene.locationId);
    const timeOfDay = textValue(scene.timeOfDay);
    const beats = (scene.beats || []).map((beat: OutlineTreeBeat, beatIndex) => {
      const beatNumber = beat.number ?? beatIndex + 1;
      const item: Record<string, unknown> = {
        ...beat,
        sceneId: scene.sceneId || scene.id,
        sceneNumber,
        beatId: beat.beatId || beat.id,
        whatHappens: (beat as OutlineTreeBeat & { whatHappens?: string }).whatHappens,
        dialogueGist: (beat as OutlineTreeBeat & { dialogueGist?: unknown }).dialogueGist,
        dialogueLines: (beat as OutlineTreeBeat & { dialogueLines?: unknown }).dialogueLines,
        cast: beat.castPresent,
        props: (beat as OutlineTreeBeat & { propsPresent?: string[] }).propsPresent,
      };
      return {
        key: beat.id || beat.beatId || `${scene.id}-beat-${beatNumber}`,
        beatNumber,
        title: textValue(beat.title) || `Beat ${beatNumber}`,
        intent: textValue(beat.beatIntent),
        entryState: textValue(beat.entryState),
        exitState: textValue(beat.exitState),
        action: beatActionText(item),
        location: textValue(beat.locationId) || location,
        cast: listValue(beat.castPresent),
        props: listValue((beat as OutlineTreeBeat & { propsPresent?: string[] }).propsPresent),
        cameraCount: beat.cameraCount ?? beat.cameras?.length ?? 0,
        item,
      };
    });

    // Virtual-only tree with no beat bodies: synthesize one beat from scene narrative.
    if (beats.length === 0) {
      const item: Record<string, unknown> = {
        sceneId: scene.sceneId || scene.id,
        sceneNumber,
        beatId: scene.sceneId || scene.id,
        whatHappens: (scene as OutlineTreeScene & { whatHappens?: string }).whatHappens,
        beatIntent: scene.sceneIntent,
        entryState: scene.entryState,
        exitState: scene.exitState,
        cast: scene.castPresent,
        props: (scene as OutlineTreeScene & { propsPresent?: string[] }).propsPresent,
        locationId: scene.locationId,
      };
      beats.push({
        key: `${scene.id}-primary`,
        beatNumber: 1,
        title: textValue(scene.title) || 'Primary beat',
        intent: textValue(scene.sceneIntent),
        entryState: textValue(scene.entryState),
        exitState: textValue(scene.exitState),
        action: beatActionText(item),
        location,
        cast: listValue(scene.castPresent),
        props: listValue((scene as OutlineTreeScene & { propsPresent?: string[] }).propsPresent),
        cameraCount: scene.cameraCount ?? 0,
        item,
      });
    }

    return {
      key: scene.id || scene.sceneId || `scene-${sceneNumber}`,
      sceneNumber,
      label: sceneHeadingLabel({
        number: sceneNumber,
        title: textValue(scene.title),
        timeOfDay,
        location,
      }),
      intent: textValue(scene.sceneIntent),
      entryState: textValue(scene.entryState),
      exitState: textValue(scene.exitState),
      location,
      timeOfDay,
      cast: listValue(scene.castPresent),
      beats,
    };
  });
}

function groupsFromSkeletonScenes(plan: SkeletonPlan): ScriptSceneGroup[] {
  const scenes = plan.scenes || [];
  if (!scenes.length) return [];
  return scenes.map((scene, index) => {
    const raw = scene as unknown as Record<string, unknown>;
    const sceneNumber = Number(raw.number || raw.sceneNumber || index + 1) || index + 1;
    const sceneId = textValue(raw.id || raw.sceneId) || `scene-${sceneNumber}`;
    const location = textValue(raw.location || raw.locationId);
    const timeOfDay = textValue(raw.timeOfDay);
    const title = textValue(raw.title || raw.heading);
    const item: Record<string, unknown> = {
      ...raw,
      sceneId,
      sceneNumber,
      beatId: textValue(raw.beatId) || sceneId,
      whatHappens: raw.whatHappens || raw.description,
      cast: raw.characters || raw.cast,
      props: raw.propsPresent || raw.props,
    };
    return {
      key: sceneId,
      sceneNumber,
      label: sceneHeadingLabel({ number: sceneNumber, title, timeOfDay, location }),
      intent: textValue(raw.beatIntent || raw.sceneIntent),
      entryState: textValue(raw.entryState || raw.entryConditions),
      exitState: textValue(raw.exitState || raw.exitConditions),
      location,
      timeOfDay,
      cast: listValue(raw.characters || raw.cast),
      beats: [
        {
          key: textValue(raw.beatId) || sceneId,
          beatNumber: 1,
          title: title || `Beat 1`,
          intent: textValue(raw.beatIntent || raw.sceneIntent),
          entryState: textValue(raw.entryState || raw.entryConditions),
          exitState: textValue(raw.exitState || raw.exitConditions),
          action: beatActionText(item),
          location,
          cast: listValue(raw.characters || raw.cast),
          props: listValue(raw.propsPresent || raw.props),
          cameraCount: Number(raw.estimatedFrames || (Array.isArray(raw.frames) ? raw.frames.length : 0) || 0),
          item,
        },
      ],
    };
  });
}

/**
 * Legacy outlineSections kind=beats used to be frame cards.
 * Collapse by scene → one narrative beat (prefer beat-level fields; else merge).
 */
function groupsFromOutlineSectionItems(items: Record<string, unknown>[]): ScriptSceneGroup[] {
  const groups: ScriptSceneGroup[] = [];
  for (const item of items) {
    const sceneId =
      textValue(item.sceneId) ||
      textValue(item.parentSceneId) ||
      `scene-${textValue(item.sceneNumber) || groups.length + 1}`;
    let group = groups.find((entry) => entry.key === sceneId);
    const sceneNumber = Number(item.sceneNumber) || groups.length + 1;
    if (!group) {
      group = {
        key: sceneId,
        sceneNumber,
        label: sceneHeadingLabel({
          number: sceneNumber,
          title: textValue(item.sceneTitle) || textValue(item.title),
          timeOfDay: textValue(item.beatTimeOfDay),
          location: textValue(item.beatPrimaryLocation) || textValue(item.locationId),
        }),
        intent: textValue(item.sceneIntent) || textValue(item.beatIntent),
        entryState: textValue(item.entryState),
        exitState: textValue(item.exitState),
        location: textValue(item.beatPrimaryLocation) || textValue(item.locationId),
        timeOfDay: textValue(item.beatTimeOfDay),
        cast: listValue(item.beatCastPresent || item.cast),
        beats: [],
      };
      groups.push(group);
    }

    const isFrameLeaf =
      item.focusType === 'outline_frame' ||
      item.localFrame != null ||
      Boolean(textValue(item.frameId));
    const beatId = textValue(item.beatId) || (isFrameLeaf ? sceneId : textValue(item.id)) || sceneId;

    // Prefer one card per beatId; collapse multiple frame leaves into that beat.
    let beat = group.beats.find((b) => b.key === beatId || b.item.beatId === beatId);
    if (!beat) {
      beat = {
        key: beatId,
        beatNumber: group.beats.length + 1,
        title: textValue(item.title) || textValue(item.name) || `Beat ${group.beats.length + 1}`,
        intent: textValue(item.beatIntent),
        entryState: textValue(item.entryState),
        exitState: textValue(item.exitState),
        action: beatActionText(item),
        location: textValue(item.locationId) || group.location,
        cast: listValue(item.cast || item.beatCastPresent),
        props: listValue(item.props || item.beatPropsPresent),
        cameraCount: Number(item.cameraCount) || (isFrameLeaf ? 1 : 0),
        item: { ...item, beatId, sceneId },
      };
      group.beats.push(beat);
    } else if (isFrameLeaf) {
      beat.cameraCount += 1;
      // Keep first strong action; if still pending, upgrade from this frame's narrative.
      if (beat.action === 'Beat description pending.' || beat.action.length < 12) {
        const next = beatActionText(item);
        if (next && next !== 'Beat description pending.') beat.action = next;
      }
      const cast = listValue(item.cast);
      for (const name of cast) {
        if (!beat.cast.includes(name)) beat.cast.push(name);
      }
      // Merge dialogue lines into the beat item for caption resolution
      const existing = Array.isArray(beat.item.dialogueLines) ? [...(beat.item.dialogueLines as unknown[])] : [];
      const more = Array.isArray(item.dialogueLines) ? (item.dialogueLines as unknown[]) : [];
      beat.item = {
        ...beat.item,
        dialogueLines: [...existing, ...more],
        dialogue: textValue(beat.item.dialogue) || textValue(item.dialogue),
      };
    }
  }
  return groups;
}

function buildScriptGroups(skeletonPlan?: SkeletonPlan | null): ScriptSceneGroup[] {
  const treeScenes = skeletonPlan?.outlineTree?.scenes;
  if (Array.isArray(treeScenes) && treeScenes.length > 0) {
    return groupsFromOutlineTree(treeScenes);
  }

  const fromScenes = skeletonPlan ? groupsFromSkeletonScenes(skeletonPlan) : [];
  if (fromScenes.length > 0) return fromScenes;

  const sectionItems =
    skeletonPlan?.outlineSections
      ?.find((section) => section.kind === 'beats' || section.kind === 'scenes')
      ?.items
      ?.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object')) ?? [];
  return groupsFromOutlineSectionItems(sectionItems);
}

export function ShotListView({
  skeletonPlan,
  scriptText,
  dialogueBlocks = [],
  storyboardFrames = [],
  timelineFrames = [],
}: ShotListViewProps) {
  const groups = buildScriptGroups(skeletonPlan);
  const beatCount = groups.reduce((sum, g) => sum + g.beats.length, 0);

  if (groups.length === 0 && scriptText) {
    return (
      <div className="shot-list-view">
        <div className="shot-list-toolbar">
          <span>0 scenes</span>
        </div>
        <div className="shot-list-empty">Script structure is being prepared.</div>
      </div>
    );
  }

  return (
    <div className="shot-list-view">
      <div className="shot-list-toolbar">
        <span>
          {groups.length} scene{groups.length === 1 ? '' : 's'}
          {beatCount > 0 ? ` · ${beatCount} beat${beatCount === 1 ? '' : 's'}` : ''}
        </span>
      </div>
      {groups.map((group) => (
        <section key={group.key} className="shot-list-scene" aria-label={group.label}>
          <div className="shot-list-scene-title">{group.label}</div>
          {(group.intent || group.entryState || group.exitState) ? (
            <div className="shot-list-scene-meta">
              {group.intent ? <p className="shot-list-scene-intent">{group.intent}</p> : null}
              {(group.entryState || group.exitState) ? (
                <p className="shot-list-scene-states">
                  {group.entryState ? <span>In: {group.entryState}</span> : null}
                  {group.entryState && group.exitState ? <span aria-hidden="true"> → </span> : null}
                  {group.exitState ? <span>Out: {group.exitState}</span> : null}
                </p>
              ) : null}
            </div>
          ) : null}
          <div className="shot-list-cards">
            {group.beats.map((beat) => {
              const dialogueTurns = dialogueTurnsForItem(
                beat.item,
                dialogueBlocks,
                storyboardFrames,
                timelineFrames,
              );
              return (
                <article key={beat.key} className="shot-list-card">
                  <div className="shot-list-card-topline">
                    <span>B{beat.beatNumber}</span>
                    <strong>{beat.title}</strong>
                    {beat.location ? <em>{beat.location}</em> : null}
                    {beat.cameraCount > 0 ? (
                      <em className="shot-list-camera-count">
                        {beat.cameraCount} camera{beat.cameraCount === 1 ? '' : 's'}
                      </em>
                    ) : null}
                  </div>
                  {beat.intent && beat.intent !== beat.action ? (
                    <p className="shot-list-beat-intent">{beat.intent}</p>
                  ) : null}
                  <p className="shot-list-card-action">{beat.action}</p>
                  {(beat.entryState || beat.exitState) ? (
                    <p className="shot-list-blocking">
                      {beat.entryState ? `Entry: ${beat.entryState}` : ''}
                      {beat.entryState && beat.exitState ? ' · ' : ''}
                      {beat.exitState ? `Exit: ${beat.exitState}` : ''}
                    </p>
                  ) : null}
                  {dialogueTurns.length > 0 ? (
                    <div className="shot-list-dialogue-blocks" aria-label={`Dialogue for beat ${beat.beatNumber}`}>
                      {dialogueTurns.map((turn, turnIndex) => (
                        <div key={`${beat.key}-dialogue-${turnIndex}`} className="shot-list-dialogue-turn">
                          {turn.speaker ? <div className="shot-list-dialogue-speaker">{turn.speaker}</div> : null}
                          {turn.tone ? <div className="shot-list-dialogue-parenthetical">({turn.tone})</div> : null}
                          <p className="shot-list-dialogue-line">{turn.text}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  {(beat.cast.length > 0 || beat.props.length > 0) ? (
                    <div className="shot-list-pills">
                      {beat.cast.slice(0, 5).map((name) => (
                        <span key={`cast-${name}`}>{name}</span>
                      ))}
                      {beat.props.slice(0, 4).map((name) => (
                        <span key={`prop-${name}`}>{name}</span>
                      ))}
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
