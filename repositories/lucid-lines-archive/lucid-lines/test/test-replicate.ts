import 'dotenv/config';
import { callReferenceModel, get_reference_model } from '../src/services/replicate.js';

console.log('Active model:', get_reference_model().name);
console.log('Model URL:', get_reference_model().url);

const prompt = 'character reference portrait, medium close-up shot, eye-level angle, young woman with brown hair, character named Molly, no text, no watermark, no words, no writing visible in image';

console.log('Calling reference model...');
const result = await callReferenceModel(prompt);
console.log('Success:', result.success);
console.log('Error:', result.error);
if (result.outputUrl) console.log('URL:', result.outputUrl.slice(0, 100));
