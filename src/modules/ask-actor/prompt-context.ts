import type { NarrativeContextPacket } from '../../services/context-packets.js';

function truncate(value: string, maxLength = 180): string {
  if (value.length <= maxLength) return value;
  return `${value.slice(0, Math.max(0, maxLength - 3)).trim()}...`;
}

export function buildActorContextBlock(packet: NarrativeContextPacket): string {
  const lines: string[] = [];

  if (packet.ancestors.seriesSummary) {
    lines.push(`SERIES: ${truncate(packet.ancestors.seriesSummary)}`);
  }
  if (packet.ancestors.seasonSummary) {
    lines.push(`SEASON: ${truncate(packet.ancestors.seasonSummary)}`);
  }
  if (packet.ancestors.episodeSummary) {
    lines.push(`EPISODE: ${truncate(packet.ancestors.episodeSummary)}`);
  }
  if (packet.world.fields.length > 0) {
    const worldLine = packet.world.fields
      .slice(0, 4)
      .map((field) => `${field.fieldName}=${truncate(field.value, 60)}`)
      .join('; ');
    lines.push(`WORLD: ${worldLine}`);
  }
  if (packet.threads.active.length > 0) {
    lines.push(`THREADS: ${packet.threads.active.map((thread) => thread.name).join(', ')}`);
  }
  if (packet.scene) {
    const sceneBits = [
      packet.scene.title || 'Untitled scene',
      packet.scene.location || 'unknown location',
      packet.scene.timeOfDay || packet.scene.explicitTime || 'unknown time',
    ];
    lines.push(`SCENE: ${sceneBits.join(' | ')}`);
  }
  if (packet.beat?.shorthandLine) {
    lines.push(`BEAT: ${packet.beat.shorthandLine}`);
  }

  return lines.join('\n');
}
