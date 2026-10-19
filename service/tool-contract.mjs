import { OPENAI_FILE_SCHEMA } from './upload.mjs';

export const startTool = {
  name: 'story_atom_start',
  description: 'START HERE. Begin a Story Atom run on an attached script or PDF — pass the attachment as source_path (the host turns an uploaded file into a URL the service fetches) or, where the host exposes it, as the file object in file — or on supplied text (text). Returns a run id immediately while the source is prepared in the background. Poll story_atom_next with that run until the first form is ready, then fill and submit forms as usual. Every reply tells you exactly what to do next.',
  inputSchema: {
    type: 'object',
    $defs: { OpenAIFile: OPENAI_FILE_SCHEMA },
    properties: {
      file: { $ref: '#/$defs/OpenAIFile' },
      source_path: { type: 'string', description: 'Attachment path or URL. A URL is fetched and parsed server-side; a local path is read only in non-isolated deployments.' },
      text: { type: 'string' },
      name: { type: 'string' },
    },
    anyOf: [{ required: ['file'] }, { required: ['source_path'] }, { required: ['text'] }],
  },
  _meta: { 'openai/fileParams': ['file'] },
};
