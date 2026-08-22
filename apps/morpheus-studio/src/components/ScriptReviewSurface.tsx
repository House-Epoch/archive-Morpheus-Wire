import type { ReactNode } from 'react';
import { scriptReviewHasContent } from '../lib/projectTabs';
import { isScriptsPackageAvailable } from '../lib/storyAtomPackets';
import { useMorpheusStore } from '../store';
import { ScriptsPackageView } from './ScriptsPackageView';
import { ShotListView } from './ShotListView';

export function ScriptReviewSurface({
  coverage,
  entityNames,
  empty,
}: {
  coverage?: ReactNode;
  entityNames?: Record<string, string>;
  empty?: ReactNode;
}) {
  const {
    currentProject,
    scriptsPackage,
    skeletonPlan,
    scriptText,
    dialogueBlocks,
    storyboardFrames,
    timelineFrames,
  } = useMorpheusStore();

  const ready = scriptReviewHasContent({
    scopes: currentProject?.projectScopes,
    skeletonPlan,
    scriptText,
    scriptsPackage,
  });
  if (!ready) {
    return <>{empty ?? null}</>;
  }
  if (isScriptsPackageAvailable(scriptsPackage)) {
    return (
      <>
        {coverage}
        <ScriptsPackageView packet={scriptsPackage} />
      </>
    );
  }
  return (
    <>
      {coverage}
      <ShotListView
        skeletonPlan={skeletonPlan}
        scriptText={scriptText}
        dialogueBlocks={dialogueBlocks}
        storyboardFrames={storyboardFrames}
        timelineFrames={timelineFrames}
        entityNames={entityNames}
      />
    </>
  );
}
