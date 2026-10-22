import { Composition, registerRoot } from 'remotion';
import { TimelineComposition } from './TimelineComposition';
import { durationOf, type Timeline } from './types';
const timeline: Timeline = { version: 1, revision: 0, fps: 30, width: 1280, height: 720, tracks: [], clips: [] };
function Root() {
  return <Composition id="MorpheusTimeline" component={TimelineComposition} defaultProps={{ timeline }} durationInFrames={1} fps={30} width={1280} height={720}
    calculateMetadata={({ props }) => ({ durationInFrames: durationOf(props.timeline), fps: props.timeline.fps, width: props.timeline.width, height: props.timeline.height })} />;
}
registerRoot(Root);
