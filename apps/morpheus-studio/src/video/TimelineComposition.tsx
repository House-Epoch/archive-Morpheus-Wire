import { AbsoluteFill, Audio, Img, Sequence, Video } from 'remotion';
import type { Timeline } from './types';
export function TimelineComposition({ timeline }: { timeline: Timeline }) {
  return <AbsoluteFill style={{ backgroundColor: '#080b10' }}>{timeline.tracks.map(track =>
    timeline.clips.filter(c => c.trackId === track.id).map(clip => <Sequence key={clip.id} from={clip.start} durationInFrames={clip.duration}>
      {clip.kind === 'image' ? <Img src={clip.src!} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        : clip.kind === 'video' ? <Video src={clip.src!} startFrom={clip.trim} volume={track.muted ? 0 : clip.volume} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        : <Audio src={clip.src!} startFrom={clip.trim} volume={track.muted ? 0 : clip.volume} />}
    </Sequence>))}</AbsoluteFill>;
}
