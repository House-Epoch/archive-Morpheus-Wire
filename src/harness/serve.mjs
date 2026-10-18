// TEST HARNESS entry point: the Story Atom service with the research harness attached.
// Production / embedding uses src/service/server.mjs directly.
import { attach } from './attach.mjs';
attach();
await import('../service/server.mjs');
