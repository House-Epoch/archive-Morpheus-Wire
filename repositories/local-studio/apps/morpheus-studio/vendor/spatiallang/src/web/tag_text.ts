/** Number tag text scales with the frame, so it can still be read once a frame is resized into a storyboard cell */
export function tagFontPx(height: number): number {
  return Math.max(10, +(height / 52).toFixed(1));
}

/** A person's tag carries their name, larger than a number tag, so a painter can tell who stands where */
export function personTagPx(height: number): number {
  return Math.round(tagFontPx(height) * 1.8);
}

export function tagTextOf(badge: { person?: boolean; label?: string; code: string }): string {
  return badge.person && badge.label ? badge.label : badge.code;
}
