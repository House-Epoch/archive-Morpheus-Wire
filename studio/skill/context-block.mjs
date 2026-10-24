// Directive C2 (correction.wadd.5): the 'Context from the graph' block the pre-graph (Time Graph and Binding) gets when the person
// has confirmed a placement. Absent context returns '' so the prompts stay byte-identical.
export const contextBlock = context => (context ? `Context from the graph (the person confirmed where this source sits; use it, and weigh the text against it):\n${context}\n\n` : '');
