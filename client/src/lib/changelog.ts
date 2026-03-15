import type { RerunStage } from './api'

export interface ChangelogEntry {
  version: string
  title: string
  description: string
  stages: RerunStage[]
  date: string
}

const changelog: ChangelogEntry[] = [
  {
    version: '0.3',
    title: 'Entity Reference Portraits',
    description:
      'AI-generated portrait images for all entities using glyph prompting. Run Image Generation to add portraits.',
    stages: ['images'],
    date: '2026-03-10',
  },
  {
    version: '0.2',
    title: 'Narrative Threading',
    description:
      'Automatic narrative thread detection and chronograph visualization.',
    stages: ['threads'],
    date: '2026-02-20',
  },
  {
    version: '0.1',
    title: 'Initial Bootstrap',
    description: 'Entity extraction, enrichment, and world bible generation.',
    stages: [],
    date: '2026-01-15',
  },
]

export function getChangelog(): ChangelogEntry[] {
  return changelog
}

/**
 * Returns changelog entries for features the project hasn't used yet.
 * Checks by looking at missing data indicators rather than timestamps.
 */
export function getUnseenChanges(indicators: {
  hasImages: boolean
  hasThreads: boolean
}): ChangelogEntry[] {
  const unseen: ChangelogEntry[] = []

  if (!indicators.hasImages) {
    const entry = changelog.find((c) => c.version === '0.3')
    if (entry) unseen.push(entry)
  }

  if (!indicators.hasThreads) {
    const entry = changelog.find((c) => c.version === '0.2')
    if (entry) unseen.push(entry)
  }

  return unseen
}
