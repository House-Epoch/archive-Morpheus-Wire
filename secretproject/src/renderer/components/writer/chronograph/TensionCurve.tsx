/**
 * TensionCurve — SVG tension line visualization.
 * Renders tension_value over position_pct as a smooth curve.
 */
import type { TensionPoint, NarrativeAnchor } from '../../../types/electron';

interface TensionCurveProps {
  data: TensionPoint[];
  anchors: NarrativeAnchor[];
  width?: number;
  height?: number;
}

const PADDING = { top: 16, right: 16, bottom: 24, left: 40 };

export function TensionCurve({ data, anchors, width = 700, height = 200 }: TensionCurveProps) {
  if (data.length === 0) {
    return (
      <div className="flex items-center justify-center h-32 text-sm text-text-muted">
        No tension data. Run the narrative engine to generate tension curves.
      </div>
    );
  }

  const chartW = width - PADDING.left - PADDING.right;
  const chartH = height - PADDING.top - PADDING.bottom;

  // Scale functions
  const xScale = (pct: number) => PADDING.left + pct * chartW;
  const yScale = (val: number) => PADDING.top + (1 - val) * chartH;

  // Build SVG path
  const points = data.map((d) => ({
    x: xScale(d.position_pct),
    y: yScale(d.tension_value),
  }));

  const pathD = points
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
    .join(' ');

  // Area fill path
  const areaD = `${pathD} L ${xScale(data[data.length - 1].position_pct).toFixed(1)} ${yScale(0).toFixed(1)} L ${xScale(data[0].position_pct).toFixed(1)} ${yScale(0).toFixed(1)} Z`;

  return (
    <svg
      width={width}
      height={height}
      className="w-full"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="xMidYMid meet"
    >
      {/* Grid lines */}
      {[0, 0.25, 0.5, 0.75, 1].map((v) => (
        <g key={v}>
          <line
            x1={PADDING.left} y1={yScale(v)}
            x2={width - PADDING.right} y2={yScale(v)}
            stroke="currentColor" strokeOpacity={0.1} strokeDasharray="4 2"
          />
          <text
            x={PADDING.left - 4} y={yScale(v) + 3}
            textAnchor="end" fontSize={9} fill="currentColor" fillOpacity={0.4}
          >
            {(v * 100).toFixed(0)}
          </text>
        </g>
      ))}

      {/* Area fill */}
      <path d={areaD} fill="url(#tensionGrad)" fillOpacity={0.15} />

      {/* Tension line */}
      <path d={pathD} fill="none" stroke="#6366f1" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />

      {/* Data points */}
      {points.map((p, i) => (
        <circle key={i} cx={p.x} cy={p.y} r={3} fill="#6366f1" />
      ))}

      {/* Anchor markers */}
      {anchors
        .filter((a) => a.story_pct != null)
        .map((a, i) => {
          const x = xScale(a.story_pct!);
          return (
            <g key={i}>
              <line x1={x} y1={PADDING.top} x2={x} y2={height - PADDING.bottom}
                stroke="#f59e0b" strokeWidth={1} strokeDasharray="3 3" strokeOpacity={0.6}
              />
              <text x={x} y={PADDING.top - 4} textAnchor="middle" fontSize={8} fill="#f59e0b">
                {a.label.slice(0, 12)}
              </text>
            </g>
          );
        })}

      {/* Gradient definition */}
      <defs>
        <linearGradient id="tensionGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#6366f1" stopOpacity={0.4} />
          <stop offset="100%" stopColor="#6366f1" stopOpacity={0} />
        </linearGradient>
      </defs>
    </svg>
  );
}
