// Local boundary: source bytes are decoded by the host before this core runs.
// Deliberately no remote URL resolver, HTTP client, or implicit provider fallback.
export async function extractDocument() { throw new Error('LOCAL_HOST_EXTRACTION_REQUIRED'); }
export async function getUploadedDocument() { throw new Error('REMOTE_UPLOAD_DISABLED'); }
export const readableUploadError = error => error.message;
