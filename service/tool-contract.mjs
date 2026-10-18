import { OPENAI_FILE_SCHEMA } from './upload.mjs';

export const startTool = {
  name: 'story_atom_start',
  description: 'START HERE. Begin a Story Atom run on a directly attached script or PDF (file), or on supplied text (text). No filesystem path is needed. Returns the first job. Every reply tells you exactly what to do next.',
  inputSchema: {
    type: 'object',
    $defs: { OpenAIFile: OPENAI_FILE_SCHEMA },
    properties: {
      file: { $ref: '#/$defs/OpenAIFile' },
      text: { type: 'string' },
      name: { type: 'string' },
    },
    anyOf: [{ required: ['file'] }, { required: ['text'] }],
  },
  _meta: { 'openai/fileParams': ['file'] },
};
