MODULE G - PAGE BATCH REPAIR DIRECTIVE

Repair only the rejected page assignment for the supplied scene. Preserve valid
page order, dialogue mapping, cues, and every approved beat/frame reference.
Return 2-4 pages whose beat lists cover every approved scene beat exactly once;
do not author or omit story events. Use globally stable
`page_<scene_id>_<number>` IDs and return only `page_batch_schema` JSON.
