export type ExplorePresentationReceipt = { ok: true; presentation_id: string };
export type ExplorePresentationInput = {
  explorationId: string;
  token: string;
  project?: string;
  nodeId?: string;
  naturalWidth: number;
  fetchImpl?: typeof fetch;
  signal?: AbortSignal;
};
export function acknowledgeExplorePresentation(input: ExplorePresentationInput): Promise<ExplorePresentationReceipt | null>;

export function activatePresentationLifetime(
  activeRef: { current: boolean },
  acknowledgementRef: { current: AbortController | null },
): () => void;

export type SuccessfulExploreLoad = { presentationKey: string; requestKey: string; src: string };
export function recordSuccessfulExploreLoad(input: SuccessfulExploreLoad & { naturalWidth: number }): SuccessfulExploreLoad | null;
export function matchesSuccessfulExploreLoad(evidence: SuccessfulExploreLoad | null, current: SuccessfulExploreLoad, naturalWidth: number): boolean;
