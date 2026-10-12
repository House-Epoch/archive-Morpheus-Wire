"""The v1.5 store — contract §2. SQLite is the source of truth.

`db` writes and reads, `query` asks the questions worth asking, `refs`
joins the two fields whose id space did not exist when they were written, `stale`
flags what a change reached, and `projection` renders the document map. Nothing
in any of them corrects an id, coerces a shape, fills a default or drops an item:
the store holds what the agent said and the queries report where it does not line
up. See `db.py`'s docstring for the three behaviours that carry the module.
"""

from storyatom.store.db import (
    ANY_SCOPE,
    BODY_FIELD,
    AmbiguousScopeError,
    Edge,
    LockedFieldError,
    Node,
    Patch,
    Scope,
    Store,
)
from storyatom.store.projection import project_all, project_node
from storyatom.store.query import (
    EXTENT_PREFIXES,
    POSSIBLY_WRONG,
    STALE,
    UNAFFECTED,
    Dangling,
    Impact,
    OrphanParent,
    blast_radius,
    dangling,
    gated_namespace_rows,
    gated_namespaces,
    orphan_parents,
    owner_slugs,
    registry,
    unclaimed_rows,
)
from storyatom.store.refs import (
    REFERENCE_FIELDS,
    Reference,
    reference_targets,
    resolve_references,
)
from storyatom.store.stale import mark_stale

__all__ = [
    "ANY_SCOPE",
    "BODY_FIELD",
    "EXTENT_PREFIXES",
    "REFERENCE_FIELDS",
    "POSSIBLY_WRONG",
    "STALE",
    "UNAFFECTED",
    "AmbiguousScopeError",
    "Dangling",
    "Edge",
    "Impact",
    "LockedFieldError",
    "Node",
    "OrphanParent",
    "Patch",
    "Reference",
    "Scope",
    "Store",
    "blast_radius",
    "dangling",
    "gated_namespace_rows",
    "gated_namespaces",
    "mark_stale",
    "orphan_parents",
    "owner_slugs",
    "project_all",
    "project_node",
    "reference_targets",
    "registry",
    "resolve_references",
    "unclaimed_rows",
]
