from __future__ import annotations

from dataclasses import dataclass

from persistence.alpha import Alpha, BetaSignups, ContactRequests, Whitelist
from persistence.assets import Assets
from persistence.client import SupabaseClient, SupabaseSettings
from persistence.graph_snapshots import GraphSnapshots
from persistence.grants import Grants
from persistence.pipeline_events import PipelineEvents
from persistence.pipeline_jobs import PipelineJobs
from persistence.pipeline_reports import PipelineReports
from persistence.projects import Projects
from persistence.teams import Teams
from persistence.usage import Usage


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
    "SupabaseSettings",
    "Teams",
    "Usage",
    "Whitelist",
    "bundle_from_client",
]
