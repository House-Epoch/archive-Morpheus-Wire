// SAMO 10: frozen role, WORKSPACES and SEAMS text on every tool result.
import { ROLE_REINFORCEMENT, WORKSPACE_REINFORCEMENT } from './schema_mode.mjs';

export function reinforceToolResult(value) {
  // 08 section 5: structuredContent is visible to both model and widget.
  // Large preloaded forms appear there once; content keeps the exact host instructions.
  const hasForm = value?.form && typeof value.form === 'object' && !Array.isArray(value.form);
  const summary = hasForm ? Object.fromEntries(['run', 'project_id', 'stage', 'source_status', 'done', 'rejected']
    .filter(key => value[key] !== undefined).map(key => [key, value[key]])) : null;
  const result = value?.content ? value : hasForm ? {
    content: [{ type: 'text', text: JSON.stringify(summary) },
      ...(typeof value.instructions === 'string' ? [{ type: 'text', text: value.instructions }] : [])],
    structuredContent: value,
  } : { content: [{ type: 'text', text: typeof value === 'string' ? value : JSON.stringify(value) }],
    ...(value && typeof value === 'object' ? { structuredContent: value } : {}) };
  const content = result.content || [];
  const contains = text => typeof text === 'string' && text.includes(ROLE_REINFORCEMENT) && text.includes(WORKSPACE_REINFORCEMENT);
  const present = content.some(item => {
    if (item.type !== 'text') return false;
    if (contains(item.text)) return true;
    try { return contains(JSON.parse(item.text)?.reinforcement); } catch { return false; }
  });
  return { ...result, content: present ? content : [...content, { type: 'text', text: ROLE_REINFORCEMENT + '\n\n' + WORKSPACE_REINFORCEMENT }] };
}