import type { ReactNode } from 'react';
import { ProjectScriptSurface } from './ProjectScriptSurface';

/**
 * Compatibility entry point for the internal script/cut tabs.
 *
 * The client no longer sees Story and Script as separate destinations. Keeping
 * this component means old routes, recovery states and tests can still land on
 * `script` / `cut`, but they render the same living chr_ document as Project.
 */
export function ScriptReviewSurface({
  coverage,
}: {
  coverage?: ReactNode;
  entityNames?: Record<string, string>;
  empty?: ReactNode;
}) {
  return (
    <>
      {coverage}
      <ProjectScriptSurface />
    </>
  );
}
