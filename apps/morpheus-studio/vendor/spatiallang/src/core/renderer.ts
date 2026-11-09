import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { STICKER_REGISTRY, MATERIAL_REGISTRY, type LayerId } from './registry.js';
import { getStickerPlanFootprint, type ScopeNode, type ScopePrompt } from './schema.js';

export interface RenderOptions {
  activeLayer?: LayerId;
  contextLayers?: LayerId[];
  ghostScope?: ScopeNode | null;
  scopePrompts?: ScopePrompt[];
  widthPx?: number;
  heightPx?: number;
}

/**
 * Generates Part B of the Perception Bundle: Pixel-Textual Shorthand ASCII Grid
 */
export function generateAsciiGrid(
  scope: ScopeNode,
  scopePrompts: ScopePrompt[] = [],
  cols = 28,
  rows = 14
): string {
  const grid: string[][] = Array.from({ length: rows }, () => Array(cols).fill('.'));

  // 1. Regions (L0)
  for (const reg of scope.regions || []) {
    const cx = Math.max(0, Math.min(cols - 1, Math.floor((reg.x / scope.w) * cols)));
    const cy = Math.max(0, Math.min(rows - 1, Math.floor((reg.y / scope.d) * rows)));
    grid[cy][cx] = 'R';
  }

  // 2. Frames & Vertical Connectors (L3)
  for (const f of scope.frames || []) {
    const c1 = Math.max(0, Math.min(cols - 1, Math.floor((f.x / scope.w) * cols)));
    const r1 = Math.max(0, Math.min(rows - 1, Math.floor((f.y / scope.d) * rows)));
    const c2 = Math.max(0, Math.min(cols - 1, Math.floor(((f.x + f.w) / scope.w) * cols)));
    const r2 = Math.max(0, Math.min(rows - 1, Math.floor(((f.y + f.d) / scope.d) * rows)));

    for (let r = r1; r <= r2; r++) {
      for (let c = c1; c <= c2; c++) {
        if (r === r1 || r === r2 || c === c1 || c === c2) {
          grid[r][c] = f.isVerticalConnector ? '≡' : '#';
        }
      }
    }

    for (const p of f.portals || []) {
      const px =
        p.edge === 'S' || p.edge === 'N'
          ? f.x + p.offset
          : p.edge === 'W'
          ? f.x
          : f.x + f.w;
      const py =
        p.edge === 'W' || p.edge === 'E'
          ? f.y + p.offset
          : p.edge === 'N'
          ? f.y
          : f.y + f.d;
      const pc = Math.max(0, Math.min(cols - 1, Math.floor((px / scope.w) * cols)));
      const pr = Math.max(0, Math.min(rows - 1, Math.floor((py / scope.d) * rows)));
      if (grid[pr] && grid[pr][pc] !== undefined) {
        grid[pr][pc] = '+';
      }
    }
  }

  // 3. 1px PCG Zones (L1)
  for (const z of scope.zones || []) {
    const cx = Math.max(0, Math.min(cols - 1, Math.floor((z.x / scope.w) * cols)));
    const cy = Math.max(0, Math.min(rows - 1, Math.floor((z.y / scope.d) * rows)));
    if (grid[cy][cx] === '.') grid[cy][cx] = ':';
  }

  // 4. Routes (L2)
  for (const rt of scope.routes || []) {
    for (const [px, py] of rt.points) {
      const c = Math.max(0, Math.min(cols - 1, Math.floor((px / scope.w) * cols)));
      const r = Math.max(0, Math.min(rows - 1, Math.floor((py / scope.d) * rows)));
      if (grid[r][c] === '.') grid[r][c] = '=';
    }
  }

  // 5. Stickers (L4)
  for (const s of scope.stickers || []) {
    const c = Math.max(0, Math.min(cols - 1, Math.floor((s.x / scope.w) * cols)));
    const r = Math.max(0, Math.min(rows - 1, Math.floor((s.y / scope.d) * rows)));
    const token = s.type.startsWith('FURN_CHAIR')
      ? 'c'
      : s.type.startsWith('FURN_DESK')
      ? 'D'
      : s.type.startsWith('FURN_SOFA')
      ? 'S'
      : s.type.startsWith('FURN_BED')
      ? 'B'
      : s.type.startsWith('KITCHEN')
      ? 'K'
      : s.type.startsWith('PLUMBING')
      ? 'P'
      : '□';
    grid[r][c] = token;
  }

  // 6. Actors (L5)
  for (const a of scope.actors || []) {
    const c = Math.max(0, Math.min(cols - 1, Math.floor((a.x / scope.w) * cols)));
    const r = Math.max(0, Math.min(rows - 1, Math.floor((a.y / scope.d) * rows)));
    grid[r][c] = a.dockedTo ? '©' : '@';
  }

  // 7. Queued Scope Prompts (?)
  for (const sp of scopePrompts.filter((p) => p.scopeId === scope.id && p.status !== 'RESOLVED')) {
    const cx = Math.max(0, Math.min(cols - 1, Math.floor(((sp.bounds.x + sp.bounds.w / 2) / scope.w) * cols)));
    const cy = Math.max(0, Math.min(rows - 1, Math.floor(((sp.bounds.y + sp.bounds.d / 2) / scope.d) * rows)));
    grid[cy][cx] = '?';
  }

  const header = '   ' + Array.from({ length: cols }, (_, i) => i % 10).join('');
  const body = grid
    .map((row, idx) => `${String(idx).padStart(2, '0')} ${row.join('')}`)
    .join('\n');
  const legend = `\nLegend: #=Wall(L3)  +=Portal  ≡=Stairs  ==Route(L2)  :=Zone(L1)  D/S/B/c/K/P/□=Sticker(L4)  @=Actor  ©=SeatedActor(L5)  ?=QueuedScopePrompt`;
  return `${header}\n${body}${legend}`;
}

/**
 * Renders a ScopeNode into a crisp, high-contrast 2D SVG string via React SSR (renderToStaticMarkup)
 */
export function renderScopeToSVG(scope: ScopeNode, options: RenderOptions = {}): string {
  const W = options.widthPx ?? 800;
  const H = options.heightPx ?? 580;
  const pad = 48;
  const scaleX = (W - pad * 2) / Math.max(1, scope.w);
  const scaleY = (H - pad * 2) / Math.max(1, scope.d);
  const scale = Math.min(scaleX, scaleY);
  const ox = (W - scope.w * scale) / 2;
  const oy = (H - scope.d * scale) / 2;

  const toPxX = (x: number) => +(ox + x * scale).toFixed(2);
  const toPxY = (y: number) => +(oy + y * scale).toFixed(2);

  const layerAlpha = (layer: LayerId): number => {
    if (!options.activeLayer) return 1.0;
    if (options.activeLayer === layer) return 1.0;
    if (options.contextLayers?.includes(layer)) return 0.25;
    return 0.0;
  };

  const gridStep = scope.w > 50 ? 10 : scope.w > 20 ? 2 : 1;
  const gridLinesX: number[] = [];
  for (let x = 0; x <= scope.w; x += gridStep) gridLinesX.push(x);
  const gridLinesY: number[] = [];
  for (let y = 0; y <= scope.d; y += gridStep) gridLinesY.push(y);

  const bgFill =
    scope.baseBiome === 'OCEAN_DEEP'
      ? '#082f49'
      : scope.baseBiome === 'LUSH_COASTAL'
      ? '#062e1e'
      : '#0f172a';

  const activePrompts = (options.scopePrompts || []).filter(
    (p) => p.scopeId === scope.id && p.status !== 'RESOLVED'
  );

  const svgElement = React.createElement(
    'svg',
    {
      xmlns: 'http://www.w3.org/2000/svg',
      width: W,
      height: H,
      viewBox: `0 0 ${W} ${H}`,
    },
    // Background
    React.createElement('rect', { x: 0, y: 0, width: W, height: H, fill: '#070b12' }),
    // Header Banner
    React.createElement(
      'text',
      { x: 16, y: 24, fill: '#38bdf8', fontSize: 13, fontFamily: 'monospace', fontWeight: 'bold' },
      `SPX PERCEPTION SNAPSHOT: ${scope.id} (${scope.w}m x ${scope.d}m | ${scope.baseBiome})`
    ),
    // Artboard Surface
    React.createElement('rect', {
      x: ox,
      y: oy,
      width: scope.w * scale,
      height: scope.d * scale,
      fill: bgFill,
      stroke: '#334155',
      strokeWidth: 1.5,
    }),

    // Metric Grid Lines & Rulers
    ...gridLinesX.map((gx) =>
      React.createElement(
        'g',
        { key: `gx_${gx}` },
        React.createElement('line', {
          x1: toPxX(gx),
          y1: oy,
          x2: toPxX(gx),
          y2: oy + scope.d * scale,
          stroke: '#1e293b',
          strokeWidth: 1,
        }),
        React.createElement(
          'text',
          { x: toPxX(gx) - 8, y: oy - 6, fill: '#64748b', fontSize: 10, fontFamily: 'monospace' },
          `${gx}m`
        )
      )
    ),
    ...gridLinesY.map((gy) =>
      React.createElement(
        'g',
        { key: `gy_${gy}` },
        React.createElement('line', {
          x1: ox,
          y1: toPxY(gy),
          x2: ox + scope.w * scale,
          y2: toPxY(gy),
          stroke: '#1e293b',
          strokeWidth: 1,
        }),
        React.createElement(
          'text',
          { x: ox - 30, y: toPxY(gy) + 3, fill: '#64748b', fontSize: 10, fontFamily: 'monospace' },
          `${gy}m`
        )
      )
    ),

    // Ghost Scope Onion-Skinning
    options.ghostScope
      ? React.createElement(
          'g',
          { opacity: 0.25 },
          ...(options.ghostScope.frames || []).map((gf) =>
            React.createElement('rect', {
              key: `ghost_${gf.id}`,
              x: toPxX(gf.x),
              y: toPxY(gf.y),
              width: gf.w * scale,
              height: gf.d * scale,
              fill: 'none',
              stroke: '#22d3ee',
              strokeWidth: 1.5,
              strokeDasharray: '4,4',
            })
          )
        )
      : null,

    // L0: Regions & WorldEdges
    layerAlpha('L0') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L0') },
          ...(scope.regions || []).map((reg) =>
            React.createElement(
              'g',
              { key: `reg_${reg.id}` },
              React.createElement('circle', {
                cx: toPxX(reg.x),
                cy: toPxY(reg.y),
                r: reg.r * scale,
                fill: reg.color || '#065f46',
                fillOpacity: 0.55,
                stroke: '#34d399',
                strokeWidth: 1.5,
              }),
              React.createElement(
                'text',
                {
                  x: toPxX(reg.x) - 35,
                  y: toPxY(reg.y),
                  fill: '#ecfdf5',
                  fontSize: 11,
                  fontFamily: 'monospace',
                  fontWeight: 'bold',
                },
                `${reg.id} [${reg.biome}]`
              )
            )
          ),
          ...(scope.worldEdges || []).map((edge, idx) => {
            const rA = (scope.regions || []).find((r) => r.id === edge.from);
            const rB = (scope.regions || []).find((r) => r.id === edge.to);
            if (!rA || !rB) return null;
            return React.createElement(
              'line',
              {
                key: `edge_${idx}`,
                x1: toPxX(rA.x),
                y1: toPxY(rA.y),
                x2: toPxX(rB.x),
                y2: toPxY(rB.y),
                stroke: edge.access === 'INACCESSIBLE' ? '#ef4444' : '#38bdf8',
                strokeWidth: 2,
                strokeDasharray: edge.access === 'INACCESSIBLE' ? '6,4' : undefined,
              }
            );
          })
        )
      : null,

    // L2: Routes
    layerAlpha('L2') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L2') },
          ...(scope.routes || []).map((rt) => {
            if (!rt.points || rt.points.length < 2) return null;
            const dStr = rt.points
              .map(([px, py], idx) => `${idx === 0 ? 'M' : 'L'} ${toPxX(px)} ${toPxY(py)}`)
              .join(' ');
            return React.createElement(
              'g',
              { key: `rt_${rt.id}` },
              React.createElement('path', {
                d: dStr,
                fill: 'none',
                stroke: rt.color || '#475569',
                strokeWidth: Math.max(4, rt.width * scale),
                strokeLinecap: 'round',
                strokeLinejoin: 'round',
              }),
              React.createElement(
                'text',
                {
                  x: toPxX(rt.points[0][0]) + 4,
                  y: toPxY(rt.points[0][1]) - 4,
                  fill: '#cbd5e1',
                  fontSize: 10,
                  fontFamily: 'monospace',
                },
                `<Route:${rt.id}>`
              )
            );
          })
        )
      : null,

    // L3: Frames, Portals & Vertical Connectors
    layerAlpha('L3') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L3') },
          ...(scope.frames || []).map((f) => {
            const px = toPxX(f.x);
            const py = toPxY(f.y);
            const pw = f.w * scale;
            const pd = f.d * scale;
            const mat = MATERIAL_REGISTRY[f.fill];
            const fillColor = f.color || mat?.colorHex || '#1e293b';

            return React.createElement(
              'g',
              { key: `frame_${f.id}` },
              React.createElement('rect', {
                x: px,
                y: py,
                width: pw,
                height: pd,
                fill: fillColor,
                stroke: f.isVerticalConnector ? '#0ea5e9' : '#94a3b8',
                strokeWidth: f.isVerticalConnector ? 2 : 3,
              }),
              ...(f.portals || []).map((p) => {
                const doorW = (p.width || 1.0) * scale;
                const dx =
                  p.edge === 'S' || p.edge === 'N'
                    ? px + p.offset * scale - doorW / 2
                    : p.edge === 'W'
                    ? px - 3
                    : px + pw - 3;
                const dy =
                  p.edge === 'S'
                    ? py + pd - 3
                    : p.edge === 'N'
                    ? py - 3
                    : py + p.offset * scale - doorW / 2;
                return React.createElement('rect', {
                  key: `portal_${p.id}`,
                  x: dx,
                  y: dy,
                  width: p.edge === 'S' || p.edge === 'N' ? doorW : 6,
                  height: p.edge === 'S' || p.edge === 'N' ? 6 : doorW,
                  fill: '#fbbf24',
                });
              }),
              React.createElement(
                'text',
                { x: px + 6, y: py + 15, fill: '#f8fafc', fontSize: 11, fontFamily: 'monospace', fontWeight: 'bold' },
                f.label || `${f.id} [${f.fill}]`
              )
            );
          })
        )
      : null,

    // L1: 1-Pixel Zero-Fill PCG Zones
    layerAlpha('L1') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L1') },
          ...(scope.zones || []).map((z) =>
            z.shape === 'circle'
              ? React.createElement(
                  'g',
                  { key: `zone_${z.id}` },
                  React.createElement('circle', {
                    cx: toPxX(z.x),
                    cy: toPxY(z.y),
                    r: (z.r ?? 10) * scale,
                    fill: 'none',
                    stroke: z.color || '#f59e0b',
                    strokeWidth: 1.2,
                    strokeDasharray: '5,3',
                  }),
                  React.createElement(
                    'text',
                    {
                      x: toPxX(z.x) - 35,
                      y: toPxY(z.y - (z.r ?? 10)) - 4,
                      fill: z.color || '#f59e0b',
                      fontSize: 10,
                      fontFamily: 'monospace',
                    },
                    `[ZONE: ${z.zoneType}]`
                  )
                )
              : React.createElement(
                  'g',
                  { key: `zone_${z.id}` },
                  React.createElement('rect', {
                    x: toPxX(z.x),
                    y: toPxY(z.y),
                    width: (z.w ?? 10) * scale,
                    height: (z.d ?? 10) * scale,
                    fill: 'none',
                    stroke: z.color || '#f59e0b',
                    strokeWidth: 1.2,
                    strokeDasharray: '5,3',
                  }),
                  React.createElement(
                    'text',
                    {
                      x: toPxX(z.x) + 4,
                      y: toPxY(z.y) - 4,
                      fill: z.color || '#f59e0b',
                      fontSize: 10,
                      fontFamily: 'monospace',
                    },
                    `[ZONE: ${z.zoneType}]`
                  )
                )
          )
        )
      : null,

    // L4: Stickers + Clearance Halos
    layerAlpha('L4') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L4') },
          ...(scope.stickers || []).map((s) => {
            const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
            const { w, d } = getStickerPlanFootprint(s);
            const px = toPxX(s.x - w / 2);
            const py = toPxY(s.y - d / 2);
            const pw = w * scale;
            const pd = d * scale;
            const haloFront = (def.clearance?.front ?? 0) * scale;
            const hx = s.facing === 'W' ? px - haloFront : s.facing === 'E' ? px + pw : px;
            const hy = s.facing === 'N' ? py - haloFront : s.facing === 'S' ? py + pd : py;
            const hw = s.facing === 'E' || s.facing === 'W' ? haloFront : pw;
            const hh = s.facing === 'E' || s.facing === 'W' ? pd : haloFront;

            return React.createElement(
              'g',
              { key: `st_${s.id}` },
              haloFront > 0
                ? React.createElement('rect', {
                    x: hx,
                    y: hy,
                    width: hw,
                    height: hh,
                    fill: 'none',
                    stroke: '#a855f7',
                    strokeOpacity: 0.5,
                    strokeWidth: 1,
                    strokeDasharray: '3,3',
                  })
                : null,
              React.createElement('rect', {
                x: px,
                y: py,
                width: pw,
                height: pd,
                fill: def.color,
                stroke: '#e2e8f0',
                strokeWidth: 1.2,
              }),
              React.createElement(
                'text',
                { x: px + 2, y: py - 3, fill: '#f8fafc', fontSize: 9, fontFamily: 'monospace' },
                s.z && s.z > 0 ? `${s.id} [Z:+${s.z}m]` : s.id
              )
            );
          })
        )
      : null,

    // L5: Actors, IK Reach Vectors & Pathing
    layerAlpha('L5') > 0
      ? React.createElement(
          'g',
          { opacity: layerAlpha('L5') },
          ...(scope.actors || []).map((a) => {
            const resolveRefXY = (ref?: string): [number, number] | null => {
              if (!ref) return null;
              const targetId = ref.split('#')[0];
              const st = (scope.stickers || []).find((s) => s.id === targetId);
              if (st) return [st.x, st.y];
              const act = (scope.actors || []).find((o) => o.id === targetId);
              if (act) return [act.x, act.y];
              return null;
            };
            const leftXY = resolveRefXY(a.leftHandTarget);
            const rightXY = resolveRefXY(a.rightHandTarget);
            const gazeXY = resolveRefXY(a.gazeTarget);

            return React.createElement(
              'g',
              { key: `act_${a.id}` },
              a.waypoints && a.waypoints.length > 1
                ? React.createElement('path', {
                    d: a.waypoints
                      .map(([wx, wy], i) => `${i === 0 ? 'M' : 'L'} ${toPxX(wx)} ${toPxY(wy)}`)
                      .join(' '),
                    fill: 'none',
                    stroke: '#22d3ee',
                    strokeWidth: 1.5,
                    strokeDasharray: '4,3',
                  })
                : null,
              leftXY
                ? React.createElement('line', {
                    x1: toPxX(a.x),
                    y1: toPxY(a.y),
                    x2: toPxX(leftXY[0]),
                    y2: toPxY(leftXY[1]),
                    stroke: '#38bdf8',
                    strokeWidth: 1.4,
                  })
                : null,
              rightXY
                ? React.createElement('line', {
                    x1: toPxX(a.x),
                    y1: toPxY(a.y),
                    x2: toPxX(rightXY[0]),
                    y2: toPxY(rightXY[1]),
                    stroke: '#38bdf8',
                    strokeWidth: 1.4,
                  })
                : null,
              gazeXY
                ? React.createElement('line', {
                    x1: toPxX(a.x),
                    y1: toPxY(a.y),
                    x2: toPxX(gazeXY[0]),
                    y2: toPxY(gazeXY[1]),
                    stroke: '#fbbf24',
                    strokeWidth: 1.1,
                    strokeDasharray: '2,3',
                  })
                : null,
              React.createElement('circle', {
                cx: toPxX(a.x),
                cy: toPxY(a.y),
                r: Math.max(6, 0.32 * scale),
                fill: '#ec4899',
                stroke: a.dockedTo ? '#22c55e' : '#ffffff',
                strokeWidth: 1.8,
              }),
              React.createElement(
                'text',
                {
                  x: toPxX(a.x) + 9,
                  y: toPxY(a.y) + 4,
                  fill: '#fdf2f8',
                  fontSize: 10,
                  fontFamily: 'monospace',
                  fontWeight: 'bold',
                },
                `@${a.id} [${a.poseBase}]`
              )
            );
          })
        )
      : null,

    // Active Scope Prompts Overlay (Queued AI Requests)
    activePrompts.length > 0
      ? React.createElement(
          'g',
          null,
          ...activePrompts.map((sp, i) =>
            React.createElement(
              'g',
              { key: `sp_${sp.id}` },
              React.createElement('rect', {
                x: toPxX(sp.bounds.x),
                y: toPxY(sp.bounds.y),
                width: Math.max(12, sp.bounds.w * scale),
                height: Math.max(12, sp.bounds.d * scale),
                fill: '#f59e0b',
                fillOpacity: 0.14,
                stroke: '#f59e0b',
                strokeWidth: 2,
                strokeDasharray: '6,3',
              }),
              React.createElement(
                'text',
                {
                  x: toPxX(sp.bounds.x) + 4,
                  y: toPxY(sp.bounds.y) + 13,
                  fill: '#fef08a',
                  fontSize: 10,
                  fontFamily: 'monospace',
                  fontWeight: 'bold',
                },
                `[PROMPT #${i + 1}: ${sp.prompt.slice(0, 32)}]`
              )
            )
          )
        )
      : null
  );

  return renderToStaticMarkup(svgElement);
}

/**
 * Generates a 2x2 4-Beat Animation Contact Sheet SVG (t=0%, 33%, 66%, 100%) (§10.Part1.2.2)
 */
export function renderTimelineContactSheetSVG(scope: ScopeNode): string {
  const beats = [
    { label: 'BEAT 1 — t = 0% (Start)', frac: 0.0, ox: 0, oy: 0 },
    { label: 'BEAT 2 — t = 33% (Mid-Action)', frac: 0.33, ox: 420, oy: 0 },
    { label: 'BEAT 3 — t = 66% (Interaction)', frac: 0.66, ox: 0, oy: 310 },
    { label: 'BEAT 4 — t = 100% (End State)', frac: 1.0, ox: 420, oy: 310 },
  ];

  const sampleScopeAtFraction = (frac: number): ScopeNode => {
    const clone = structuredClone(scope);
    for (const act of clone.actors || []) {
      if (act.waypoints && act.waypoints.length >= 2) {
        const scaled = frac * (act.waypoints.length - 1);
        const idx = Math.min(act.waypoints.length - 2, Math.floor(scaled));
        const rem = scaled - idx;
        const [x1, y1] = act.waypoints[idx];
        const [x2, y2] = act.waypoints[idx + 1];
        act.x = +(x1 + (x2 - x1) * rem).toFixed(2);
        act.y = +(y1 + (y2 - y1) * rem).toFixed(2);
      }
    }
    return clone;
  };

  const panels = beats.map((b, idx) => {
    const sampled = sampleScopeAtFraction(b.frac);
    const panelSvg = renderScopeToSVG(sampled, { widthPx: 400, heightPx: 280 });
    const inner = panelSvg.replace(/^<svg[^>]*>/, '').replace(/<\/svg>$/, '');
    return React.createElement(
      'g',
      { key: `beat_${idx}`, transform: `translate(${b.ox + 10}, ${b.oy + 24})` },
      React.createElement('svg', {
        width: 400,
        height: 280,
        viewBox: '0 0 800 560',
        dangerouslySetInnerHTML: { __html: inner },
      }),
      React.createElement(
        'text',
        {
          x: 8,
          y: -6,
          fill: '#38bdf8',
          fontSize: 12,
          fontFamily: 'monospace',
          fontWeight: 'bold',
        },
        b.label
      )
    );
  });

  const wrapper = React.createElement(
    'svg',
    {
      xmlns: 'http://www.w3.org/2000/svg',
      width: 840,
      height: 630,
      viewBox: '0 0 840 630',
    },
    React.createElement('rect', { x: 0, y: 0, width: 840, height: 630, fill: '#020617' }),
    ...panels
  );

  return renderToStaticMarkup(wrapper);
}


