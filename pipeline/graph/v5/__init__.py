"""Canonical v5 narrative graph.

V5 is the first direct, typed graph used by the transactional Studio pipeline.
Generated media remains outside the authored graph and is linked by artifact ID.
"""

from pipeline.graph.v5.models import *  # noqa: F403
from pipeline.graph.v5.adapters import v3_to_v5
