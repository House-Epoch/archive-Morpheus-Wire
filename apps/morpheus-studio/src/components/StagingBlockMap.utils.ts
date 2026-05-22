import type { OutlineFrame } from '../types';

export function outlineFrameHasPlacement(frame: OutlineFrame | null | undefined): boolean {
  if (!frame) {
    return false;
  }
  return Boolean(
    (Array.isArray(frame.castVisible) && frame.castVisible.length > 0) ||
      (Array.isArray(frame.propVisible) && frame.propVisible.length > 0) ||
      (Array.isArray(frame.cast) && frame.cast.length > 0) ||
      (Array.isArray(frame.props) && frame.props.length > 0),
  );
}
