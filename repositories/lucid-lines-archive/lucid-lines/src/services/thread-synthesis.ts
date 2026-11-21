import { chatJSON } from '../api/grok.js';

export interface ThreadSynthesisEntity {
  id: string;
  name: string;
  entityType: string;
}

export interface ThreadSynthesisScene {
  scenePointId: string;
  sceneNumber: number;
  title: string;
  summary?: string | null;
  locationNames: string[];
  characterNames: string[];
  nonCharacterNames: string[];
  entityNames: string[];
  beatLines: string[];
}

export interface DeterministicStoryThreadCandidate {
  seedId: string;
  candidateType: 'entity_focus' | 'relationship';
  label: string;
  rationale: string;
  entityNames: string[];
  sceneNumbers: number[];
  score: number;
}

export interface RefinedStoryThread {
  name: string;
  description: string;
  narrativeType: 'main_plot' | 'story_narrative';
  isMainPlot: boolean;
  relatedEntityNames: string[];
  sceneNumbers: number[];
  sceneWeights: Array<{
    sceneNumber: number;
    intensity: number;
  }>;
}

interface EntityBundle {
  name: string;
  entityType: string;
  sceneNumbers: Set<number>;
  relatedCharacters: Set<string>;
  beatMentions: number;
}

interface RelationshipBundle {
  entityNames: [string, string];
  sceneNumbers: Set<number>;
  beatMentions: number;
}

const STORY_THREAD_SYSTEM_PROMPT = `You refine narrative thread candidates for a story chronograph.

You will be given:
- the project entity canon
- deterministic candidate bundles derived from beats and scene presence
- compact scene evidence built from shorthand beats

Your job:
1. keep only real story narratives, not generic character presence
2. merge overlapping deterministic bundles into clean thread lines
3. identify one main_plot if the evidence supports it
4. keep the thread set compact and high-signal

Rules:
- Character arcs are handled elsewhere. Focus on story-level narratives here.
- Use only scene numbers that appear in the provided evidence.
- Prefer threads with clear recurring conflict, pursuit, pressure, mystery, or payoff.
- Use relatedEntityNames to anchor each thread in project canon.
- Return at most 6 threads.
- narrativeType must be "main_plot" or "story_narrative".
- intensity is 0.0 to 1.0.

Return JSON only:
{
  "storyThreads": [
    {
      "name": "Thread name",
      "description": "1-2 sentence narrative summary",
      "narrativeType": "main_plot",
      "isMainPlot": true,
      "relatedEntityNames": ["Lyra", "Petey"],
      "sceneNumbers": [1, 2, 5, 8],
      "sceneWeights": [
        { "sceneNumber": 1, "intensity": 0.4 },
        { "sceneNumber": 8, "intensity": 0.9 }
      ]
    }
  ]
}`;

function uniqueStrings(values: string[]): string[] {
  return [...new Set(values.map((value) => value.trim()).filter(Boolean))];
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function normalizeSceneNumbers(values: number[]): number[] {
  return [...new Set(values.filter((value) => Number.isFinite(value) && value > 0))]
    .sort((a, b) => a - b);
}

function buildRelationshipKey(a: string, b: string): string {
  return [a, b].sort((left, right) => left.localeCompare(right)).join('::');
}

function buildFallbackDescription(candidate: DeterministicStoryThreadCandidate): string {
  const scenes = candidate.sceneNumbers.length;
  if (candidate.candidateType === 'relationship') {
    return `${candidate.entityNames.join(' and ')} recur together across ${scenes} scenes, forming a persistent relationship or conflict line.`;
  }
  return `${candidate.entityNames.join(', ')} drive a recurring story pressure across ${scenes} scenes.`;
}

export function buildDeterministicStoryThreadCandidates(
  scenes: ThreadSynthesisScene[],
  entities: ThreadSynthesisEntity[],
  maxCandidates: number = 8,
): DeterministicStoryThreadCandidate[] {
  const entityTypeByName = new Map(
    entities.map((entity) => [entity.name.toLowerCase(), entity.entityType]),
  );

  const entityBundles = new Map<string, EntityBundle>();
  const relationshipBundles = new Map<string, RelationshipBundle>();

  for (const scene of scenes) {
    const sceneCharacters = uniqueStrings(scene.characterNames);
    const sceneNonCharacters = uniqueStrings(scene.nonCharacterNames);
    const sceneBeatText = scene.beatLines.join(' \n ').toLowerCase();

    for (const entityName of sceneNonCharacters) {
      const entityType = entityTypeByName.get(entityName.toLowerCase()) ?? 'world_detail';
      const key = `${entityType}:${entityName.toLowerCase()}`;
      const bundle = entityBundles.get(key) ?? {
        name: entityName,
        entityType,
        sceneNumbers: new Set<number>(),
        relatedCharacters: new Set<string>(),
        beatMentions: 0,
      };

      bundle.sceneNumbers.add(scene.sceneNumber);
      sceneCharacters.forEach((name) => bundle.relatedCharacters.add(name));
      if (sceneBeatText.includes(entityName.toLowerCase())) bundle.beatMentions += 1;
      entityBundles.set(key, bundle);
    }

    for (let index = 0; index < sceneCharacters.length; index += 1) {
      for (let inner = index + 1; inner < sceneCharacters.length; inner += 1) {
        const pair: [string, string] = [sceneCharacters[index], sceneCharacters[inner]];
        const key = buildRelationshipKey(pair[0], pair[1]);
        const bundle = relationshipBundles.get(key) ?? {
          entityNames: [pair[0], pair[1]].sort((left, right) => left.localeCompare(right)) as [string, string],
          sceneNumbers: new Set<number>(),
          beatMentions: 0,
        };

        bundle.sceneNumbers.add(scene.sceneNumber);
        if (
          sceneBeatText.includes(pair[0].toLowerCase()) &&
          sceneBeatText.includes(pair[1].toLowerCase())
        ) {
          bundle.beatMentions += 1;
        }
        relationshipBundles.set(key, bundle);
      }
    }
  }

  const candidates: DeterministicStoryThreadCandidate[] = [];

  for (const bundle of entityBundles.values()) {
    const sceneNumbers = normalizeSceneNumbers([...bundle.sceneNumbers]);
    const minimumSceneCount = bundle.entityType === 'prop' ? 2 : bundle.entityType === 'location' ? 3 : 2;
    if (sceneNumbers.length < minimumSceneCount) continue;

    const score = sceneNumbers.length * 100 + bundle.relatedCharacters.size * 15 + bundle.beatMentions * 10;
    const rationale = [
      `${bundle.name} recurs across ${sceneNumbers.length} scenes`,
      bundle.relatedCharacters.size > 0 ? `with ${bundle.relatedCharacters.size} tied character(s)` : null,
      bundle.beatMentions > 0 ? `${bundle.beatMentions} direct beat mention(s)` : null,
    ].filter(Boolean).join(', ');

    candidates.push({
      seedId: `entity:${bundle.name.toLowerCase().replace(/\s+/g, '-')}`,
      candidateType: 'entity_focus',
      label: bundle.name,
      rationale,
      entityNames: [bundle.name, ...[...bundle.relatedCharacters].sort((a, b) => a.localeCompare(b))],
      sceneNumbers,
      score,
    });
  }

  for (const bundle of relationshipBundles.values()) {
    const sceneNumbers = normalizeSceneNumbers([...bundle.sceneNumbers]);
    if (sceneNumbers.length < 2) continue;

    const score = sceneNumbers.length * 90 + bundle.beatMentions * 15;
    candidates.push({
      seedId: `relationship:${bundle.entityNames[0].toLowerCase().replace(/\s+/g, '-')}:${bundle.entityNames[1].toLowerCase().replace(/\s+/g, '-')}`,
      candidateType: 'relationship',
      label: `${bundle.entityNames[0]} / ${bundle.entityNames[1]}`,
      rationale: `${bundle.entityNames[0]} and ${bundle.entityNames[1]} recur together across ${sceneNumbers.length} scenes.`,
      entityNames: [...bundle.entityNames],
      sceneNumbers,
      score,
    });
  }

  const ordered = candidates.sort((left, right) => {
    if (right.score !== left.score) return right.score - left.score;
    return left.label.localeCompare(right.label);
  });

  const deduped: DeterministicStoryThreadCandidate[] = [];
  const seenSceneEntityKeys = new Set<string>();
  for (const candidate of ordered) {
    const key = `${candidate.entityNames.join('|')}::${candidate.sceneNumbers.join(',')}`;
    if (seenSceneEntityKeys.has(key)) continue;
    seenSceneEntityKeys.add(key);
    deduped.push(candidate);
    if (deduped.length >= maxCandidates) break;
  }

  return deduped;
}

export function buildFallbackStoryThreads(
  candidates: DeterministicStoryThreadCandidate[],
  maxThreads: number = 4,
): RefinedStoryThread[] {
  const selected = candidates.slice(0, maxThreads);
  return selected.map((candidate, index) => ({
    name: candidate.label,
    description: buildFallbackDescription(candidate),
    narrativeType: index === 0 ? 'main_plot' : 'story_narrative',
    isMainPlot: index === 0,
    relatedEntityNames: uniqueStrings(candidate.entityNames),
    sceneNumbers: normalizeSceneNumbers(candidate.sceneNumbers),
    sceneWeights: normalizeSceneNumbers(candidate.sceneNumbers).map((sceneNumber, sceneIndex, allScenes) => ({
      sceneNumber,
      intensity: clamp(0.35 + ((sceneIndex + 1) / Math.max(1, allScenes.length)) * 0.5, 0.2, 0.95),
    })),
  }));
}

function buildSceneEvidenceDigest(scenes: ThreadSynthesisScene[]): string {
  return scenes
    .slice(0, 80)
    .map((scene) => {
      const locations = scene.locationNames.join(', ') || '(none)';
      const characters = scene.characterNames.join(', ') || '(none)';
      const others = scene.nonCharacterNames.join(', ') || '(none)';
      const beats = scene.beatLines.slice(0, 6).join(' || ') || '(no beat shorthand)';

      return [
        `Scene ${scene.sceneNumber}: ${scene.title}`,
        `  locations: ${locations}`,
        `  characters: ${characters}`,
        `  other_entities: ${others}`,
        scene.summary ? `  summary: ${scene.summary}` : null,
        `  beats: ${beats}`,
      ].filter(Boolean).join('\n');
    })
    .join('\n\n');
}

function normalizeRefinedStoryThreads(
  rawThreads: unknown,
  availableSceneNumbers: Set<number>,
): RefinedStoryThread[] {
  if (!Array.isArray(rawThreads)) return [];

  return rawThreads
    .map((thread) => {
      if (!thread || typeof thread !== 'object') return null;
      const candidate = thread as Record<string, unknown>;
      const narrativeType = candidate.narrativeType === 'main_plot' ? 'main_plot' : 'story_narrative';
      const sceneNumbers = normalizeSceneNumbers(
        Array.isArray(candidate.sceneNumbers)
          ? candidate.sceneNumbers.map((value) => Number(value)).filter((value) => availableSceneNumbers.has(value))
          : [],
      );
      if (sceneNumbers.length === 0) return null;

      const sceneWeights = Array.isArray(candidate.sceneWeights)
        ? candidate.sceneWeights
            .map((weight) => {
              if (!weight || typeof weight !== 'object') return null;
              const item = weight as Record<string, unknown>;
              const sceneNumber = Number(item.sceneNumber);
              if (!availableSceneNumbers.has(sceneNumber)) return null;
              return {
                sceneNumber,
                intensity: clamp(Number(item.intensity ?? 0.5), 0, 1),
              };
            })
            .filter((weight): weight is { sceneNumber: number; intensity: number } => Boolean(weight))
        : [];

      return {
        name: String(candidate.name ?? '').trim(),
        description: String(candidate.description ?? '').trim(),
        narrativeType,
        isMainPlot: Boolean(candidate.isMainPlot) || narrativeType === 'main_plot',
        relatedEntityNames: uniqueStrings(
          Array.isArray(candidate.relatedEntityNames)
            ? candidate.relatedEntityNames.map((value) => String(value))
            : [],
        ),
        sceneNumbers,
        sceneWeights,
      } satisfies RefinedStoryThread;
    })
    .filter((thread): thread is RefinedStoryThread => {
      if (!thread) return false;
      return Boolean(thread.name) && Boolean(thread.description);
    });
}

export async function refineStoryThreadsWithGrok(
  scenes: ThreadSynthesisScene[],
  entities: ThreadSynthesisEntity[],
  candidates: DeterministicStoryThreadCandidate[],
): Promise<RefinedStoryThread[]> {
  const { hasLiteApiKey } = await import('../api/lite-llm.js');
  if (!hasLiteApiKey() || candidates.length === 0 || scenes.length === 0) {
    return buildFallbackStoryThreads(candidates);
  }

  const entityDigest = entities
    .slice()
    .sort((left, right) => left.name.localeCompare(right.name))
    .map((entity) => `- ${entity.name} (${entity.entityType})`)
    .join('\n');

  const candidateDigest = candidates
    .map((candidate) => [
      `- ${candidate.seedId}`,
      `  label: ${candidate.label}`,
      `  type: ${candidate.candidateType}`,
      `  entities: ${candidate.entityNames.join(', ')}`,
      `  scenes: ${candidate.sceneNumbers.join(', ')}`,
      `  rationale: ${candidate.rationale}`,
    ].join('\n'))
    .join('\n');

  const userPrompt = [
    'PROJECT ENTITIES:',
    entityDigest || '(none)',
    '',
    'DETERMINISTIC CANDIDATES:',
    candidateDigest,
    '',
    'SCENE EVIDENCE:',
    buildSceneEvidenceDigest(scenes),
  ].join('\n');

  try {
    const { data } = await chatJSON<{ storyThreads: unknown }>(
      STORY_THREAD_SYSTEM_PROMPT,
      userPrompt,
      { temperature: 0.2, maxTokens: 2200 },
    );

    const availableSceneNumbers = new Set(scenes.map((scene) => scene.sceneNumber));
    const refined = normalizeRefinedStoryThreads(data.storyThreads, availableSceneNumbers);
    return refined.length > 0 ? refined : buildFallbackStoryThreads(candidates);
  } catch {
    return buildFallbackStoryThreads(candidates);
  }
}
