from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from persistence.alpha import Alpha, BetaSignups, ContactRequests, Whitelist
from persistence.assets import Assets
from persistence.client import SupabaseClient, SupabaseSettings
from persistence.graph_snapshots import GraphSnapshots
from persistence.grants import Grants
from persistence.pipeline_events import PipelineEvents
from persistence.pipeline_jobs import PipelineJobs
from persistence.pipeline_reports import PipelineReports
from persistence.projects import Projects
from persistence.runtime import SupabasePersistence
from persistence.runtime import get_persistence_client as _get_runtime_persistence_client
from persistence.teams import Teams
from persistence.usage import Usage
from persistence.economy import Economy


@dataclass(frozen=True, slots=True)
class PersistenceBundle:
    """Typed domain view over one configured Supabase persistence client."""

    client: SupabaseClient
    projects: Projects
    graph_snapshots: GraphSnapshots
    pipeline_jobs: PipelineJobs
    pipeline_events: PipelineEvents
    pipeline_reports: PipelineReports
    grants: Grants
    teams: Teams
    usage: Usage
    economy: Economy
    assets: Assets
    whitelist: Whitelist
    contact_requests: ContactRequests
    beta_signups: BetaSignups
    alpha: Alpha

    @classmethod
    def from_client(cls, client: SupabaseClient) -> "PersistenceBundle":
        return cls(
            client=client,
            projects=_as_domain(client, Projects, "projects"),
            graph_snapshots=_as_domain(client, GraphSnapshots, "graph_snapshots"),
            pipeline_jobs=_as_domain(client, PipelineJobs, "pipeline_jobs"),
            pipeline_events=_as_domain(client, PipelineEvents, "pipeline_events"),
            pipeline_reports=_as_domain(client, PipelineReports, "pipeline_reports"),
            grants=_as_domain(client, Grants, "grants"),
            teams=_as_domain(client, Teams, "teams"),
            usage=_as_domain(client, Usage, "usage"),
            economy=_as_domain(client, Economy, "economy"),
            assets=_as_domain(client, Assets, "assets"),
            whitelist=_as_domain(client, Whitelist, "whitelist"),
            contact_requests=_as_domain(client, ContactRequests, "contact_requests"),
            beta_signups=_as_domain(client, BetaSignups, "beta_signups"),
            alpha=_as_domain(client, Alpha, "alpha"),
        )


def _as_domain(client: SupabaseClient, domain: type, name: str):
    if not isinstance(client, domain):
        raise TypeError(f"persistence client does not provide {name} domain")
    return client


def bundle_from_client(client: SupabaseClient) -> PersistenceBundle:
    return PersistenceBundle.from_client(client)


def get_persistence_client(http_client: Any | None = None) -> Alpha | None:
    return _get_runtime_persistence_client(http_client)


def get_persistence_bundle(http_client: Any | None = None) -> PersistenceBundle | None:
    client = get_persistence_client(http_client)
    if client is None:
        return None
    return PersistenceBundle.from_client(client)


def _get_domain(attr: str, http_client: Any | None = None):
    bundle = get_persistence_bundle(http_client)
    if bundle is None:
        return None
    return getattr(bundle, attr)


def get_projects_persistence(http_client: Any | None = None) -> Projects | None:
    return _get_domain("projects", http_client)


def get_graph_snapshots_persistence(http_client: Any | None = None) -> GraphSnapshots | None:
    return _get_domain("graph_snapshots", http_client)


def get_pipeline_jobs_persistence(http_client: Any | None = None) -> PipelineJobs | None:
    return _get_domain("pipeline_jobs", http_client)


def get_pipeline_events_persistence(http_client: Any | None = None) -> PipelineEvents | None:
    return _get_domain("pipeline_events", http_client)


def get_pipeline_reports_persistence(http_client: Any | None = None) -> PipelineReports | None:
    return _get_domain("pipeline_reports", http_client)


def get_grants_persistence(http_client: Any | None = None) -> Grants | None:
    return _get_domain("grants", http_client)


def get_teams_persistence(http_client: Any | None = None) -> Teams | None:
    return _get_domain("teams", http_client)


def get_usage_persistence(http_client: Any | None = None) -> Usage | None:
    return _get_domain("usage", http_client)


def get_assets_persistence(http_client: Any | None = None) -> Assets | None:
    return _get_domain("assets", http_client)


def get_whitelist_persistence(http_client: Any | None = None) -> Whitelist | None:
    return _get_domain("whitelist", http_client)


def get_contact_requests_persistence(http_client: Any | None = None) -> ContactRequests | None:
    return _get_domain("contact_requests", http_client)


def get_beta_signups_persistence(http_client: Any | None = None) -> BetaSignups | None:
    return _get_domain("beta_signups", http_client)


def get_economy_persistence(http_client: Any | None = None) -> Economy | None:
    return _get_domain("economy", http_client)


def get_alpha_persistence(http_client: Any | None = None) -> Alpha | None:
    return _get_domain("alpha", http_client)


__all__ = [
    "Alpha",
    "Assets",
    "BetaSignups",
    "ContactRequests",
    "GraphSnapshots",
    "Grants",
    "PersistenceBundle",
    "PipelineEvents",
    "PipelineJobs",
    "PipelineReports",
    "Projects",
    "SupabaseClient",
    "SupabasePersistence",
    "SupabaseSettings",
    "Teams",
    "Economy",
    "Usage",
    "Whitelist",
    "bundle_from_client",
    "get_economy_persistence",
    "get_alpha_persistence",
    "get_assets_persistence",
    "get_beta_signups_persistence",
    "get_contact_requests_persistence",
    "get_graph_snapshots_persistence",
    "get_grants_persistence",
    "get_persistence_bundle",
    "get_persistence_client",
    "get_pipeline_events_persistence",
    "get_pipeline_jobs_persistence",
    "get_pipeline_reports_persistence",
    "get_projects_persistence",
    "get_teams_persistence",
    "get_usage_persistence",
    "get_whitelist_persistence",
]
