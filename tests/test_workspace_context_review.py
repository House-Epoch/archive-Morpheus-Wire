from __future__ import annotations

import json
from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_context_review as workspace_context_review


def test_workspace_api_reexports_context_review_helpers() -> None:
    assert workspace_api._context_review_field is workspace_context_review._context_review_field
    assert workspace_api._context_review_entity_image is workspace_context_review._context_review_entity_image
    assert workspace_api.write_context_review_from_graph is workspace_context_review.write_context_review_from_graph
