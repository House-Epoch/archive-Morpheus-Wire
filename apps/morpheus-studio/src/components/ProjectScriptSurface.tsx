import { useMemo } from 'react';
import { displayName } from '../lib/entityDisplayNames';
import { humanizeStoryText } from '../lib/humanizeStoryText';
import { journeyAuthoringProgress, journeyProgressLabel } from '../lib/projectJourney';
import {
  formatPacketValue,
  isOutlinePackageAvailable,
  isScriptsPackageAvailable,
  scriptsContainerTitle,
} from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import { projectExecutionForDisplay } from './workerActivityState';
import type { OutlineMoment, StoryAtomPacketRecord } from '../types';
import { ProjectEvent, type ProjectDialogueLine, type ProjectEventModel } from './ProjectEvent';

function unique(values: string[]): string[] {
  return [...new Set(values.map((value) => value.trim()).filter(Boolean))];
}

function packetName(row: StoryAtomPacketRecord, names: Record<string, string>): string {
  const named = formatPacketValue(row.strings?.name);
  const cid = String(row.cid || '').trim();
  return named || (cid ? displayName(cid, names) : '');
}

function packetNames(rows: StoryAtomPacketRecord[] | null | undefined, names: Record<string, string>): string[] {
  return unique((rows || []).map((row) => packetName(row, names)));
}

function packetDialogue(
  rows: StoryAtomPacketRecord[] | null | undefined,
  names: Record<string, string>,
): ProjectDialogueLine[] {
  return (rows || []).flatMap((row, index) => {
    const strings = row.strings || {};
    const text = humanizeStoryText(
      formatPacketValue(strings.text) || formatPacketValue(strings.line) || formatPacketValue(strings.dialogue),
      names,
    );
    if (!text) return [];
    const rawSpeaker = formatPacketValue(strings.speaker) || formatPacketValue(strings.character) || 'Dialogue';
    const speaker = displayName(rawSpeaker, names);
    const delivery = formatPacketValue(strings.delivery) || formatPacketValue(strings.performance);
    const tone = formatPacketValue(strings.tone);
    return [{
      id: String(row.cid || `${rawSpeaker}-${index}-${text}`),
      speaker,
      text,
      parenthetical: unique([delivery, tone && tone !== delivery ? tone : '']).join(', ') || undefined,
    }];
  });
}

function appendDialogue(target: ProjectDialogueLine[], additions: ProjectDialogueLine[]) {
  const seen = new Set(target.map((line) => line.id || `${line.speaker}:${line.text}`));
  for (const line of additions) {
    const key = line.id || `${line.speaker}:${line.text}`;
    if (!seen.has(key)) {
      target.push(line);
      seen.add(key);
    }
  }
}

function appendStrings(target: string[], additions: string[]) {
  const seen = new Set(target);
  for (const value of additions.map((item) => item.trim()).filter(Boolean)) {
    if (!seen.has(value)) {
      target.push(value);
      seen.add(value);
    }
  }
}

function numberValue(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

/**
 * One living Project document. Early Story Atom sockets create the chr_ events;
 * later outline/script packets enrich those same ids with dialogue and detail.
 * The renderer therefore never swaps an early "story" screen for a separate,
 * stale script screen.
 */
export function ProjectScriptSurface() {
  const {
    currentProject,
    executionState,
    workers = [],
    entities,
    outlineSockets,
    outlinePackage,
    scriptsPackage,
    scriptText,
  } = useMorpheusStore();

  const authoring = journeyAuthoringProgress(projectExecutionForDisplay(workers, executionState));
  const isWorking = authoring?.working ?? (currentProject?.status === 'generating_assets' || currentProject?.status === 'generating_script');

  const events = useMemo(() => {
    const names = Object.fromEntries(entities.filter((entity) => entity.id).map((entity) => [entity.id, entity.name || entity.id]));
    const byId = new Map<string, ProjectEventModel>();
    let fallbackSequence = 1;

    const ensure = (id: string, sequence: number, title: string): ProjectEventModel => {
      const key = id || `project-moment-${fallbackSequence}`;
      const existing = byId.get(key);
      if (existing) {
        if (title && (!existing.title || existing.title.startsWith('Moment '))) existing.title = title;
        if (sequence > 0 && existing.sequence <= 0) existing.sequence = sequence;
        return existing;
      }
      const created: ProjectEventModel = {
        id: key,
        sequence: sequence || fallbackSequence,
        title: title || `Moment ${sequence || fallbackSequence}`,
        dialogue: [],
        action: [],
        participants: [],
        locations: [],
        props: [],
        production: [],
        refining: false,
      };
      fallbackSequence = Math.max(fallbackSequence + 1, created.sequence + 1);
      byId.set(key, created);
      return created;
    };

    const socketValues = outlineSockets?.values || {};
    const socketMoments = Array.isArray(socketValues['outline.items'])
      ? socketValues['outline.items'] as OutlineMoment[]
      : [];
    socketMoments.forEach((moment, index) => {
      const id = String(moment.id || `chr_${String(index + 1).padStart(4, '0')}`);
      const event = ensure(id, numberValue(moment.lane_seq, index + 1), String(moment.line || '').trim());
      appendStrings(event.participants, (moment.participants || []).map(String));
      appendDialogue(event.dialogue, (moment.dialogueLines || []).flatMap((line, lineIndex) => {
        const text = String(line.text || '').trim();
        if (!text) return [];
        return [{
          id: String(line.id || `${id}-socket-dialogue-${lineIndex}`),
          speaker: String(line.speaker || 'Dialogue'),
          text,
        }];
      }));
    });

    if (isOutlinePackageAvailable(outlinePackage) && outlinePackage) {
      (outlinePackage.events || []).forEach((row, index) => {
        const id = String(row.cid || row.chr?.cid || `chr_${String(index + 1).padStart(4, '0')}`);
        const strings = row.chr?.strings || {};
        const title = humanizeStoryText(formatPacketValue(strings.line), names);
        const event = ensure(id, numberValue(strings.lane_seq, index + 1), title);
        appendStrings(event.participants, packetNames(row.bodies, names));
        appendStrings(event.locations, packetNames(row.places, names));
        appendStrings(event.props, packetNames(row.props, names));
        appendDialogue(event.dialogue, packetDialogue(row.dialogue, names));
        appendStrings(event.action, (row.motion || []).map((motion) => humanizeStoryText(
          formatPacketValue(motion.strings?.line)
            || formatPacketValue(motion.strings?.text)
            || formatPacketValue(motion.strings?.action)
            || formatPacketValue(motion.strings?.path),
          names,
        )).filter(Boolean));
      });
    }

    if (isScriptsPackageAvailable(scriptsPackage) && scriptsPackage) {
      const containers = scriptsPackage.containers || [];
      const allFrames = [
        ...containers.flatMap((container) => (container.frames || []).map((frame) => ({ frame, container }))),
        ...(scriptsPackage.orphans || []).map((frame) => ({ frame, container: null })),
      ];
      allFrames.forEach(({ frame, container }, index) => {
        const picture = frame.picture?.strings || {};
        const eventId = formatPacketValue(picture.evt_id) || formatPacketValue(picture.chr_id) || String(frame.cid || container?.cid || `script-${index + 1}`);
        const action = humanizeStoryText(
          formatPacketValue(picture.composition) || formatPacketValue(picture.description) || formatPacketValue(picture.focus),
          names,
        );
        const containerTitle = container ? humanizeStoryText(scriptsContainerTitle(container), names) : '';
        const event = ensure(eventId, numberValue(picture.delivery_order, index + 1), containerTitle || action);
        appendDialogue(event.dialogue, packetDialogue(frame.dialogue, names));
        appendStrings(event.participants, [...packetNames(frame.bodies, names), ...packetNames(frame.extras, names)]);
        appendStrings(event.locations, packetNames(frame.places, names));
        appendStrings(event.props, packetNames(frame.props, names));
        if (action && action !== event.title) appendStrings(event.action, [action]);
        const shot = formatPacketValue(picture.shot);
        const angle = formatPacketValue(picture.angle);
        const frameNumber = formatPacketValue(picture.delivery_order);
        appendStrings(event.production, [[shot, angle].filter(Boolean).join(' · '), frameNumber ? `Frame ${frameNumber}` : ''].filter(Boolean));
      });
    }

    const result = [...byId.values()].sort((a, b) => a.sequence - b.sequence);
    if (isWorking && result.length) {
      result.forEach((event, index) => {
        event.refining = event.dialogue.length === 0 || index === result.length - 1;
      });
    }
    return result;
  }, [isWorking, entities, outlinePackage, outlineSockets, scriptsPackage]);

  const progress = authoring?.label ?? journeyProgressLabel(currentProject?.status);

  return (
    <div className="project-script-surface" data-testid="project-script-surface">
      <header className="project-script-head">
        <div>
          <span className="project-script-kicker">Project</span>
          <h2>{currentProject?.name || 'Your project'}</h2>
        </div>
        {progress ? <span className={`project-script-progress${isWorking ? ' is-working' : ''}`}>{progress}</span> : null}
      </header>

      {events.length ? (
        <div className="project-event-list">
          {events.map((event) => <ProjectEvent key={event.id} event={event} entities={entities} />)}
        </div>
      ) : (
        <div className="project-script-empty" data-testid="project-script-empty">
          <strong>{isWorking ? 'Writing your project' : 'Project details are not here yet'}</strong>
          <p>{isWorking ? 'The first story moments will appear here as soon as they are written.' : 'Your story and dialogue will build here.'}</p>
          {scriptText ? <p className="project-script-legacy-note">A legacy script exists and will appear when it can be matched to story moments.</p> : null}
        </div>
      )}
    </div>
  );
}
