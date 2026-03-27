import type { Node as ProseMirrorNode, Schema } from 'prosemirror-model'

export interface SceneDocSource {
  id: string
  title?: string | null
  summary?: string | null
  prose?: string | null
  projectedProse?: string | null
  ordinal?: number | null
  locationId?: string | null
  locationText?: string | null
  timeOfDay?: string | null
}

export interface SceneTextSegment {
  textStart: number
  textEnd: number
  docStart: number
  docEnd: number
}

export interface SceneDocMapping {
  sceneId: string
  locationId: string | null
  locationText: string
  timeOfDay: string | null
  prose: string
  ordinal: number
  segments: SceneTextSegment[]
}

export function createDocFromScenes(scenes: SceneDocSource[], schema: Schema): ProseMirrorNode {
  if (scenes.length === 0) {
    return schema.node('doc', null, [schema.node('paragraph')])
  }

  const sceneNodes = scenes
    .slice()
    .sort((a, b) => (a.ordinal ?? 0) - (b.ordinal ?? 0))
    .map((scene, index) => {
      const prose = scene.prose ?? scene.projectedProse ?? scene.summary ?? ''
      const paragraphs = prose.split(/\n\s*\n/)
      const paragraphNodes = (paragraphs.length > 0 ? paragraphs : ['']).map((paragraph) =>
        schema.node('paragraph', null, paragraph.trim() ? [schema.text(paragraph.trim())] : []),
      )
      const headerText = buildSceneHeader(scene, index)

      return schema.node(
        'scene_block',
        {
          sceneId: scene.id,
          locationId: scene.locationId ?? null,
          locationText: scene.locationText ?? '',
          timeOfDay: scene.timeOfDay ?? null,
          sequence: scene.ordinal ?? index,
        },
        [
          schema.node(
            'scene_header',
            {
              location: scene.locationText ?? '',
              timeOfDay: scene.timeOfDay ?? '',
              tags: [],
            },
            headerText ? [schema.text(headerText)] : [],
          ),
          ...paragraphNodes,
        ],
      )
    })

  return schema.node('doc', null, sceneNodes)
}

export function extractSceneMappings(
  doc: ProseMirrorNode,
  fallbackSceneId?: string,
): SceneDocMapping[] {
  const mappings: SceneDocMapping[] = []
  let sawSceneBlock = false

  doc.forEach((node, offset, index) => {
    if (node.type.name !== 'scene_block') return
    sawSceneBlock = true
    mappings.push(extractSceneBlock(node, offset, index))
  })

  if (!sawSceneBlock && fallbackSceneId) {
    const prose = collectParagraphText(doc)
    mappings.push({
      sceneId: fallbackSceneId,
      locationId: null,
      locationText: '',
      timeOfDay: null,
      prose,
      ordinal: 0,
      segments: collectFallbackSegments(doc),
    })
  }

  return mappings
}

export function getCombinedSceneText(mappings: SceneDocMapping[]): string {
  return mappings.map((mapping) => mapping.prose).join('\n\n')
}

export function sceneOffsetToDocPos(
  mapping: SceneDocMapping,
  offset: number,
  preferEnd = false,
): number {
  if (mapping.segments.length === 0) {
    return 1
  }

  const clampedOffset = Math.max(0, offset)

  for (let i = 0; i < mapping.segments.length; i += 1) {
    const segment = mapping.segments[i]
    if (clampedOffset < segment.textEnd) {
      return segment.docStart + (clampedOffset - segment.textStart)
    }

    if (clampedOffset === segment.textEnd) {
      return segment.docStart + (segment.textEnd - segment.textStart)
    }

    const nextSegment = mapping.segments[i + 1]
    if (nextSegment && clampedOffset < nextSegment.textStart) {
      return preferEnd
        ? segment.docStart + (segment.textEnd - segment.textStart)
        : nextSegment.docStart
    }
  }

  const lastSegment = mapping.segments[mapping.segments.length - 1]
  return lastSegment.docStart + (lastSegment.textEnd - lastSegment.textStart)
}

function buildSceneHeader(scene: SceneDocSource, index: number): string {
  const base = scene.title?.trim() || scene.locationText?.trim() || `Scene ${index + 1}`
  const timeText = scene.timeOfDay?.trim()
  return timeText ? `${base} - ${timeText}` : base
}

function extractSceneBlock(node: ProseMirrorNode, offset: number, index: number): SceneDocMapping {
  const paragraphs: string[] = []
  const segments: SceneTextSegment[] = []
  let cursor = 0

  node.forEach((child, childOffset) => {
    if (child.type.name !== 'paragraph') return

    const text = child.textBetween(0, child.content.size, '\n', '\n')
    paragraphs.push(text)

    if (text.length > 0) {
      const paragraphPos = offset + 1 + childOffset
      segments.push({
        textStart: cursor,
        textEnd: cursor + text.length,
        docStart: paragraphPos + 1,
        docEnd: paragraphPos + child.nodeSize - 1,
      })
    }

    cursor += text.length
    if (child !== node.lastChild) {
      cursor += 2
    }
  })

  return {
    sceneId: typeof node.attrs.sceneId === 'string' ? node.attrs.sceneId : `scene-${index}`,
    locationId: typeof node.attrs.locationId === 'string' ? node.attrs.locationId : null,
    locationText: typeof node.attrs.locationText === 'string' ? node.attrs.locationText : '',
    timeOfDay: typeof node.attrs.timeOfDay === 'string' ? node.attrs.timeOfDay : null,
    prose: paragraphs.join('\n\n'),
    ordinal: typeof node.attrs.sequence === 'number' ? node.attrs.sequence : index,
    segments,
  }
}

function collectParagraphText(doc: ProseMirrorNode): string {
  const paragraphs: string[] = []
  doc.forEach((node) => {
    if (node.type.name === 'paragraph') {
      paragraphs.push(node.textBetween(0, node.content.size, '\n', '\n'))
    }
  })
  return paragraphs.join('\n\n')
}

function collectFallbackSegments(doc: ProseMirrorNode): SceneTextSegment[] {
  const segments: SceneTextSegment[] = []
  let cursor = 0

  doc.forEach((node, offset) => {
    if (node.type.name !== 'paragraph') return
    const text = node.textBetween(0, node.content.size, '\n', '\n')
    if (text.length > 0) {
      segments.push({
        textStart: cursor,
        textEnd: cursor + text.length,
        docStart: offset + 1,
        docEnd: offset + node.nodeSize - 1,
      })
    }
    cursor += text.length
    if (node !== doc.lastChild) {
      cursor += 2
    }
  })

  return segments
}
