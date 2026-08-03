"""Story Atom v1.2 deterministic contracts and pipeline services."""

SCHEMA_VERSION = "1.2"
PRODUCER_VERSION = "storyatom-v1.2"

from storyatom.v12.findings import ContractError, Finding, PackageRejected

__all__ = [
    "SCHEMA_VERSION",
    "PRODUCER_VERSION",
    "ContractError",
    "Finding",
    "PackageRejected",
]
