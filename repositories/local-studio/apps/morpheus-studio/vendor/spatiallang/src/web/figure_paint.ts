/**
 * The stand-in figure's colours: hair on the crown and back of the head, a light face, a light front and a dark back.
 * A blank one-colour mannequin looks the same from both sides, and a painter then guesses which way the person faces.
 * The body's forward is +z in its own mesh space. Painted per vertex, so the colours follow the body through every pose.
 */
type Rgb = [number, number, number];

/** Matte, so light falls across the sculpted shape and shows its depth. A glossy surface glares and flattens it */
export const BODY_SURFACE = Object.freeze({ roughness: 0.62, metalness: 0 });

const HAIR: Rgb = [0.06, 0.065, 0.08];
const FACE: Rgb = [0.8, 0.74, 0.68];
const FRONT: Rgb = [0.74, 0.73, 0.71];
const BACK: Rgb = [0.25, 0.27, 0.29];
/** The head is the top eighth of the body, and the crown the top fortieth */
const HEAD = 1 / 8;
const CROWN = 1 / 40;

const mix = (a: Rgb, b: Rgb, t: number): Rgb => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const towardFront = (nz: number) => {
  const t = Math.min(1, Math.max(0, (nz + 0.25) / 0.6));
  return t * t * (3 - 2 * t);
};

export function figureColor(v: { y: number; nz: number; ny: number }, box: { top: number; height: number }): Rgb {
  const down = (box.top - v.y) / box.height;
  if (down > HEAD) return mix(BACK, FRONT, towardFront(v.nz));
  return down < CROWN ? HAIR : mix(HAIR, FACE, towardFront(v.nz));
}

export function figureColors(positions: ArrayLike<number>, normals: ArrayLike<number>): Float32Array {
  let top = -Infinity, bottom = Infinity;
  for (let i = 1; i < positions.length; i += 3) {
    top = Math.max(top, positions[i]);
    bottom = Math.min(bottom, positions[i]);
  }
  const box = { top, height: top - bottom || 1 };
  const out = new Float32Array(positions.length);
  for (let i = 0; i < positions.length; i += 3) {
    out.set(figureColor({ y: positions[i + 1], ny: normals[i + 1], nz: normals[i + 2] }, box), i);
  }
  return out;
}
