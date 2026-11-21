// The state decision's model call: story_atom_states asks with {task, system, input}; the pregraph model function takes
// callType, model, system and prompt, and returns text. This moves one shape to the other and reads the JSON answer.
import { CONFIG, answerOf } from '../../pregraph/pregraph.mjs';

export const decideCaller = (callModel, config = CONFIG) => async ({ task, system, input }) => {
  const out = await callModel({ callType: task, model: config.repairModel, system, prompt: JSON.stringify(input), effort: 'low', maxTokens: config.repairMaxTokens, config });
  return answerOf(out.text);
};
