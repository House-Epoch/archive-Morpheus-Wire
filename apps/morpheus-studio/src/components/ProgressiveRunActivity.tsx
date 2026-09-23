import { useState } from 'react';
import type { ProgressiveRunProjection } from '../lib/progressiveRun';
import { ProductionRunsAPI } from '../services/api';

interface ProgressiveRunActivityProps { projection: ProgressiveRunProjection; projectId?: string; runId?: string }

export function ProgressiveRunActivity({ projection, projectId, runId }: ProgressiveRunActivityProps) {
  const [preview, setPreview] = useState<string>();
  const entries = [
    ...projection.storyAtom.map((event) => ({ key: event.eventId, label: 'Story knowledge', value: event.artifactId || 'Step completed', sequence: event.sequence, artifactId: undefined })),
    ...[...projection.references.values()].map((event) => ({ key: event.eventId, label: 'Reference ready', value: event.artifactId || 'Reference asset', sequence: event.sequence, artifactId: undefined })),
    ...[...projection.frames.values()].map((event) => ({ key: event.eventId, label: 'Frame ready', value: event.artifactId || 'Generated frame', sequence: event.sequence, artifactId: event.artifactId })),
    ...[...projection.videoClips.values()].map((event) => ({ key: event.eventId, label: 'Video clip ready', value: event.artifactId || 'Generated clip', sequence: event.sequence, artifactId: event.artifactId })),
  ].sort((a, b) => a.sequence - b.sequence);
  if (!entries.length) return null;
  return (
    <section aria-label="Progressive run activity" data-testid="progressive-run-activity">
      {entries.map((entry) => <p key={entry.key}><strong>{entry.label}</strong>: {entry.artifactId && projectId && runId ? <button type="button" onClick={async () => setPreview((await ProductionRunsAPI.generatedMediaPreview(projectId, runId, entry.artifactId!)).preview_url)}>{entry.value}</button> : entry.value}</p>)}
      {preview ? <img src={preview} alt="Generated media preview" /> : null}
    </section>
  );
}
