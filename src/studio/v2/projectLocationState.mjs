import { parseDestination, parseLens } from './resolveProjectLocation.mjs';

/**
 * Builds the initial controlled `ProjectLocation` state wrapper.
 * Decouples `conversationId` from `outputWorkspaceId` (`N07`).
 */
export function createInitialProjectLocationState(projectId, initial = {}) {
  const destination = parseDestination(initial.destination) ?? 'overview';
  const lens = parseLens(initial.lens) ?? (destination === 'story' ? 'focused' : null);

  return {
    location: {
      contract: 'studio.project_location/1',
      projectId,
      destination,
      outputWorkspaceId: initial.outputWorkspaceId ?? null,
      storySceneId: initial.storySceneId ?? null,
      shotId: initial.shotId ?? null,
      entityId: initial.entityId ?? null,
      assetId: initial.assetId ?? null,
      runId: initial.runId ?? null,
      lens,
      range: Array.isArray(initial.range) && initial.range.length === 2 ? [initial.range[0], initial.range[1]] : null,
      conversationId: initial.conversationId ?? null,
    },
    involvement: initial.involvement ?? 'collaborate',
    activityOpen: Boolean(initial.activityOpen),
    detailsOpen: Boolean(initial.detailsOpen),
    pendingSwitchPrompt: null,
  };
}

/**
 * Unified controlled `ProjectLocation` reducer.
 * Guarantees:
 * - Switching `conversationId` never changes `outputWorkspaceId`.
 * - Switching `outputWorkspaceId` never changes or discards `conversationId`.
 * - Switching `lens` never mutates canonical entity/scene/output IDs.
 */
export function projectLocationReducer(state, action) {
  if (!action || typeof action.type !== 'string') return state;
  const loc = state.location;

  switch (action.type) {
    case 'HYDRATE_LOCATION': {
      const next = action.location;
      if (!next || !next.projectId) return state;
      return {
        ...state,
        location: {
          contract: 'studio.project_location/1',
          projectId: next.projectId,
          destination: parseDestination(next.destination) ?? 'overview',
          outputWorkspaceId: next.outputWorkspaceId ?? null,
          storySceneId: next.storySceneId ?? null,
          shotId: next.shotId ?? null,
          entityId: next.entityId ?? null,
          assetId: next.assetId ?? null,
          runId: next.runId ?? null,
          lens: parseLens(next.lens),
          range: Array.isArray(next.range) && next.range.length === 2 ? [next.range[0], next.range[1]] : null,
          conversationId: next.conversationId ?? state.location.conversationId ?? null,
        },
        pendingSwitchPrompt: null,
      };
    }

    case 'SELECT_DESTINATION': {
      const destination = parseDestination(action.destination);
      if (!destination) return state;
      return {
        ...state,
        location: {
          ...loc,
          destination,
        },
        pendingSwitchPrompt: null,
      };
    }

    case 'SELECT_OUTPUT_WORKSPACE': {
      const nextOutputId = action.outputWorkspaceId ?? null;
      const changed = nextOutputId !== loc.outputWorkspaceId;
      return {
        ...state,
        location: {
          ...loc,
          outputWorkspaceId: nextOutputId,
          shotId: action.shotId !== undefined ? action.shotId : changed ? null : loc.shotId,
          ...(action.destination ? { destination: parseDestination(action.destination) ?? loc.destination } : {}),
        },
        pendingSwitchPrompt: null,
      };
    }

    case 'SELECT_CONVERSATION': {
      // Strictly decoupled from `outputWorkspaceId` (N07 fix).
      const nextConversationId = action.conversationId ?? null;
      if (nextConversationId === loc.conversationId) return state;
      return {
        ...state,
        location: {
          ...loc,
          conversationId: nextConversationId,
        },
      };
    }

    case 'SELECT_LENS': {
      const lens = parseLens(action.lens);
      if (!lens && action.lens !== null) return state;
      return {
        ...state,
        location: {
          ...loc,
          lens,
        },
      };
    }

    case 'SELECT_RANGE': {
      const nextRange = Array.isArray(action.range) && action.range.length === 2
        ? [Number(action.range[0]), Number(action.range[1])]
        : null;
      return {
        ...state,
        location: {
          ...loc,
          range: nextRange,
        },
      };
    }

    case 'SELECT_SCENE':
      return {
        ...state,
        location: {
          ...loc,
          storySceneId: action.storySceneId ?? null,
          ...(action.destination ? { destination: parseDestination(action.destination) ?? loc.destination } : {}),
        },
      };

    case 'SELECT_SHOT':
      return {
        ...state,
        location: {
          ...loc,
          shotId: action.shotId ?? null,
          ...(action.outputWorkspaceId !== undefined ? { outputWorkspaceId: action.outputWorkspaceId } : {}),
          ...(action.destination ? { destination: parseDestination(action.destination) ?? loc.destination } : {}),
        },
      };

    case 'SELECT_ENTITY':
      return {
        ...state,
        location: {
          ...loc,
          entityId: action.entityId ?? null,
          ...(action.destination ? { destination: parseDestination(action.destination) ?? loc.destination } : {}),
        },
      };

    case 'SELECT_ASSET':
      return {
        ...state,
        location: {
          ...loc,
          assetId: action.assetId ?? null,
          ...(action.destination ? { destination: parseDestination(action.destination) ?? loc.destination } : {}),
        },
      };

    case 'SELECT_RUN':
      return {
        ...state,
        location: {
          ...loc,
          runId: action.runId ?? null,
        },
      };

    case 'INCOMPATIBLE_OUTPUT_METHOD':
      return {
        ...state,
        pendingSwitchPrompt: {
          requestedMethod: String(action.requestedMethod || ''),
          requiredMedium: action.requiredMedium ? String(action.requiredMedium) : null,
          currentOutputWorkspaceId: loc.outputWorkspaceId,
          candidateOutputs: Array.isArray(action.candidateOutputs) ? action.candidateOutputs : [],
        },
      };

    case 'DISMISS_SWITCH_PROMPT':
      return {
        ...state,
        pendingSwitchPrompt: null,
      };

    case 'SET_INVOLVEMENT':
      if (!['hands_on', 'collaborate', 'delegate'].includes(action.involvement)) return state;
      return {
        ...state,
        involvement: action.involvement,
      };

    case 'TOGGLE_ACTIVITY':
      return {
        ...state,
        activityOpen: action.open !== undefined ? Boolean(action.open) : !state.activityOpen,
      };

    case 'TOGGLE_DETAILS':
      return {
        ...state,
        detailsOpen: action.open !== undefined ? Boolean(action.open) : !state.detailsOpen,
      };

    default:
      return state;
  }
}

/**
 * Async request-generation and AbortController cancellation guard for every panel.
 * Prevents stale async responses from overwriting a newer project/output/conversation selection.
 */
export function createLocationRequestGuard() {
  let latestLocation = {
    projectId: '',
    outputWorkspaceId: null,
    conversationId: null,
  };
  const scopes = new Map();

  function syncLocation(loc) {
    latestLocation = {
      projectId: loc?.projectId ?? '',
      outputWorkspaceId: loc?.outputWorkspaceId ?? null,
      conversationId: loc?.conversationId ?? null,
    };
  }

  function begin(scopeKey, expectedLocation = undefined) {
    if (expectedLocation) {
      syncLocation(expectedLocation);
    }
    const prev = scopes.get(scopeKey);
    if (prev?.controller) {
      prev.controller.abort();
    }
    const generation = (prev?.generation ?? 0) + 1;
    const controller = new AbortController();
    const snapshot = { ...latestLocation };
    scopes.set(scopeKey, { generation, controller, snapshot });

    return {
      generation,
      signal: controller.signal,
      isCurrent: () => isCurrent(scopeKey, generation, snapshot),
      abort: () => controller.abort(),
    };
  }

  function isCurrent(scopeKey, generation, snapshot = undefined) {
    const entry = scopes.get(scopeKey);
    if (!entry || entry.generation !== generation || entry.controller.signal.aborted) {
      return false;
    }
    if (!snapshot) return true;
    if (snapshot.projectId && latestLocation.projectId && snapshot.projectId !== latestLocation.projectId) {
      return false;
    }
    if (
      snapshot.outputWorkspaceId !== undefined &&
      entry.snapshot.outputWorkspaceId !== latestLocation.outputWorkspaceId &&
      scopeKey.startsWith('output:')
    ) {
      return false;
    }
    if (
      snapshot.conversationId !== undefined &&
      entry.snapshot.conversationId !== latestLocation.conversationId &&
      scopeKey.startsWith('chat:')
    ) {
      return false;
    }
    return true;
  }

  function abortAll() {
    for (const entry of scopes.values()) {
      entry.controller.abort();
    }
  }

  return {
    syncLocation,
    begin,
    isCurrent,
    abortAll,
  };
}
