"""Business-layer persistence seam for the admin project-debug routes.

Route modules depend on these narrow factories rather than importing the
persistence layer directly. Keeping the adapter outside ``web.admin_console``
also preserves the repository's route-module boundary rule.
"""

from __future__ import annotations

from typing import Any


def get_project_asset_store() -> Any | None:
    from persistence import get_assets_persistence

    return get_assets_persistence(None)


def get_project_report_store() -> Any | None:
    from persistence import get_pipeline_reports_persistence

    return get_pipeline_reports_persistence()


__all__ = ["get_project_asset_store", "get_project_report_store"]
