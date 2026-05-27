#!/usr/bin/env python3
"""Legacy pipeline runner module — re-export shim.

The pipeline lifecycle code moved to ``pipeline.orchestrator`` per B.2
slice 20 of ``docs/B2_LEGACY_RUNNER_DRAIN_PLAN.md``. This module exists
to keep the import path ``pipeline.legacy_runner`` working for:
- Workers spawning subprocess pipelines via ``import pipeline.legacy_runner``
- Tests that monkey-patch ``sys.modules['pipeline.legacy_runner']``
- Any other external tooling that references the historical name

All real work lives in ``pipeline.orchestrator``. Slice 21 of the
cleanup plan will remove this shim once we have visibility into
external import sites.
"""

from __future__ import annotations

from pipeline.orchestrator import *  # noqa: F401,F403
from pipeline.orchestrator import (  # noqa: F401
    main,
    parse_args,
    print_summary,
    save_phase_report,
    collect_files_in,
    print_file_summary,
    list_dir_files,
    live_log,
    start_server,
    wait_for_server,
    PROJECT_DIR,
    PROJECTS_DIR,
    PROMPTS_DIR,
    SKILLS_DIR,
    APP_DIR,
    MANIFEST_PATH,
    LOGS_DIR,
    PIPELINE_LOGS_DIR,
    PIPELINE_RUN_ID,
    LIVE_MODE,
    SKELETON_ONLY_MODE,
    REBUILD_GRAPH,
    PHASE_NAMES,
    DEFAULT_MODEL,
    PHASE_1_OUTLINE_MODEL,
    PHASE_1_MANIFEST_MODEL,
    PHASE_1_HEALER_MODEL,
    # Underscore-prefixed names not re-exported by `from … import *` —
    # forwarded explicitly for tests / external tooling that reach them.
    _build_transcript_dialogue_extension_plan,
    _phase_reuse_status,
    _resolve_regen_image_size,
    _shutdown_handler,
    _PIPELINE_LOGGER,
)
