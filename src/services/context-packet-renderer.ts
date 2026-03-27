import type {
  ContextPacketField,
  ContextPacketThreadTag,
  NarrativeContextPacket,
} from './context-packets.js';

function humanizeFieldName(fieldName: string): string {
  return fieldName.replace(/_/g, ' ');
}

function truncateValue(value: string, maxLength = 220): string {
  if (value.length <= maxLength) return value;
  return `${value.slice(0, Math.max(0, maxLength - 3)).trim()}...`;
}

function formatFieldLines(fields: ContextPacketField[], limit = fields.length): string {
  return fields
    .slice(0, limit)
    .map((field) => `- ${humanizeFieldName(field.fieldName)}: ${truncateValue(field.value)}`)
    .join('\n');
}

function formatThreadLines(tags: ContextPacketThreadTag[]): string {
  return tags
    .map((tag) => `- ${tag.name}${tag.inherited ? ' (inherited)' : ''}${tag.intensity != null ? ` [${tag.intensity.toFixed(2)}]` : ''}`)
    .join('\n');
}

export function renderNarrativeContextPacketSections(packet: NarrativeContextPacket): string[] {
  const sections: string[] = [];

  if (packet.ancestors.seriesSummary) {
    sections.push(`SERIES CONTEXT:\n${packet.ancestors.seriesSummary}`);
  }
  if (packet.ancestors.seasonSummary) {
    sections.push(`SEASON CONTEXT:\n${packet.ancestors.seasonSummary}`);
  }
  if (packet.ancestors.episodeSummary) {
    sections.push(`EPISODE CONTEXT:\n${packet.ancestors.episodeSummary}`);
  }
  if (packet.world.fields.length > 0) {
    sections.push(`WORLD CANON:\n${formatFieldLines(packet.world.fields, 12)}`);
  }
  if (packet.threads.active.length > 0) {
    sections.push(`ACTIVE THREADS:\n${formatThreadLines(packet.threads.active)}`);
  } else if (packet.threads.focusThreadName) {
    sections.push(`ACTIVE THREADS:\n- ${packet.threads.focusThreadName}`);
  }
  if (packet.scene) {
    const sceneLines = [
      `- title: ${packet.scene.title || 'Untitled scene'}`,
      packet.scene.location ? `- location: ${packet.scene.location}` : null,
      packet.scene.timeOfDay ? `- time of day: ${packet.scene.timeOfDay}` : null,
      packet.scene.explicitTime ? `- explicit time: ${packet.scene.explicitTime}` : null,
      packet.scene.entities.length > 0
        ? `- present entities: ${packet.scene.entities.map((entity) => entity.name).join(', ')}`
        : null,
    ].filter((line): line is string => Boolean(line));

    sections.push(`SCENE CONTEXT:\n${sceneLines.join('\n')}`);

    if (packet.scene.projectedParagraphs && packet.scene.projectedParagraphs.length > 0) {
      sections.push(`SCENE BEAT PROJECTION:\n${packet.scene.projectedParagraphs.join('\n\n')}`);
    }
  }
  if (packet.beat) {
    const beatLines = [
      `- type: ${packet.beat.beatType}`,
      packet.beat.shorthandLine ? `- shorthand: ${packet.beat.shorthandLine}` : null,
      packet.beat.proseSpan ? `- prose anchor: ${truncateValue(packet.beat.proseSpan, 180)}` : null,
      packet.beat.inheritedThreads.length > 0
        ? `- inherited threads: ${packet.beat.inheritedThreads.map((tag) => tag.name).join(', ')}`
        : null,
    ].filter((line): line is string => Boolean(line));

    sections.push(`BEAT CONTEXT:\n${beatLines.join('\n')}`);
  }

  const focusEntities = packet.entities.filter((entity) => entity.scope === 'focus');
  if (focusEntities.length > 0) {
    const block = focusEntities.map((entity) => {
      const lines = [
        `- ${entity.name} (${entity.entityType})`,
        entity.summary ? `  summary: ${truncateValue(entity.summary, 180)}` : null,
        entity.fields.length > 0 ? `  fields: ${entity.fields.map((field) => `${humanizeFieldName(field.fieldName)}=${truncateValue(field.value, 80)}`).join('; ')}` : null,
        entity.activeStates.length > 0 ? `  active states: ${entity.activeStates.join('; ')}` : null,
      ].filter((line): line is string => Boolean(line));

      return lines.join('\n');
    }).join('\n');

    sections.push(`FOCUS ENTITIES:\n${block}`);
  }

  if (packet.styleAnchor.length > 0) {
    sections.push(`WRITING STYLE REFERENCE (match this tone):\n${packet.styleAnchor.join('\n')}`);
  }

  return sections;
}
