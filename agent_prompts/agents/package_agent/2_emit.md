## What you emit

Agent: `package_agent`.

## Only output
No model emit; assembler only. This agent is not called by the LLM runner. `package.media.assemble` mints delivery leaves. Do not return nodes, patches, or commentary JSON from a model.

## You mint
Assembler namespaces (code, not LLM):

| Prefix | Role |
|--------|------|
| `media_{picture}` | hub linking image / sound / video leaves |
| `image_{picture}` | still generation package |
| `sound_{picture}` | audio generation package |
| `video_{picture}` | motion / video package leaf |
| `comic_page_{page}` | ready comic sheet: page-claimed dialogue onto panel slots + draw prompt |

Assembly only -- no model invention of story content, prompts, or graph truth.

## Field contract
None for LLM output. Leaves are assembled from upstream authored nodes and patches.

## Fail conditions
- Treating package_agent as an LLM authoring lens
- Inventing media/image/sound/video/comic_page content in a model response
- Patching or minting story namespaces from this seat

## A worked answer — `package_agent`

No LLM worked JSON. Assembler output is produced by `package.media.assemble`, not by model emit.