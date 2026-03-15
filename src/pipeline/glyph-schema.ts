/**
 * Glyphic Breadcrumb RAG — Schema & Core Types
 *
 * Defines the glyph graph structure:
 * - GlyphNode: a single entity/field with a glyph anchor ID
 * - GlyphEdge: relationship between nodes
 * - GlyphGraph: full graph that serializes to compressed XML
 */

import { deflateSync, inflateSync } from 'zlib';

// ── Types ──────────────────────────────────────────────────────────────

export type NodeType = 'entity' | 'field' | 'relation' | 'domain' | 'category' | 'value';

export interface GlyphNode {
  glyphId: string;       // e.g. "⬡A1" — the visual anchor symbol + code
  label: string;         // human-readable name
  content: string;       // the actual text/context payload
  nodeType: NodeType;    // entity | field | relation | domain | category | value
  metadata: Record<string, string>;
}

export interface GlyphEdge {
  sourceGlyph: string;   // glyphId of source
  targetGlyph: string;   // glyphId of target
  relation: string;      // has | references | depends_on | etc.
}

// ── GlyphGraph ─────────────────────────────────────────────────────────

export class GlyphGraph {
  name: string;
  nodes: GlyphNode[] = [];
  edges: GlyphEdge[] = [];

  constructor(name: string) {
    this.name = name;
  }

  addNode(
    glyphId: string,
    label: string,
    content: string,
    nodeType: NodeType = 'entity',
    meta: Record<string, string> = {},
  ): GlyphNode {
    const node: GlyphNode = { glyphId, label, content, nodeType, metadata: meta };
    this.nodes.push(node);
    return node;
  }

  addEdge(source: string, target: string, relation: string = 'has'): GlyphEdge {
    const edge: GlyphEdge = { sourceGlyph: source, targetGlyph: target, relation };
    this.edges.push(edge);
    return edge;
  }

  /** Serialize graph to XML string. */
  toXml(): string {
    const lines: string[] = [];
    lines.push(`<glyph_graph name="${escapeXml(this.name)}">`);

    lines.push('  <nodes>');
    for (const n of this.nodes) {
      lines.push(`    <node glyph="${escapeXml(n.glyphId)}" type="${escapeXml(n.nodeType)}">`);
      lines.push(`      <label>${escapeXml(n.label)}</label>`);
      lines.push(`      <content>${escapeXml(n.content)}</content>`);
      if (Object.keys(n.metadata).length > 0) {
        lines.push('      <meta>');
        for (const [k, v] of Object.entries(n.metadata)) {
          lines.push(`        <${k}>${escapeXml(String(v))}</${k}>`);
        }
        lines.push('      </meta>');
      }
      lines.push('    </node>');
    }
    lines.push('  </nodes>');

    lines.push('  <edges>');
    for (const e of this.edges) {
      lines.push(`    <edge src="${escapeXml(e.sourceGlyph)}" tgt="${escapeXml(e.targetGlyph)}" rel="${escapeXml(e.relation)}" />`);
    }
    lines.push('  </edges>');

    lines.push('</glyph_graph>');
    return lines.join('\n');
  }

  /** Serialize to base64-encoded zlib-compressed XML string. */
  toCompressedXml(): string {
    const xmlBytes = Buffer.from(this.toXml(), 'utf-8');
    const compressed = deflateSync(xmlBytes, { level: 9 });
    return compressed.toString('base64');
  }

  /** Reconstruct graph from compressed XML string. */
  static fromCompressedXml(data: string): GlyphGraph {
    const xmlBytes = inflateSync(Buffer.from(data, 'base64'));
    const xmlStr = xmlBytes.toString('utf-8');
    return GlyphGraph.parseXml(xmlStr);
  }

  /** Parse XML string into a GlyphGraph. */
  static parseXml(xmlStr: string): GlyphGraph {
    // Lightweight XML parsing without external deps
    const nameMatch = xmlStr.match(/glyph_graph\s+name="([^"]*)"/);
    const graph = new GlyphGraph(nameMatch ? unescapeXml(nameMatch[1]) : 'unnamed');

    // Parse nodes
    const nodeRegex = /<node\s+glyph="([^"]*)"\s+type="([^"]*)">([\s\S]*?)<\/node>/g;
    let nodeMatch: RegExpExecArray | null;
    while ((nodeMatch = nodeRegex.exec(xmlStr)) !== null) {
      const glyphId = unescapeXml(nodeMatch[1]);
      const nodeType = unescapeXml(nodeMatch[2]) as NodeType;
      const inner = nodeMatch[3];

      const labelMatch = inner.match(/<label>([\s\S]*?)<\/label>/);
      const contentMatch = inner.match(/<content>([\s\S]*?)<\/content>/);
      const label = labelMatch ? unescapeXml(labelMatch[1]) : '';
      const content = contentMatch ? unescapeXml(contentMatch[1]) : '';

      const meta: Record<string, string> = {};
      const metaMatch = inner.match(/<meta>([\s\S]*?)<\/meta>/);
      if (metaMatch) {
        const tagRegex = /<(\w+)>([\s\S]*?)<\/\1>/g;
        let tm: RegExpExecArray | null;
        while ((tm = tagRegex.exec(metaMatch[1])) !== null) {
          meta[tm[1]] = unescapeXml(tm[2]);
        }
      }

      graph.addNode(glyphId, label, content, nodeType, meta);
    }

    // Parse edges
    const edgeRegex = /<edge\s+src="([^"]*)"\s+tgt="([^"]*)"\s+rel="([^"]*)"\s*\/>/g;
    let edgeMatch: RegExpExecArray | null;
    while ((edgeMatch = edgeRegex.exec(xmlStr)) !== null) {
      graph.addEdge(
        unescapeXml(edgeMatch[1]),
        unescapeXml(edgeMatch[2]),
        unescapeXml(edgeMatch[3]),
      );
    }

    return graph;
  }

  /** Programmatic glyph point query — pull context for a specific node. */
  queryNode(glyphId: string): GlyphNode | null {
    return this.nodes.find(n => n.glyphId === glyphId) ?? null;
  }

  /** Get all nodes connected to a glyph point. */
  getNeighbors(glyphId: string): GlyphNode[] {
    const neighborIds = new Set<string>();
    for (const e of this.edges) {
      if (e.sourceGlyph === glyphId) neighborIds.add(e.targetGlyph);
      else if (e.targetGlyph === glyphId) neighborIds.add(e.sourceGlyph);
    }
    return this.nodes.filter(n => neighborIds.has(n.glyphId));
  }
}

// ── XML escape helpers ─────────────────────────────────────────────────

function escapeXml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function unescapeXml(s: string): string {
  return s
    .replace(/&apos;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&gt;/g, '>')
    .replace(/&lt;/g, '<')
    .replace(/&amp;/g, '&');
}
