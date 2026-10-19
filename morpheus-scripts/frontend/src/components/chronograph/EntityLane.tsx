"use client";

interface NarrativePoint {
  id: string;
  story_position: number;
  emotional_point_id: string;
  valence: number;
  arousal: number;
  display_color: string;
}

interface EntityLaneProps {
  entity: {
    id: string;
    entity_id: string;
    name: string;
    symbol: string;
    symbol_color: string;
  };
  points: NarrativePoint[];
  width: number;
  onPointClick?: (point: NarrativePoint) => void;
}

export function EntityLane({
  entity,
  points,
  width,
  onPointClick,
}: EntityLaneProps) {
  return (
    <div className="flex items-center gap-4 py-2">
      {/* Entity label */}
      <div className="w-24 flex items-center gap-2 shrink-0">
        <span
          className="glyph text-lg"
          style={{ color: entity.symbol_color }}
        >
          {entity.symbol}
        </span>
        <span className="text-sm truncate">{entity.name}</span>
      </div>
      
      {/* Lane track */}
      <div
        className="chronograph-lane flex-1 bg-[var(--card)] rounded"
        style={{ width }}
      >
        {/* Connection line */}
        <svg
          className="absolute inset-0 w-full h-full"
          preserveAspectRatio="none"
        >
          <path
            d={generatePath(points, width)}
            fill="none"
            stroke={entity.symbol_color}
            strokeWidth="2"
            strokeOpacity="0.5"
          />
        </svg>
        
        {/* Points */}
        {points.map((point) => (
          <div
            key={point.id}
            className="chronograph-point"
            style={{
              left: `${point.story_position * 100}%`,
              top: "50%",
              transform: "translate(-50%, -50%)",
              backgroundColor: point.display_color,
              border: `2px solid ${entity.symbol_color}`,
            }}
            onClick={() => onPointClick?.(point)}
            title={`${point.emotional_point_id} (V:${point.valence.toFixed(2)}, A:${point.arousal.toFixed(2)})`}
          />
        ))}
      </div>
    </div>
  );
}

function generatePath(points: NarrativePoint[], width: number): string {
  if (points.length < 2) return "";
  
  const sortedPoints = [...points].sort(
    (a, b) => a.story_position - b.story_position
  );
  
  const pathPoints = sortedPoints.map((p) => ({
    x: p.story_position * width,
    y: 20, // Center of lane
  }));
  
  let path = `M ${pathPoints[0].x} ${pathPoints[0].y}`;
  
  for (let i = 1; i < pathPoints.length; i++) {
    const prev = pathPoints[i - 1];
    const curr = pathPoints[i];
    const cpX = (prev.x + curr.x) / 2;
    path += ` Q ${cpX} ${prev.y} ${curr.x} ${curr.y}`;
  }
  
  return path;
}

