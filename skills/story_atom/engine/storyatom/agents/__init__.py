"""One call, and the two segments that say what it is for.

`AgentBase` used to be re-exported from here, and it was the v1 shape: one class
that built its own prompt, called a provider, judged the answer, repaired it and
wrote it down. v1.5 splits those apart — `context.assembly` builds the payload,
`llm.client` makes the call, `agents.roles` supplies segments 7 and 8, and
`agents.runner` writes down what came back without reading it.

Nothing is re-exported. The two modules are imported by name so that a reader
following `call_agent` lands in the file that sends the call rather than in a
package header, and so that importing `storyatom.agents.roles` does not drag a
provider client in behind it.
"""

from __future__ import annotations

__all__: list[str] = []
