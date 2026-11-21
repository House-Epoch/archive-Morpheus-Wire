import {z} from 'zod';

/** Offsets are half-open UTF-16 code units, matching String.slice. Lines are one-based. */
export const SourceRangeSchema=z.object({start:z.number().int().nonnegative(),end:z.number().int().nonnegative(),line_start:z.number().int().positive(),line_end:z.number().int().positive()}).strict();
export type SourceRange=z.infer<typeof SourceRangeSchema>;
export const SourceNestedHeadingSchema=SourceRangeSchema.extend({title:z.string(),kind:z.enum(['scene_heading','prose_section'])}).strict();
export const SourceSectionSchema=SourceRangeSchema.extend({id:z.string(),local_id:z.string(),title:z.string(),kind:z.enum(['preamble','scene_heading','story_page','prose_section','document_auxiliary']),heading:SourceRangeSchema.nullable(),nested_headings:z.array(SourceNestedHeadingSchema)}).strict();
export type SourceSection=z.infer<typeof SourceSectionSchema>;
export const SourceChunkSchema=SourceRangeSchema.extend({id:z.string(),local_id:z.string(),text:z.string(),section_ids:z.array(z.string())}).strict();
export type SourceChunk=z.infer<typeof SourceChunkSchema>;
export const SourceTextSpanSchema=SourceRangeSchema.extend({text:z.string()}).strict();
export type SourceTextSpan=z.infer<typeof SourceTextSpanSchema>;
export const DialogueCandidateSchema=SourceRangeSchema.extend({
 id:z.string(),local_id:z.string(),source_id:z.string(),source_revision_id:z.string(),section_id:z.string().nullable(),chunk_ids:z.array(z.string()),
 origin:z.enum(['screenplay_cue','prose_quote']),speech_status:z.literal('needs_classification'),
 raw_text:z.string(),text:z.string(),spoken_spans:z.array(SourceTextSpanSchema),
 raw_cue:z.string().nullable(),speaker_hint:z.string().nullable(),cue:SourceTextSpanSchema.nullable(),
 parentheticals:z.array(SourceTextSpanSchema),delivery:z.enum(['voice_over','off_screen','unspecified']),collective_hint:z.boolean(),
 scene_heading:z.string().nullable(),quote_style:z.enum(['straight_double','curly_double','curly_single']).nullable()
}).strict();
export type DialogueCandidate=z.infer<typeof DialogueCandidateSchema>;
export const PreparedSourceSchema=z.object({
 source_id:z.string(),source_revision_id:z.string(),title:z.string(),algorithm:z.literal('mw2-source-structure-v2'),offset_unit:z.literal('utf16_code_unit'),
 text_length:z.number().int().nonnegative(),text_sha256:z.string(),max_chars:z.number().int().positive(),
 chunks:z.array(SourceChunkSchema),candidates:z.array(DialogueCandidateSchema),
 structure:z.object({sections:z.array(SourceSectionSchema),line_count:z.number().int().nonnegative(),scene_heading_count:z.number().int().nonnegative(),story_page_count:z.number().int().nonnegative(),screenplay_candidate_count:z.number().int().nonnegative(),quote_candidate_count:z.number().int().nonnegative(),spoken_physical_line_count:z.number().int().nonnegative(),unmatched_quotes:z.array(SourceTextSpanSchema)}).strict()
}).strict();
export type PreparedSource=z.infer<typeof PreparedSourceSchema>;
export interface SourceSegmentationInput {id:string;revision_id:string;title:string;authored_text:string}
