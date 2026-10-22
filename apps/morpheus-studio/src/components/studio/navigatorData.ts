export type GraphNode = { id: string; kind: string; name?: string; description?: string; text?: string; level?: number; time_points?: string[]; fields?: Record<string, unknown>; stale?: boolean; version?: number };
export type MediaAsset = { media_id: string; mime_type: string; clean_path: string; display_path?: string; width?: number; height?: number; duration_ms?: number; available: boolean; details?: { label?: string } };
export type MediaLink = { link_id: string; media_id: string; node: string; time_point?: string; role: string; slot?: string; is_current: boolean };
export type NavigatorData = { projectId: string; revision: number; status: string; nodes: GraphNode[]; timePoints: GraphNode[]; edges: { parent_id: string; child_id: string }[]; media: MediaAsset[]; links: MediaLink[]; sources: Record<string, unknown>[]; flags: Record<string, unknown>[] };
export const mediaUrl = (projectId: string, path: string) => `/api/projects/${encodeURIComponent(projectId)}/file/${path.split('/').map(encodeURIComponent).join('/')}`;
export type Position = { x: number; y: number; width: number; height: number; originX: number; originY: number };
export function layoutGraph(nodes: GraphNode[], edges: NavigatorData['edges'], prior: Map<string, Position>, width: number, sizes: Map<string, {width: number; height: number}>) {
  const placed = new Map<string, Position>();
  const cells = new Map<string, Position[]>(), cellSize = 256;
  const keys = (p: Position) => {
    const result: string[] = [];
    for (let x=Math.floor((p.x-p.width/2-32)/cellSize);x<=Math.floor((p.x+p.width/2+32)/cellSize);x++)
      for (let y=Math.floor((p.y-p.height/2-38)/cellSize);y<=Math.floor((p.y+p.height/2+38)/cellSize);y++) result.push(`${x}:${y}`);
    return result;
  };
  const overlaps = (p: Position) => keys(p).some(key => (cells.get(key)??[]).some(q => Math.abs(p.x-q.x) < (p.width+q.width)/2+32 && Math.abs(p.y-q.y) < (p.height+q.height)/2+38));
  const parents = new Map(edges.map(e=>[e.child_id,e.parent_id]));
  let bottom = 0;
  // Keep existing nodes first. Additions only search for space around their parent.
  const ordered = [...nodes].sort((a,b) => Number(prior.has(b.id))-Number(prior.has(a.id)));
  for (const node of ordered) {
    const size = sizes.get(node.id) ?? {width: 104, height: 104};
    const old = prior.get(node.id);
    const anchor = old ?? placed.get(parents.get(node.id) ?? '') ?? {x: width/2, y: 140};
    let p: Position = {...size, x: anchor.x, y: anchor.y, originX: anchor.x, originY: anchor.y};
    for (let step=0; step<256; step++) {
      if (step) { const angle=step*2.399963, radius=26*Math.sqrt(step); p={...p,x:Math.max(size.width/2+24,Math.min(width-size.width/2-24,anchor.x+Math.cos(angle)*radius)),y:Math.max(size.height/2+24,anchor.y+Math.sin(angle)*radius)}; }
      if (!overlaps(p)) break;
    }
    // A dense story must never trap the UI in a full-graph spiral search.
    // Below the occupied extent there is always a collision-free position.
    if (overlaps(p)) p={...p,x:width/2,y:bottom+size.height/2+39};
    placed.set(node.id,p);
    bottom=Math.max(bottom,p.y+p.height/2);
    for (const key of keys(p)) { const bucket=cells.get(key)??[];bucket.push(p);cells.set(key,bucket); }
  }
  return placed;
}
