/**
 * ChronographPOC.tsx
 * Proof-of-concept: Recharts interactive narrative intensity line graph.
 *
 * Validates:
 * - Multi-thread colored lines (ComposedChart + Line per thread)
 * - Clickable dot nodes → detail panel below the chart
 * - Dynamic X-axis scope switching: Series → Seasons → Episodes → Beats
 * - ReferenceLine as current-position cursor
 * - Synthetic data modeled on batman-begins tension arc
 *
 * This is a standalone validation artifact; it is NOT wired into the
 * production router. Import and render in a test page to evaluate.
 */

import { useState, useCallback } from 'react';
import {
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  type DotProps,
} from 'recharts';

// ─────────────────────────────────────────────────────────────────────────────
// DATA MODEL
// ─────────────────────────────────────────────────────────────────────────────

type ScopeLevel = 'series' | 'seasons' | 'episodes' | 'beats';

interface ThreadDataPoint {
  unit: string;
  'Main Plot': number;
  'Bruce–Ra\'s Relationship': number;
  'Batman Origin': number;
  'Gotham Corruption': number;
  [key: string]: string | number;
}

interface NodeMeta {
  threadId: string;
  threadName: string;
  unit: string;
  intensity: number;
  summary: string;
  entities: string[];
}

// Synthetic data — batman-begins tension arc, 4 scopes × 4 threads
const SYNTHETIC_DATA: Record<ScopeLevel, ThreadDataPoint[]> = {
  series: [
    {
      unit: 'Batman Begins',
      'Main Plot': 85,
      "Bruce–Ra's Relationship": 72,
      'Batman Origin': 95,
      'Gotham Corruption': 68,
    },
  ],

  seasons: [
    {
      unit: 'Act I — Exile',
      'Main Plot': 42,
      "Bruce–Ra's Relationship": 55,
      'Batman Origin': 38,
      'Gotham Corruption': 25,
    },
    {
      unit: 'Act II — Training',
      'Main Plot': 61,
      "Bruce–Ra's Relationship": 80,
      'Batman Origin': 58,
      'Gotham Corruption': 44,
    },
    {
      unit: 'Act III — Return',
      'Main Plot': 78,
      "Bruce–Ra's Relationship": 65,
      'Batman Origin': 72,
      'Gotham Corruption': 82,
    },
    {
      unit: 'Act IV — Reckoning',
      'Main Plot': 95,
      "Bruce–Ra's Relationship": 88,
      'Batman Origin': 91,
      'Gotham Corruption': 97,
    },
  ],

  episodes: [
    {
      unit: 'Ep 1 — Arrest',
      'Main Plot': 28,
      "Bruce–Ra's Relationship": 10,
      'Batman Origin': 22,
      'Gotham Corruption': 35,
    },
    {
      unit: 'Ep 2 — Prison',
      'Main Plot': 38,
      "Bruce–Ra's Relationship": 30,
      'Batman Origin': 15,
      'Gotham Corruption': 20,
    },
    {
      unit: 'Ep 3 — League',
      'Main Plot': 52,
      "Bruce–Ra's Relationship": 65,
      'Batman Origin': 44,
      'Gotham Corruption': 18,
    },
    {
      unit: 'Ep 4 — Gotham',
      'Main Plot': 60,
      "Bruce–Ra's Relationship": 48,
      'Batman Origin': 55,
      'Gotham Corruption': 58,
    },
    {
      unit: 'Ep 5 — Bat Cave',
      'Main Plot': 72,
      "Bruce–Ra's Relationship": 40,
      'Batman Origin': 88,
      'Gotham Corruption': 62,
    },
    {
      unit: 'Ep 6 — First Night',
      'Main Plot': 80,
      "Bruce–Ra's Relationship": 35,
      'Batman Origin': 78,
      'Gotham Corruption': 75,
    },
    {
      unit: 'Ep 7 — Betrayal',
      'Main Plot': 91,
      "Bruce–Ra's Relationship": 92,
      'Batman Origin': 86,
      'Gotham Corruption': 88,
    },
    {
      unit: 'Ep 8 — Climax',
      'Main Plot': 97,
      "Bruce–Ra's Relationship": 85,
      'Batman Origin': 95,
      'Gotham Corruption': 99,
    },
    {
      unit: 'Ep 9 — Dawn',
      'Main Plot': 72,
      "Bruce–Ra's Relationship": 55,
      'Batman Origin': 82,
      'Gotham Corruption': 48,
    },
  ],

  beats: [
    { unit: 'B1 — Bruce arrested',     'Main Plot': 25, "Bruce–Ra's Relationship": 5,  'Batman Origin': 18, 'Gotham Corruption': 40 },
    { unit: 'B2 — Fight in prison',    'Main Plot': 38, "Bruce–Ra's Relationship": 8,  'Batman Origin': 22, 'Gotham Corruption': 30 },
    { unit: 'B3 — Ducard arrives',     'Main Plot': 44, "Bruce–Ra's Relationship": 42, 'Batman Origin': 35, 'Gotham Corruption': 15 },
    { unit: 'B4 — League training',    'Main Plot': 55, "Bruce–Ra's Relationship": 68, 'Batman Origin': 48, 'Gotham Corruption': 18 },
    { unit: 'B5 — Temple burn',        'Main Plot': 72, "Bruce–Ra's Relationship": 82, 'Batman Origin': 60, 'Gotham Corruption': 22 },
    { unit: 'B6 — Wayne Manor',        'Main Plot': 58, "Bruce–Ra's Relationship": 45, 'Batman Origin': 65, 'Gotham Corruption': 55 },
    { unit: 'B7 — Bat cave found',     'Main Plot': 68, "Bruce–Ra's Relationship": 30, 'Batman Origin': 90, 'Gotham Corruption': 60 },
    { unit: 'B8 — Suit built',         'Main Plot': 74, "Bruce–Ra's Relationship": 28, 'Batman Origin': 95, 'Gotham Corruption': 58 },
    { unit: 'B9 — Falcone bust',       'Main Plot': 80, "Bruce–Ra's Relationship": 25, 'Batman Origin': 82, 'Gotham Corruption': 72 },
    { unit: 'B10 — Scarecrow attack',  'Main Plot': 85, "Bruce–Ra's Relationship": 30, 'Batman Origin': 78, 'Gotham Corruption': 88 },
    { unit: 'B11 — Ducard revealed',   'Main Plot': 94, "Bruce–Ra's Relationship": 98, 'Batman Origin': 88, 'Gotham Corruption': 82 },
    { unit: 'B12 — Train fight',       'Main Plot': 99, "Bruce–Ra's Relationship": 92, 'Batman Origin': 95, 'Gotham Corruption': 98 },
    { unit: 'B13 — Epilogue',          'Main Plot': 65, "Bruce–Ra's Relationship": 50, 'Batman Origin': 88, 'Gotham Corruption': 40 },
  ],
};

// Detail metadata keyed by "threadName|unit"
const NODE_META: Record<string, Omit<NodeMeta, 'threadId' | 'threadName' | 'unit' | 'intensity'>> = {
  "Main Plot|Ep 7 — Betrayal":      { summary: "Ra's al Ghul is revealed to be Ducard. Gotham's destruction plan accelerates. Bruce is left for dead at Wayne Manor as it burns.", entities: ['Bruce Wayne', "Ra's al Ghul", 'Alfred', 'Wayne Manor'] },
  "Main Plot|Ep 8 — Climax":        { summary: "Batman and Ra's duel aboard the microwave emitter train. Batman chooses not to kill Ra's but refuses to save him.", entities: ['Batman', "Ra's al Ghul", 'Gordon', 'Monorail Train'] },
  "Batman Origin|Ep 5 — Bat Cave":  { summary: "Bruce discovers the cave beneath Wayne Manor and begins constructing the Batman identity with Lucius Fox's help.", entities: ['Bruce Wayne', 'Alfred', 'Lucius Fox', 'Bat Cave'] },
  "Gotham Corruption|Ep 8 — Climax":{ summary: "The microwave emitter vaporises Gotham's water supply. Scarecrow's fear toxin released citywide. Chaos peaks.", entities: ['Scarecrow', 'Ra\'s al Ghul', 'Gotham Citizens', 'Microwave Emitter'] },
  "Bruce–Ra's Relationship|Ep 7 — Betrayal": { summary: "The mentor-student dynamic inverts. Bruce realises Ducard's teaching was a radicalisation process. Ra's announces his true identity and plan.", entities: ["Bruce Wayne", "Ra's al Ghul", 'League of Shadows'] },
};

const THREADS = [
  { key: 'Main Plot',                color: '#f97316' },
  { key: "Bruce–Ra's Relationship",  color: '#ec4899' },
  { key: 'Batman Origin',            color: '#22d3ee' },
  { key: 'Gotham Corruption',        color: '#a78bfa' },
];

const SCOPE_LABELS: Record<ScopeLevel, string> = {
  series:  'Series',
  seasons: 'Acts',
  episodes: 'Episodes',
  beats:   'Beats',
};

// ─────────────────────────────────────────────────────────────────────────────
// CUSTOM DOT — clickable node with yellow ring highlight
// ─────────────────────────────────────────────────────────────────────────────

interface ClickableDotProps extends DotProps {
  threadKey: string;
  threadColor: string;
  payload?: ThreadDataPoint;
  onNodeClick: (meta: NodeMeta) => void;
  selectedKey: string | null;
}

function ClickableDot({
  cx, cy, payload, threadKey, threadColor, onNodeClick, selectedKey,
}: ClickableDotProps) {
  if (cx == null || cy == null || payload == null) return null;

  const intensity = payload[threadKey] as number;
  const nodeKey = `${threadKey}|${payload.unit}`;
  const isSelected = selectedKey === nodeKey;

  const handleClick = useCallback(() => {
    const metaKey = Object.keys(NODE_META).find(k => k === nodeKey);
    onNodeClick({
      threadId: threadKey.toLowerCase().replace(/\s/g, '-'),
      threadName: threadKey,
      unit: payload.unit,
      intensity,
      summary: metaKey ? NODE_META[metaKey].summary : `${threadKey} intensity reaches ${intensity} at ${payload.unit}.`,
      entities: metaKey ? NODE_META[metaKey].entities : [],
    });
  }, [nodeKey, threadKey, intensity, payload.unit, onNodeClick]);

  return (
    <g onClick={handleClick} style={{ cursor: 'pointer' }}>
      {isSelected && (
        <circle cx={cx} cy={cy} r={12} fill="none" stroke="#fbbf24" strokeWidth={2.5} opacity={0.9} />
      )}
      <circle
        cx={cx}
        cy={cy}
        r={isSelected ? 7 : 5}
        fill={threadColor}
        stroke={isSelected ? '#fbbf24' : '#1e293b'}
        strokeWidth={isSelected ? 2 : 1.5}
      />
    </g>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// DETAIL PANEL
// ─────────────────────────────────────────────────────────────────────────────

function DetailPanel({ node, onClose }: { node: NodeMeta; onClose: () => void }) {
  const thread = THREADS.find(t => t.key === node.threadName);
  const intensityColor = node.intensity > 70 ? '#f97316' : node.intensity > 40 ? '#fbbf24' : '#22d3ee';

  return (
    <div className="mt-4 rounded-xl border border-white/10 bg-slate-900/80 backdrop-blur-sm p-5">
      <div className="flex items-start justify-between mb-3">
        <div>
          <p className="text-[11px] text-slate-400 uppercase tracking-wider mb-1">
            Details › {node.unit} › {node.threadName}
          </p>
          <div className="flex items-center gap-2">
            <span
              className="inline-block w-3 h-3 rounded-full flex-shrink-0"
              style={{ background: thread?.color ?? '#888' }}
            />
            <span className="text-sm font-semibold text-white">{node.threadName}</span>
            <span
              className="ml-2 text-xs font-bold px-2 py-0.5 rounded-full"
              style={{ background: intensityColor + '22', color: intensityColor }}
            >
              {node.intensity} intensity
            </span>
          </div>
        </div>
        <button
          onClick={onClose}
          className="text-slate-500 hover:text-slate-200 text-xs px-2 py-1 rounded hover:bg-white/10 transition-colors"
        >
          ✕ close
        </button>
      </div>

      <p className="text-sm text-slate-300 leading-relaxed mb-3">{node.summary}</p>

      {node.entities.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {node.entities.map(e => (
            <span key={e} className="text-xs bg-slate-800 text-slate-300 px-2 py-0.5 rounded-full border border-white/10">
              {e}
            </span>
          ))}
        </div>
      )}

      <div className="mt-4 rounded-lg border border-white/5 bg-slate-800/50 h-28 flex items-center justify-center">
        <span className="text-slate-600 text-xs">Board Image slot — media generation (v2)</span>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// INTENSITY GRADIENT AXIS LABEL
// ─────────────────────────────────────────────────────────────────────────────

function IntensityAxisTick({ x, y, payload }: { x?: number; y?: number; payload?: { value: number } }) {
  if (x == null || y == null || payload == null) return null;
  const v = payload.value;
  const color = v > 70 ? '#f97316' : v > 40 ? '#fbbf24' : '#22d3ee';
  return (
    <text x={x} y={y} dy={4} textAnchor="end" fill={color} fontSize={11}>
      {v}
    </text>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// MAIN COMPONENT
// ─────────────────────────────────────────────────────────────────────────────

export function ChronographPOC() {
  const [scope, setScope] = useState<ScopeLevel>('episodes');
  const [selectedNode, setSelectedNode] = useState<NodeMeta | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const data = SYNTHETIC_DATA[scope];

  const handleNodeClick = useCallback((meta: NodeMeta) => {
    const key = `${meta.threadName}|${meta.unit}`;
    setSelectedKey(prev => prev === key ? null : key);
    setSelectedNode(prev => prev && `${prev.threadName}|${prev.unit}` === key ? null : meta);
  }, []);

  const handleClose = useCallback(() => {
    setSelectedNode(null);
    setSelectedKey(null);
  }, []);

  // Current position marker — sits at 60% of the data for demo
  const currentPositionUnit = data[Math.floor(data.length * 0.6)]?.unit;

  return (
    <div className="bg-slate-950 text-white rounded-2xl p-6 w-full">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-lg font-bold tracking-tight">Chronograph</h2>
          <p className="text-xs text-slate-400 mt-0.5">Narrative intensity by {SCOPE_LABELS[scope].toLowerCase()}</p>
        </div>

        {/* Scope switcher */}
        <div className="flex gap-1 bg-slate-800 rounded-lg p-1">
          {(['series', 'seasons', 'episodes', 'beats'] as ScopeLevel[]).map(s => (
            <button
              key={s}
              onClick={() => { setScope(s); setSelectedNode(null); setSelectedKey(null); }}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-all ${
                scope === s
                  ? 'bg-slate-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700/50'
              }`}
            >
              {SCOPE_LABELS[s]}
            </button>
          ))}
        </div>
      </div>

      {/* Intensity scale legend */}
      <div className="flex items-center gap-2 mb-4 text-[10px] text-slate-500">
        <div className="flex items-center gap-1.5">
          <div className="w-16 h-2 rounded-full" style={{ background: 'linear-gradient(to right, #22d3ee, #fbbf24, #f97316)' }} />
        </div>
        <span>low intensity</span>
        <span className="mx-1">→</span>
        <span>high intensity</span>
      </div>

      {/* Chart */}
      <ResponsiveContainer width="100%" height={340}>
        <ComposedChart data={data} margin={{ top: 10, right: 20, left: 10, bottom: 80 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />

          <XAxis
            dataKey="unit"
            tick={{ fill: '#64748b', fontSize: 11 }}
            tickLine={false}
            axisLine={{ stroke: '#1e293b' }}
            angle={-35}
            textAnchor="end"
            height={80}
            interval={0}
          />

          <YAxis
            domain={[0, 100]}
            tick={IntensityAxisTick as any}
            tickLine={false}
            axisLine={false}
            ticks={[0, 25, 50, 75, 100]}
            width={38}
          />

          <Tooltip
            contentStyle={{ background: '#0f172a', border: '1px solid #1e293b', borderRadius: 8, fontSize: 12 }}
            labelStyle={{ color: '#94a3b8', marginBottom: 6 }}
            itemStyle={{ color: '#e2e8f0' }}
          />

          <Legend
            wrapperStyle={{ paddingTop: 12, fontSize: 12 }}
            formatter={(value) => <span style={{ color: '#94a3b8' }}>{value}</span>}
          />

          {/* Current position reference line */}
          {currentPositionUnit && (
            <ReferenceLine
              x={currentPositionUnit}
              stroke="#ef4444"
              strokeWidth={2}
              strokeDasharray="4 2"
              label={{ value: 'NOW', position: 'top', fill: '#ef4444', fontSize: 10 }}
            />
          )}

          {/* One Line per narrative thread */}
          {THREADS.map(thread => (
            <Line
              key={thread.key}
              type="monotone"
              dataKey={thread.key}
              stroke={thread.color}
              strokeWidth={2.5}
              dot={(dotProps: DotProps & { payload?: ThreadDataPoint }) => (
                <ClickableDot
                  key={`dot-${thread.key}-${dotProps.index}`}
                  {...dotProps}
                  threadKey={thread.key}
                  threadColor={thread.color}
                  onNodeClick={handleNodeClick}
                  selectedKey={selectedKey}
                />
              )}
              activeDot={false}
              isAnimationActive={true}
              animationDuration={600}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>

      {/* Detail panel */}
      {selectedNode && (
        <DetailPanel node={selectedNode} onClose={handleClose} />
      )}

      {!selectedNode && (
        <p className="text-center text-xs text-slate-600 mt-3">
          Click any dot to open the details panel
        </p>
      )}
    </div>
  );
}

export default ChronographPOC;
