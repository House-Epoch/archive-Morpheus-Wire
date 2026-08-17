"""Agent prompt assembly facade with the layered Video-v2 patch contract.

The generic v1.5 prompt assembler lives in :mod:`storyatom.agents.roles_generic`.
Layered Video agents are the one patch family whose target is a canonical
``video_`` opener rather than a picture node, so this facade installs that
explicit structural mandate before exposing the established public prompt API.

This is instruction shaping only. It does not repair or reinterpret agent
output: the agents author the complete values and the runner either accepts
those values as structurally valid or reports/refuses them.
"""
from __future__ import annotations

from . import roles_generic as _core

# The historical generic module contains one obsolete name in __all__ that was
# never actually defined. Re-export only real bindings instead of making a
# wildcard import turn that old bookkeeping bug into an import-time failure.
__all__ = [name for name in _core.__all__ if hasattr(_core, name)]
for _name in __all__:
    globals()[_name] = getattr(_core, _name)

_LAYERED_VIDEO_PATCHERS = frozenset(
    {"clip_planner_agent", "video_acting_agent", "video_motion_agent"}
)
_ORIGINAL_PATCH_TARGET_PREFIXES = _core._patch_target_prefixes
_ORIGINAL_PATCH_MANDATE = _core._patch_mandate
_ORIGINAL_NAMESPACE_CLAUSE = _core._namespace_clause


def _patch_target_prefixes(spec):
    """Return existing patch targets except layered Video targets ``video_``."""
    if spec.name in _LAYERED_VIDEO_PATCHERS:
        return ("video_",)
    return _ORIGINAL_PATCH_TARGET_PREFIXES(spec)


def _layered_video_patch_mandate(spec) -> str:
    fields = ", ".join(f"`{name}`" for name in spec.patch_fields) or "your own field"
    field = spec.patch_fields[0] if spec.patch_fields else "<your_field>"
    return f"""# OUTPUT — layered Video v2 patch shape

You mint nothing. You patch **exactly one existing `video_` node**: the canonical
opener for the complete container, which is `video_{{first approved picture cid}}`.
Do not patch a `frame_`, `panel_`, scene/page/cut container, or a later sibling
`video_` leaf.

Return one JSON object and nothing else:

```json
{{
  "{_core.PATCHES_KEY}": [
    {{
      "{_core.CID_KEY}": "video_{{first approved picture cid}}",
      "field": "{field}",
      "value": {{ "...": "the complete authored object required by your role prompt" }}
    }}
  ],
  "{_core.HAS_MORE_KEY}": false
}}
```

{_core._VERBATIM}

`cid` and `field` are required. `field` is one of {fields} and nothing else.
There is one patch for this layer, on the canonical opener, because the complete
container is one scene-wide directing decision. The exact keys and values inside
`value` are the authored contract in your role prompt and its example output
shape. Write them yourself. Nothing downstream fills a missing key, moves a
line, invents motion, renumbers a clip, or changes an authored value.

The next Video layer reads this same opener. A structurally invalid response is
reported and **none of this layer's patch is written**; it is never repaired into
a plausible answer.

`{_core.HAS_MORE_KEY}` is a JSON boolean. `false` says you finished this one
container-wide layer. `true` records that you did not finish; no second call is
made.
"""


def _patch_mandate(spec) -> str:
    if spec.name in _LAYERED_VIDEO_PATCHERS:
        return _layered_video_patch_mandate(spec)
    return _ORIGINAL_PATCH_MANDATE(spec)


def _namespace_clause(agent: str) -> str:
    spec = _core.AGENTS.get(agent)
    if spec is not None and spec.name in _LAYERED_VIDEO_PATCHERS:
        fields = ", ".join(f"`{name}`" for name in spec.patch_fields)
        return (
            f"You mint nothing and you have no namespace. You patch {fields} exactly "
            "once on the canonical opening `video_` leaf for this complete container, "
            "and no frame/panel, container, sibling `video_` leaf, field, or node. "
            "Your authored value is high-confidence output: later code validates and "
            "serializes it but never repairs it."
        )
    return _ORIGINAL_NAMESPACE_CLAUSE(agent)


# PromptSet/output_mandate/role_anchor were defined in the generic module and
# look up these helpers in that module's globals at call time. Install the
# Video-v2 structural specialization there so every production caller gets one
# coherent mandate without forking the generic prompt implementation.
_core._patch_target_prefixes = _patch_target_prefixes
_core._patch_mandate = _patch_mandate
_core._namespace_clause = _namespace_clause

# Focused tests/review tooling intentionally exercise the private structural
# helpers through the public facade.
PATCHES_KEY = _core.PATCHES_KEY
CID_KEY = _core.CID_KEY
HAS_MORE_KEY = _core.HAS_MORE_KEY
