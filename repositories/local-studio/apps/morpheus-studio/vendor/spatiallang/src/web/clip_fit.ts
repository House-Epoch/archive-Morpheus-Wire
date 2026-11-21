/**
 * The scene moves the actor, so a clip's pelvis stays on the actor's mark. Some clips are authored well away from their
 * origin: left where they start, a seated clip plays behind its chair. Height and sway stay. Returns the average height.
 */
export function centreHips(values: ArrayLike<number> & { [index: number]: number }): number {
  let sum = 0;
  for (let i = 0; i < values.length; i += 3) {
    values[i] = 0;
    values[i + 2] = 0;
    sum += values[i + 1];
  }
  return sum / (values.length / 3);
}
