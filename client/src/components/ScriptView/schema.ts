/**
 * PROSEMIRROR DOCUMENT SCHEMA
 *
 * Defines the document structure for Script View.
 * Paragraphs, scenes, inline formatting.
 */

import { Schema } from 'prosemirror-model';

/**
 * Script View document schema.
 *
 * Structure:
 * - doc → scene_block* | paragraph*
 * - scene_block → scene_header paragraph+
 * - paragraph → inline*
 * - inline → text | hard_break
 *
 * Beat spans are NOT in the schema — they are ProseMirror Decorations
 * (ephemeral overlays that don't modify the document model).
 */
export const scriptSchema = new Schema({
  nodes: {
    doc: {
      content: '(scene_block | paragraph)+',
    },

    /**
     * Scene block — a GP1 scene container.
     * Contains a header and paragraphs of prose.
     */
    scene_block: {
      content: 'scene_header paragraph+',
      group: 'block',
      attrs: {
        sceneId: { default: null },
        locationId: { default: null },
        locationText: { default: '' },
        timeOfDay: { default: null },
        sequence: { default: 0 },
      },
      parseDOM: [{ tag: 'section.scene-block' }],
      toDOM(node) {
        return ['section', {
          class: 'scene-block',
          'data-scene-id': node.attrs.sceneId,
          'data-location-id': node.attrs.locationId,
        }, 0];
      },
    },

    /**
     * Scene header — displays location, time, and narrative tags.
     * Not directly editable by the writer (system-managed).
     */
    scene_header: {
      content: 'text*',
      attrs: {
        location: { default: '' },
        timeOfDay: { default: '' },
        tags: { default: [] },
      },
      parseDOM: [{ tag: 'div.scene-header' }],
      toDOM(node) {
        return ['div', {
          class: 'scene-header',
          contenteditable: 'false',
        }, 0];
      },
    },

    paragraph: {
      content: 'inline*',
      group: 'block',
      parseDOM: [{ tag: 'p' }],
      toDOM() { return ['p', 0]; },
    },

    text: {
      group: 'inline',
    },

    hard_break: {
      inline: true,
      group: 'inline',
      selectable: false,
      parseDOM: [{ tag: 'br' }],
      toDOM() { return ['br']; },
    },
  },

  marks: {
    bold: {
      parseDOM: [
        { tag: 'strong' },
        { tag: 'b' },
        { style: 'font-weight=bold' },
        { style: 'font-weight=700' },
      ],
      toDOM() { return ['strong', 0]; },
    },

    italic: {
      parseDOM: [
        { tag: 'em' },
        { tag: 'i' },
        { style: 'font-style=italic' },
      ],
      toDOM() { return ['em', 0]; },
    },

    /**
     * Staging mark — applied to LLM-generated prose before user commits.
     * Distinct visual treatment: faded background, accept/reject controls.
     */
    staging: {
      attrs: {
        generationId: { default: null },
      },
      parseDOM: [{ tag: 'span.staging' }],
      toDOM(mark) {
        return ['span', {
          class: 'staging',
          'data-generation-id': mark.attrs.generationId,
        }, 0];
      },
    },
  },
});

export default scriptSchema;
