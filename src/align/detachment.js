/**
 * Step 2.3: Progressive Source Detachment & Byte-Pointer Manager
 * Once an agent or pipeline certifies a Temporal Point 'aligned',
 * the verbatim source text is detached into cold storage, leaving behind
 * clean byte-offset pointers.
 */

export class SourceDetachmentManager {
  constructor() {
    // tp_id -> cold storage record
    this.coldStore = new Map();
  }

  /**
   * Certify and detach a Temporal Point's source slice.
   */
  detachSlice(temporalPoint) {
    const rawSlice = temporalPoint.source_slice;
    const tpId = temporalPoint.tp_id;

    // Archive verbatim text in cold store
    this.coldStore.set(tpId, {
      tp_id: tpId,
      scene_slugline: temporalPoint.scene_slugline,
      verbatim_text: rawSlice.text,
      byte_start: rawSlice.byte_start,
      byte_end: rawSlice.byte_end,
      token_count: rawSlice.estimated_tokens,
      archived_at: new Date().toISOString()
    });

    // Replace working slice with clean cold pointer
    return {
      tp_id: tpId,
      seq_order: temporalPoint.seq_order,
      scene_slugline: temporalPoint.scene_slugline,
      status: 'aligned',
      active_entities: temporalPoint.active_entities,
      laya_decision: temporalPoint.laya_decision,
      cold_source_pointer: {
        byte_start: rawSlice.byte_start,
        byte_end: rawSlice.byte_end,
        token_count: rawSlice.estimated_tokens
      }
    };
  }

  /**
   * Inspect cold source on demand (if historical cross-examination is ever requested)
   */
  inspectColdSource(tpId) {
    return this.coldStore.get(tpId) || null;
  }
}
