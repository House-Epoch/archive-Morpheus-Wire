/** Owned document metadata is not model guidance or part of the pinned contract. */
export function instructionMarkdownBody(value) {
  return String(value).replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
    .replace(/^---\n[\s\S]*?\n---(?:\n|$)/, '').trim();
}
