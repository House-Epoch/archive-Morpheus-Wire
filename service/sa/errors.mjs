// Error code and stage of a tool or handler failure: the code is the uppercase message (or INTERNAL_ERROR), the stage groups it for the caller.
const ERROR_STAGES = [
  [/^(CHOOSE_ONE_SOURCE|MISSING_SOURCE|NO_SUCH_SOURCE|SOURCE_PATH_DISABLED)$/, 'source-selection'],
  [/^(INVALID_FILE_URL|FILE_URL_NOT_ALLOWED|FILE_HOST_UNAVAILABLE|FILE_DOWNLOAD_TIMEOUT|FILE_DOWNLOAD_FAILED|FILE_TOO_LARGE)$/, 'download'],
  [/^(INVALID_FILE|EMPTY_FILE|UNSUPPORTED_FILE_TYPE|FILE_TYPE_MISMATCH|UNSUPPORTED_FILE_ENCODING|PDF_TOO_MANY_PAGES|DOCUMENT_TEXT_TOO_LARGE|PDF_NO_EXTRACTABLE_TEXT|PDF_PARSE_FAILED|DOCX_PARSE_FAILED|EMPTY_SOURCE)$/, 'extract'],
  [/^NO_SUCH_/, 'lookup'],
  [/^(UNAUTHORIZED|FORBIDDEN_SCOPE)$/, 'auth'],
  [/^(UNKNOWN_TOOL|UNKNOWN_ACTION)$/, 'dispatch'],
  [/^MORPHEUS_/, 'handoff'],
  [/^PRESS_/, 'press'],
];
export const codeOf = e => (typeof e?.message === 'string' && /^[A-Z][A-Z0-9_]*$/.test(e.message) ? e.message : 'INTERNAL_ERROR');
export const stageOf = c => (ERROR_STAGES.find(([re]) => re.test(c)) || [null, 'internal'])[1];
