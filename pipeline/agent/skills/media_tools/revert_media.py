"""revert_media skill — swap the current head with rev_0 from the stack.

Spec-correct "swap pointer" semantics (see persistence/media_revisions
pop_revision_to_head). Two reverts return to the original state. rev_1
and rev_2 are not disturbed.

No network calls, no LLM. Pure filesystem op.
"""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from persistence.media_revisions import pop_revision_to_head, revision_paths
from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.revert_media")


class RevertMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    steps_back: int = Field(default=1, ge=1, le=3)


class RevertMediaResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    head_rel_path: str
    revisions_remaining: int
    reverted: bool


def run_revert_media(
    *,
    inp: RevertMediaInput,
    project_dir: Path,
) -> RevertMediaResult:
    head_rel = inp.media_ref.rel_path
    reverted_any = False
    for _ in range(inp.steps_back):
        result_path = pop_revision_to_head(project_dir, head_rel)
        if result_path is None:
            break
        reverted_any = True
    remaining = len(revision_paths(project_dir, head_rel))
    return RevertMediaResult(
        media_ref=inp.media_ref,
        head_rel_path=head_rel,
        revisions_remaining=remaining,
        reverted=reverted_any,
    )
