"""Story Atom — greenfield agent pipeline sandbox."""

__version__ = "0.1.0"

# Keep the exported canonical protocol synchronized with the executable roster
# during the v1.5 -> authored-handoff migration. This is static metadata only;
# no story content is inspected or changed here.
from storyatom.protocol_alignment import apply as _apply_protocol_alignment

_apply_protocol_alignment()
del _apply_protocol_alignment
