import { Resvg } from '@resvg/resvg-js';
import { type ScopeNode } from './schema.js';
import { renderScopeToSVG, renderTimelineContactSheetSVG, type RenderOptions } from './renderer.js';

/**
 * Converts a ScopeNode into a crisp PNG Buffer using @resvg/resvg-js (Node-only)
 */
export function renderScopeToPNG(scope: ScopeNode, options: RenderOptions = {}): Buffer {
  const svgString = renderScopeToSVG(scope, options);
  const resvg = new Resvg(svgString, {
    fitTo: {
      mode: 'width',
      value: options.widthPx ?? 800,
    },
  });
  const pngData = resvg.render();
  return pngData.asPng();
}

/**
 * Renders a 2x2 4-Beat Animation Contact Sheet PNG Buffer for Timeline previewing (§10.Part1.2.2)
 */
export function renderTimelineContactSheetPNG(scope: ScopeNode, _timelineId?: string): Buffer {
  const svgString = renderTimelineContactSheetSVG(scope);
  const resvg = new Resvg(svgString, {
    fitTo: {
      mode: 'width',
      value: 840,
    },
  });
  return resvg.render().asPng();
}
