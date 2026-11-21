/**
 * The shapes objects are drawn from, so nothing in a render is a plain block. An image model paints from these pictures: a table with
 * legs comes out as a table, a solid box may not. A form is geometry only, sized to the object: what the object is stays in its label.
 */
export type Tone = 'main' | 'dark' | 'light' | 'metal' | 'glass' | 'glow' | 'leaf' | 'bloom' | 'soil';
export interface FormPart {
  shape: 'box' | 'cylinder' | 'cone' | 'sphere';
  /** box [w, h, d] · cylinder [top radius, h, bottom radius] · cone [radius, h] · sphere [x, y, z radii] */
  size: number[];
  /** Centre, from the middle of the object's footprint on the floor */
  at: [number, number, number];
  tone: Tone;
  /** A cylinder lying on its side, its length along this axis */
  lying?: boolean;
  along?: 'x' | 'z';
}
export interface Size { w: number; d: number; h: number }

const box = (w: number, h: number, d: number, x: number, y: number, z: number, tone: Tone = 'main'): FormPart => ({ shape: 'box', size: [w, h, d], at: [x, y, z], tone });
const cyl = (top: number, h: number, bottom: number, x: number, y: number, z: number, tone: Tone = 'main'): FormPart => ({ shape: 'cylinder', size: [top, h, bottom], at: [x, y, z], tone });
const ball = (rx: number, ry: number, rz: number, x: number, y: number, z: number, tone: Tone = 'main'): FormPart => ({ shape: 'sphere', size: [rx, ry, rz], at: [x, y, z], tone });
const cone = (r: number, h: number, x: number, y: number, z: number, tone: Tone = 'main'): FormPart => ({ shape: 'cone', size: [r, h], at: [x, y, z], tone });

const corners = ({ w, d }: Size, inset: number): [number, number][] => [[-w / 2 + inset, -d / 2 + inset], [w / 2 - inset, -d / 2 + inset], [-w / 2 + inset, d / 2 - inset], [w / 2 - inset, d / 2 - inset]];

/** Evenly spaced points along the object's longer side */
const along = ({ w, d }: Size, count: number, inset = 0.1): [number, number][] => {
  const long = Math.max(w, d);
  return Array.from({ length: count }, (_, i) => {
    const t = count === 1 ? 0 : -long / 2 + long * inset + ((long * (1 - 2 * inset)) * i) / (count - 1);
    return w >= d ? [t, 0] : [0, t];
  });
};

const FORMS: Record<string, (s: Size) => FormPart[]> = {
  table(s) {
    const top = Math.min(0.07, s.h * 0.12), leg = Math.min(0.09, Math.min(s.w, s.d) * 0.12), legH = s.h - top;
    return [box(s.w, top, s.d, 0, s.h - top / 2, 0), box(s.w * 0.86, top, s.d * 0.86, 0, legH - top / 2, 0, 'dark'),
      ...corners(s, leg).map(([x, z]) => box(leg, legH, leg, x, legH / 2, z, 'dark'))];
  },
  counter(s) {
    const top = Math.min(0.07, s.h * 0.08), foot = Math.min(0.1, s.h * 0.12), bodyH = s.h - top - foot, count = Math.max(2, Math.round(Math.max(s.w, s.d) / 0.7));
    const faces = along(s, count, 0.08).map(([x, z]) => box(s.w >= s.d ? (s.w / count) * 0.8 : s.w * 1.0, bodyH * 0.76, s.w >= s.d ? s.d * 1.0 : (s.d / count) * 0.8, x, foot + bodyH / 2, z, 'light'));
    return [box(s.w * 1.03, top, s.d * 1.06, 0, s.h - top / 2, 0, 'light'), box(s.w * 0.97, bodyH, s.d * 0.94, 0, foot + bodyH / 2, 0), box(s.w * 0.92, foot, s.d * 0.86, 0, foot / 2, 0, 'dark'), ...faces];
  },
  shelf(s) {
    const t = Math.min(0.05, s.d * 0.12), rows = Math.max(2, Math.round(s.h / 0.42)), parts = [box(s.w, s.h, t, 0, s.h / 2, -s.d / 2 + t / 2, 'dark'), box(t, s.h, s.d, -s.w / 2 + t / 2, s.h / 2, 0), box(t, s.h, s.d, s.w / 2 - t / 2, s.h / 2, 0)];
    for (let r = 0; r <= rows; r++) {
      const y = t / 2 + ((s.h - t) * r) / rows;
      parts.push(box(s.w - t, t, s.d, 0, y, 0));
      if (r < rows) for (const [x] of along({ ...s, d: 0 }, Math.max(2, Math.round(s.w / 0.3)), 0.14)) parts.push(box(s.w * 0.08, ((s.h - t) / rows) * 0.6, s.d * 0.62, x, y + ((s.h - t) / rows) * 0.34, 0, 'light'));
    }
    return parts;
  },
  cabinet(s) {
    const top = Math.min(0.05, s.h * 0.08), foot = Math.min(0.08, s.h * 0.1);
    return [box(s.w, s.h - top - foot, s.d, 0, foot + (s.h - top - foot) / 2, 0), box(s.w * 1.03, top, s.d * 1.03, 0, s.h - top / 2, 0, 'dark'), box(s.w * 0.92, foot, s.d * 0.9, 0, foot / 2, 0, 'dark'),
      box(s.w * 0.44, (s.h - top - foot) * 0.86, 0.015, -s.w * 0.24, foot + (s.h - top - foot) / 2, s.d / 2 + 0.008, 'light'), box(s.w * 0.44, (s.h - top - foot) * 0.86, 0.015, s.w * 0.24, foot + (s.h - top - foot) / 2, s.d / 2 + 0.008, 'light')];
  },
  planter(s) {
    const wall = Math.min(0.12, Math.min(s.w, s.d) * 0.2), rim = Math.min(s.h, 0.5), count = Math.max(2, Math.round(Math.max(s.w, s.d) / 0.5)), r = Math.min(s.w, s.d) * 0.42;
    const plants = along(s, count, 0.12).flatMap(([x, z], i) => [ball(r, r * 0.9, r, x, rim + r * 0.5, z, 'leaf'), ...(i % 2 ? [ball(r * 0.34, r * 0.3, r * 0.34, x, rim + r * 1.25, z, 'bloom')] : [])]);
    return [box(s.w, rim, wall, 0, rim / 2, -s.d / 2 + wall / 2), box(s.w, rim, wall, 0, rim / 2, s.d / 2 - wall / 2), box(wall, rim, s.d, -s.w / 2 + wall / 2, rim / 2, 0), box(wall, rim, s.d, s.w / 2 - wall / 2, rim / 2, 0),
      box(s.w - wall, rim * 0.8, s.d - wall, 0, rim * 0.4, 0, 'soil'), ...plants];
  },
  bench(s) {
    const seat = Math.min(0.07, s.h * 0.15), leg = Math.min(0.09, s.d * 0.2);
    return [box(s.w, seat, s.d, 0, s.h - seat / 2, 0), box(leg, s.h - seat, s.d * 0.8, -s.w / 2 + leg, (s.h - seat) / 2, 0, 'dark'), box(leg, s.h - seat, s.d * 0.8, s.w / 2 - leg, (s.h - seat) / 2, 0, 'dark')];
  },
  stool(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r, 0.06, r * 0.9, 0, s.h - 0.03, 0), cyl(r * 0.14, s.h - 0.08, r * 0.14, 0, (s.h - 0.06) / 2, 0, 'metal'), cyl(r * 0.7, 0.03, r * 0.8, 0, 0.015, 0, 'metal')];
  },
  hanging_lamp(s) {
    const r = Math.max(s.w, s.d) / 2, shade = s.h * 0.7;
    return [cone(r, shade, 0, s.h - shade / 2, 0, 'metal'), ball(r * 0.45, r * 0.45, r * 0.45, 0, s.h - shade * 0.95, 0, 'glow'), cyl(0.012, 0.6, 0.012, 0, s.h + 0.3, 0, 'metal')];
  },
  standing_lamp(s) {
    const r = Math.max(s.w, s.d) / 2, shade = Math.min(0.4, s.h * 0.25);
    return [cyl(r * 0.6, 0.04, r * 0.7, 0, 0.02, 0, 'metal'), cyl(0.02, s.h - shade, 0.02, 0, (s.h - shade) / 2, 0, 'metal'), cyl(r * 0.6, shade, r, 0, s.h - shade / 2, 0, 'glow')];
  },
  lantern(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r, s.h * 0.08, r, 0, s.h * 0.04, 0, 'metal'), cyl(r * 0.72, s.h * 0.62, r * 0.72, 0, s.h * 0.4, 0, 'glow'), cone(r, s.h * 0.24, 0, s.h * 0.82, 0, 'metal'), cyl(r * 0.2, s.h * 0.06, r * 0.2, 0, s.h * 0.97, 0, 'metal')];
  },
  crate(s) {
    const e = Math.min(0.07, Math.min(s.w, s.d, s.h) * 0.14), slats = Math.max(2, Math.round(s.h / 0.2));
    const parts = [box(s.w * 0.9, s.h * 0.94, s.d * 0.9, 0, s.h / 2, 0, 'dark'), ...corners(s, e / 2).map(([x, z]) => box(e, s.h, e, x, s.h / 2, z))];
    for (let i = 0; i < slats; i++) {
      const y = (s.h * (i + 0.5)) / slats;
      parts.push(box(s.w, (s.h / slats) * 0.55, s.d * 0.96, 0, y, 0), box(s.w * 0.96, (s.h / slats) * 0.55, s.d, 0, y, 0));
    }
    return parts;
  },
  barrel(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r * 0.86, s.h * 0.5, r, 0, s.h * 0.75, 0), cyl(r, s.h * 0.5, r * 0.86, 0, s.h * 0.25, 0), cyl(r * 1.02, s.h * 0.05, r * 1.02, 0, s.h * 0.3, 0, 'metal'), cyl(r * 1.02, s.h * 0.05, r * 1.02, 0, s.h * 0.7, 0, 'metal')];
  },
  post(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r * 1.25, s.h * 0.05, r * 1.4, 0, s.h * 0.025, 0, 'dark'), cyl(r, s.h * 0.9, r, 0, s.h / 2, 0), cyl(r * 1.25, s.h * 0.05, r, 0, s.h * 0.975, 0, 'dark')];
  },
  panel(s) {
    const frame = Math.min(0.05, Math.min(s.w, s.h) * 0.08), deep = Math.max(s.d, 0.02);
    return [box(s.w, s.h, deep, 0, s.h / 2, 0, 'dark'), box(s.w - frame * 2, s.h - frame * 2, deep * 0.3, 0, s.h / 2, deep / 2, 'light')];
  },
  railing(s) {
    const count = Math.max(2, Math.round(Math.max(s.w, s.d) / 1.2) + 1), bar = 0.05, wide = s.w >= s.d;
    const rail = (y: number) => box(wide ? s.w : bar, bar, wide ? bar : s.d, 0, y, 0);
    return [rail(s.h - bar / 2), rail(s.h * 0.55), ...along(s, count, 0.01).map(([x, z]) => box(0.06, s.h, 0.06, x, s.h / 2, z, 'dark'))];
  },
  stall(s) {
    const counter = Math.min(1, s.h * 0.42), roof = Math.min(0.12, s.h * 0.05), post = 0.06;
    return [box(s.w, counter, s.d * 0.6, 0, counter / 2, s.d * 0.2), box(s.w * 1.02, 0.05, s.d * 0.64, 0, counter + 0.025, s.d * 0.2, 'light'),
      ...corners(s, post).map(([x, z]) => box(post, s.h, post, x, s.h / 2, z, 'dark')), box(s.w * 1.14, roof, s.d * 1.2, 0, s.h - roof / 2, 0, 'light')];
  },
  machine(s) {
    return [box(s.w, s.h * 0.94, s.d, 0, s.h * 0.5, 0), box(s.w * 0.78, s.h * 0.42, 0.02, 0, s.h * 0.36, s.d / 2 + 0.01, 'dark'), box(s.w * 0.62, s.h * 0.08, 0.04, 0, s.h * 0.72, s.d / 2 + 0.02, 'metal'), box(s.w * 0.92, s.h * 0.05, s.d * 0.92, 0, s.h * 0.97, 0, 'metal')];
  },
  plant(s) {
    const pot = Math.min(s.h * 0.3, 0.4), r = Math.min(s.w, s.d) / 2;
    return [cyl(r * 0.6, pot, r * 0.45, 0, pot / 2, 0, 'dark'), ball(r, (s.h - pot) * 0.42, r, 0, pot + (s.h - pot) * 0.42, 0, 'leaf'), ball(r * 0.7, (s.h - pot) * 0.3, r * 0.7, r * 0.3, pot + (s.h - pot) * 0.7, r * 0.1, 'leaf')];
  },
  rock(s) {
    return [ball(s.w * 0.5, s.h * 0.55, s.d * 0.5, 0, s.h * 0.45, 0), ball(s.w * 0.3, s.h * 0.35, s.d * 0.3, s.w * 0.2, s.h * 0.3, s.d * 0.2, 'light'), ball(s.w * 0.25, s.h * 0.3, s.d * 0.28, -s.w * 0.24, s.h * 0.26, -s.d * 0.16, 'dark')];
  },
  instrument(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r * 0.7, s.h * 0.1, r * 0.8, 0, s.h * 0.05, 0), cyl(r * 0.12, s.h * 0.4, r * 0.12, 0, s.h * 0.3, 0), ball(r * 0.82, s.h * 0.3, r * 0.82, 0, s.h * 0.7, 0, 'light'), cyl(r * 0.95, s.h * 0.04, r * 0.95, 0, s.h * 0.7, 0)];
  },
  vessel(s) {
    const r = Math.min(s.w, s.d) / 2;
    return [cyl(r * 0.82, s.h * 0.62, r * 0.68, 0, s.h * 0.31, 0), cyl(r * 0.5, s.h * 0.24, r * 0.82, 0, s.h * 0.74, 0), cyl(r * 0.58, s.h * 0.14, r * 0.5, 0, s.h * 0.93, 0, 'light')];
  },
  flat(s) {
    const under = s.h * 0.6;
    return [box(s.w, under, s.d, 0, under / 2, 0, 'dark'), box(s.w * 0.94, s.h - under, s.d * 0.94, 0, under + (s.h - under) / 2, 0)];
  },
  chair(s) {
    const seat = Math.min(0.48, s.h * 0.5), leg = 0.05, deck = 0.07;
    return [box(s.w, deck, s.d, 0, seat, 0), box(s.w, s.h - seat, 0.06, 0, seat + (s.h - seat) / 2, -s.d / 2 + 0.03, 'dark'),
      ...corners(s, leg).map(([x, z]) => box(leg, seat, leg, x, seat / 2, z, 'dark'))];
  },
  armchair(s) {
    const seat = Math.min(0.42, s.h * 0.5), arm = s.w * 0.16, armH = Math.min(s.h, seat + 0.2);
    return [box(s.w * 0.72, seat, s.d * 0.84, 0, seat / 2, s.d * 0.08, 'light'), box(s.w, s.h, s.d * 0.18, 0, s.h / 2, -s.d * 0.41),
      box(arm, armH, s.d, -s.w / 2 + arm / 2, armH / 2, 0), box(arm, armH, s.d, s.w / 2 - arm / 2, armH / 2, 0)];
  },
  stairs(s) {
    const steps = Math.max(3, Math.round(s.h / 0.18));
    return Array.from({ length: steps }, (_, i) => {
      const top = (s.h * (i + 1)) / steps, run = s.d / steps;
      return box(s.w, top, run, 0, top / 2, s.d / 2 - run * (i + 0.5), i % 2 ? 'main' : 'light');
    });
  },
  screen(s) {
    const foot = s.h * 0.1, neck = s.h * 0.14, panel = s.h - foot - neck;
    return [box(s.w * 0.4, foot, Math.max(s.d, 0.1), 0, foot / 2, 0, 'dark'), box(s.w * 0.08, neck, 0.04, 0, foot + neck / 2, 0, 'dark'),
      box(s.w, panel, 0.04, 0, foot + neck + panel / 2, 0, 'dark'), box(s.w * 0.94, panel * 0.9, 0.01, 0, foot + neck + panel / 2, 0.022, 'light')];
  },
  cushion(s) {
    return [ball(s.w / 2, s.h / 2, s.d / 2, 0, s.h / 2, 0), ball(s.w * 0.3, s.h * 0.35, s.d * 0.3, 0, s.h * 0.55, 0, 'light')];
  },
  laptop(s) {
    const base = Math.min(0.03, s.h * 0.15);
    return [box(s.w, base, s.d * 0.9, 0, base / 2, 0, 'metal'), box(s.w, s.h - base, 0.015, 0, base + (s.h - base) / 2, -s.d * 0.45, 'dark')];
  },
  case(s) {
    const grip = Math.min(0.05, s.h * 0.15), body = s.h - grip;
    return [box(s.w, body, s.d, 0, body / 2, 0), box(s.w * 0.04, grip, 0.02, -s.w * 0.14, body + grip / 2, 0, 'dark'), box(s.w * 0.04, grip, 0.02, s.w * 0.14, body + grip / 2, 0, 'dark'), box(s.w * 0.32, 0.015, 0.02, 0, s.h - 0.008, 0, 'dark')];
  },
  fountain(s) {
    const r = Math.min(s.w, s.d) / 2, rim = s.h * 0.3;
    return [cyl(r, rim, r, 0, rim / 2, 0), cyl(r * 0.88, rim * 0.1, r * 0.88, 0, rim, 0, 'glass'), cyl(r * 0.12, s.h - rim, r * 0.16, 0, rim + (s.h - rim) / 2, 0, 'light'), cyl(r * 0.34, s.h * 0.06, r * 0.2, 0, s.h * 0.97, 0, 'light')];
  },
  streetlight(s) {
    const r = Math.min(s.w, s.d) / 2, arm = Math.max(r * 2, 0.5), lamp = s.h * 0.97;
    return [cyl(r * 0.5, s.h * 0.06, r * 0.7, 0, s.h * 0.03, 0, 'dark'), cyl(0.05, s.h * 0.96, 0.07, 0, s.h * 0.48, 0), box(arm, 0.05, 0.05, arm / 2, lamp, 0), ball(0.14, 0.09, 0.14, arm, lamp - 0.07, 0, 'glow')];
  },
  vehicle(s) {
    const wheel = Math.min(0.34, s.h * 0.24), body = s.h * 0.55, wide = s.w >= s.d, long = Math.max(s.w, s.d), across = Math.min(s.w, s.d);
    const lay = (l: number, a: number, h: number, along: number, y: number, tone: Tone = 'main') => (wide ? box(l, h, a, along, y, 0, tone) : box(a, h, l, 0, y, along, tone));
    const wheels = [-1, 1].flatMap((end) => [-1, 1].map((side): FormPart => {
      const at = end * long * 0.32, off = side * across * 0.46;
      return { ...cyl(wheel, across * 0.1, wheel, wide ? at : off, wheel, wide ? off : at, 'dark'), lying: true, along: wide ? 'z' : 'x' };
    }));
    return [lay(long, across, body, 0, wheel * 0.6 + body / 2), lay(long * 0.52, across * 0.86, s.h - body - wheel * 0.6, -long * 0.04, wheel * 0.6 + body + (s.h - body - wheel * 0.6) / 2, 'dark'), ...wheels];
  },
  palm(s) {
    const trunk = s.h * 0.72, r = Math.min(s.w, s.d) / 2;
    const fronds = [[1, 0], [-1, 0], [0, 1], [0, -1], [0.7, 0.7], [-0.7, 0.7], [0.7, -0.7], [-0.7, -0.7]] as const;
    return [cyl(0.12, trunk, 0.2, 0, trunk / 2, 0, 'dark'), ...fronds.map(([x, z]) => ball(x ? r * 0.55 : r * 0.22, s.h * 0.05, z ? r * 0.55 : r * 0.22, x * r * 0.55, trunk + s.h * 0.02, z * r * 0.55, 'leaf'))];
  },
  bush(s) {
    return [ball(s.w * 0.5, s.h * 0.5, s.d * 0.5, 0, s.h * 0.5, 0, 'leaf'), ball(s.w * 0.32, s.h * 0.34, s.d * 0.32, s.w * 0.24, s.h * 0.34, s.d * 0.14, 'leaf'), ball(s.w * 0.3, s.h * 0.32, s.d * 0.3, -s.w * 0.22, s.h * 0.32, -s.d * 0.16, 'leaf')];
  },
  banquette(s) {
    const seat = Math.min(0.45, s.h * 0.45), back = Math.min(0.2, s.d * 0.16);
    return [box(s.w, seat, s.d - back, 0, seat / 2, back / 2, 'light'), box(s.w, s.h, back, 0, s.h / 2, -s.d / 2 + back / 2), box(back, s.h * 0.75, s.d * 0.7, -s.w / 2 + back / 2, s.h * 0.375, -s.d * 0.15), box(s.w * 0.96, 0.05, s.d * 0.3, 0, seat + 0.03, s.d * 0.1, 'main')];
  },
  shower(s) {
    const tray = Math.min(0.1, s.h * 0.05), wall = 0.03;
    return [box(s.w, tray, s.d, 0, tray / 2, 0, 'light'), box(wall, s.h, s.d, -s.w / 2 + wall / 2, s.h / 2, 0, 'glass'), box(wall, s.h, s.d, s.w / 2 - wall / 2, s.h / 2, 0, 'glass'), box(s.w, s.h, wall, 0, s.h / 2, -s.d / 2 + wall / 2), box(s.w, 0.04, s.d, 0, s.h - 0.02, 0, 'metal')];
  },
  awning(s) {
    const post = 0.06, roof = Math.min(0.1, s.h * 0.05);
    return [box(s.w, roof, s.d, 0, s.h - roof / 2, 0), box(s.w * 0.98, s.h * 0.1, 0.015, 0, s.h - roof - s.h * 0.05, s.d / 2, 'light'), box(post, s.h, post, -s.w / 2 + post, s.h / 2, s.d / 2 - post, 'dark'), box(post, s.h, post, s.w / 2 - post, s.h / 2, s.d / 2 - post, 'dark')];
  },
  /** What an object with no named form falls back to: made, not solid. It still reads as nothing in particular, so a world should name a form */
  block(s) {
    const edge = Math.min(0.08, s.h * 0.12);
    return [box(s.w * 0.94, edge, s.d * 0.94, 0, edge / 2, 0, 'dark'), box(s.w * 0.9, s.h - edge * 2, s.d * 0.9, 0, s.h / 2, 0), box(s.w, edge, s.d, 0, s.h - edge / 2, 0, 'light')];
  },
};

export const FORM_NAMES = Object.freeze(Object.keys(FORMS).filter((f) => f !== 'block'));

export function formParts(form: string, size: Size): FormPart[] | null {
  return FORMS[form]?.(size) ?? null;
}

/** The form for an object that names none, from its proportions alone */
export function formFromSize({ w, d, h }: Size): string {
  if (h < 0.05 || h < Math.min(w, d) * 0.1) return 'flat';
  if (h > Math.max(w, d) * 2.5) return 'post';
  return 'block';
}

/** Built-in types the engine has no drawing of its own for */
export const TYPE_FORMS: Record<string, string> = {
  PLUMBING_SHOWER_STALL: 'shower',
  PLUMBING_SINK_PEDESTAL: 'vessel',
  COUNTER_VANITY_SINGLE: 'cabinet',
  COUNTER_VANITY_DOUBLE: 'cabinet',
  KITCHEN_COUNTER_RUN: 'counter',
  KITCHEN_ISLAND: 'counter',
  KITCHEN_SINK: 'counter',
  KITCHEN_STOVE: 'machine',
  KITCHEN_ESPRESSO_BAR: 'machine',
  FURN_DESK_EXEC: 'table',
  FURN_CHAIR_LOUNGE: 'armchair',
  FURN_NIGHTSTAND: 'cabinet',
  FURN_WARDROBE: 'cabinet',
  STRUCT_PILLAR_ROUND: 'post',
  STRUCT_STAIRS_STRAIGHT: 'stairs',
  STRUCT_STAIR_STRAIGHT: 'stairs',
  STRUCT_STAIRS_L: 'stairs',
  STRUCT_ELEVATOR: 'cabinet',
  TECH_MONITOR_DESK: 'screen',
  TECH_SERVER_RACK: 'cabinet',
  DECOR_WALL_MIRROR: 'panel',
  DECOR_FLOOR_LAMP: 'standing_lamp',
  DECOR_PILLOW: 'cushion',
  ITEM_LAPTOP: 'laptop',
  ITEM_BRIEFCASE: 'case',
  EXT_PALM_TREE: 'palm',
  EXT_BUSH: 'bush',
  EXT_BOULDER_GRANITE: 'rock',
  EXT_FOUNTAIN: 'fountain',
  EXT_STREETLIGHT: 'streetlight',
  EXT_BENCH_PARK: 'bench',
  EXT_VEHICLE_SEDAN: 'vehicle',
};

const mix = (hex: string, to: number, amount: number) => '#' + [1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * (1 - amount) + to * amount).toString(16).padStart(2, '0')).join('');

/** The colour of one part of an object of this colour */
export function toneColor(tone: Tone, base: string): string {
  switch (tone) {
    case 'dark': return mix(base, 0, 0.38);
    case 'light': return mix(base, 255, 0.22);
    case 'metal': return '#6b7280';
    case 'glass': return '#bcd7e6';
    case 'glow': return '#f6e6b4';
    case 'leaf': return '#3f6212';
    case 'bloom': return '#b95a7a';
    case 'soil': return '#3b2a1e';
    default: return base;
  }
}

const MATERIAL_COLORS: Record<string, string> = {
  wood: '#8a5a33', dark_wood: '#4f3421', light_wood: '#b98e5c', metal: '#6b7280', iron: '#3f4347', brass: '#a9842f', copper: '#a5623a', stone: '#8c8880', concrete: '#8f9194',
  brick: '#8f4a2f', fabric: '#6f7480', leather: '#5b3a26', glass: '#bcd7e6', ceramic: '#d8d4cc', paper: '#e4dfd2', plastic: '#9aa0a6', plant: '#3f6212', white: '#e6e4de', black: '#26272a', red: '#8c2f2a', green: '#3f6b45', blue: '#34527a',
};

export const MATERIAL_NAMES = Object.freeze(Object.keys(MATERIAL_COLORS));

export function materialColor(name: unknown): string | null {
  return typeof name === 'string' ? MATERIAL_COLORS[name] ?? null : null;
}
