"""Operations — named skill bundles run by a mechanical operation runner.

Operations receive an OperationContext containing pre-fetched
ContextSnapshots, call skills (and optionally evaluators) in a fixed or
chunk-iterated sequence, and request one or more atomic manifest commits
from the orchestrator. Operations do not call other operations (v1).
"""

from __future__ import annotations

OPERATIONS: list[str] = []
