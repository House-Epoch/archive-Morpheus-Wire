/**
 * Morpheus Wire 5-Layer Design System (`T-17` / `T42`).
 * Layer 1: Foundations (`foundations/tokens.mjs`, `foundations/tokens.css`, `foundations/copyValidator.mjs`)
 * Layer 2: Look Adapters (`foundations/adapters.mjs`)
 * Layer 3: Primitives (`primitives/*`)
 * Layer 4: Patterns (`patterns/*`)
 * Layer 5: Domain Widget & Lens Index (binds to `src/studio/v2/*` & Story Atom viewers)
 */

export * from './foundations/tokens.mjs';
export * from './foundations/adapters.mjs';
export * from './foundations/copyValidator.mjs';
export * from './primitives';
export * from './patterns';

export const DESIGN_WIDGET_REGISTRY = Object.freeze({
  connectionsVault: 'src/studio/v2/ConnectionsVaultPanel.tsx',
  timeAnchor: 'src/studio/v2/TimeAnchorControls.tsx',
  comicFlipbook: 'src/studio/v2/ComicFlipbookPlayer.tsx',
  conflictAlert: 'src/studio/v2/ConflictAlertCard.tsx',
  workspaceOverview: 'src/studio/v2/WorkspaceOverview.tsx',
  graphNavigator: '@storyatom/graph-navigator',
  sourceView: '@storyatom/source-view',
});
