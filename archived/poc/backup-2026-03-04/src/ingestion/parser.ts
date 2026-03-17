import { readFileSync } from 'fs';
import { extname } from 'path';
import type { ScriptSegment, ScriptFormat } from '../types/index.js';

/** Estimate tokens from character count (~4 chars per token for English). */
export function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}

/** Detect script format from file extension. */
function detectFormat(filePath: string): ScriptFormat {
  const ext = extname(filePath).toLowerCase().replace('.', '');
  if (ext === 'md' || ext === 'txt' || ext === 'pdf') return ext as ScriptFormat;
  throw new Error(`Unsupported format: .${ext}. Use .md, .txt, or .pdf`);
}

/** Parse a markdown file into segments by heading. */
function parseMd(content: string): ScriptSegment[] {
  const segments: ScriptSegment[] = [];
  const lines = content.split('\n');
  let current: { title: string; lines: string[] } | null = null;
  let index = 0;

  for (const line of lines) {
    const headingMatch = line.match(/^#{1,3}\s+(.+)/);
    if (headingMatch) {
      if (current) {
        const text = current.lines.join('\n').trim();
        if (text) {
          segments.push({
            index: index++,
            type: 'section',
            title: current.title,
            content: text,
            charCount: text.length,
            estimatedTokens: estimateTokens(text),
          });
        }
      }
      current = { title: headingMatch[1].trim(), lines: [] };
    } else if (current) {
      current.lines.push(line);
    } else {
      // Content before any heading
      current = { title: 'Untitled', lines: [line] };
    }
  }

  // Flush last segment
  if (current) {
    const text = current.lines.join('\n').trim();
    if (text) {
      segments.push({
        index: index++,
        type: 'section',
        title: current.title,
        content: text,
        charCount: text.length,
        estimatedTokens: estimateTokens(text),
      });
    }
  }

  return segments;
}

/** Parse a plain text file into segments by chapter/episode markers. */
function parseTxt(content: string): ScriptSegment[] {
  const segments: ScriptSegment[] = [];

  // Split on chapter/episode/scene markers
  const pattern = /^(Chapter\s+\d+[:\s].*|Episode\s+\d+[:\s]?.*|Scene\s+\d+[:\s]?.*|ACT\s+[IVX\d]+[:\s]?.*)$/gim;

  const markers: { index: number; title: string }[] = [];
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(content)) !== null) {
    markers.push({ index: match.index, title: match[0].trim() });
  }

  if (markers.length === 0) {
    // No structural markers — treat as single block or split by double newlines
    const blocks = content.split(/\n\s*\n/).filter((b) => b.trim());
    if (blocks.length <= 3) {
      // Small file, one segment
      return [{
        index: 0,
        type: 'block',
        content: content.trim(),
        charCount: content.trim().length,
        estimatedTokens: estimateTokens(content.trim()),
      }];
    }
    // Split into paragraph blocks
    return blocks.map((block, i) => ({
      index: i,
      type: 'block' as const,
      content: block.trim(),
      charCount: block.trim().length,
      estimatedTokens: estimateTokens(block.trim()),
    }));
  }

  // Content before first marker (e.g., season outline)
  if (markers[0].index > 0) {
    const preamble = content.slice(0, markers[0].index).trim();
    if (preamble) {
      segments.push({
        index: 0,
        type: 'section',
        title: 'Preamble',
        content: preamble,
        charCount: preamble.length,
        estimatedTokens: estimateTokens(preamble),
      });
    }
  }

  // Extract content between markers
  for (let i = 0; i < markers.length; i++) {
    const start = markers[i].index;
    const end = i + 1 < markers.length ? markers[i + 1].index : content.length;
    const text = content.slice(start, end).trim();

    // Determine type from marker
    let type: ScriptSegment['type'] = 'chapter';
    const titleLower = markers[i].title.toLowerCase();
    if (titleLower.startsWith('episode')) type = 'section';
    else if (titleLower.startsWith('scene')) type = 'scene';
    else if (titleLower.startsWith('act')) type = 'section';

    segments.push({
      index: segments.length,
      type,
      title: markers[i].title,
      content: text,
      charCount: text.length,
      estimatedTokens: estimateTokens(text),
    });
  }

  return segments;
}

/** Parse a PDF file into segments. */
async function parsePdf(filePath: string): Promise<ScriptSegment[]> {
  // pdf-parse is CJS, use dynamic import
  const pdfParse = (await import('pdf-parse')).default;
  const buffer = readFileSync(filePath);
  const data = await pdfParse(buffer);
  const content = data.text;

  // Try to find scene/chapter structure, fall back to txt parser
  return parseTxt(content);
}

/**
 * Parse a script file into structured segments.
 */
export async function parseScript(filePath: string): Promise<{
  segments: ScriptSegment[];
  format: ScriptFormat;
  totalChars: number;
  totalEstimatedTokens: number;
}> {
  const format = detectFormat(filePath);

  let segments: ScriptSegment[];

  if (format === 'pdf') {
    segments = await parsePdf(filePath);
  } else {
    const content = readFileSync(filePath, 'utf-8');
    segments = format === 'md' ? parseMd(content) : parseTxt(content);
  }

  const totalChars = segments.reduce((sum, s) => sum + s.charCount, 0);
  const totalEstimatedTokens = segments.reduce((sum, s) => sum + s.estimatedTokens, 0);

  return { segments, format, totalChars, totalEstimatedTokens };
}
