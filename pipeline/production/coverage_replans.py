"""Explicit optional-reference authorizations before any media lane exists."""

from __future__ import annotations

from copy import deepcopy
from uuid import UUID

from pipeline.directing.coverage_capacity import coverage_capacity, coverage_constraints
from pipeline.production.board import digest
from pipeline.production.runs import ProductionRunError, canonical

TABLE = "morpheuswire_coverage_replans"
FORMAT = "ms.coverage_replan_authorization/v1"
CHANGE = "ordered_optional_eligible_variant_narrowing_only"


def optional_references_can_fit(evidence: dict) -> bool:
    """Keep every required image and the same predecessor/output/retake slots."""
    return all(
        row["repair_observation_images"]
        - len(row["catalog_artifacts"])
        + len(row["required_catalog_artifacts"])
        <= row["maximum_images"]
        for row in evidence["frames"]
    )


class CoverageReplans:
    def __init__(self, runs):
        self.runs = runs
        self.client = runs.client

    async def availability(self, *, project_id: str, user_id: str, row: dict) -> dict:
        """Advisory read only; the transaction rechecks every guard atomically."""
        coverage, evidence, ancestor = await self.evidence(
            project_id=project_id, user_id=user_id, row=row
        )
        if not evidence["blocked"]:
            return {
                "available": False,
                "pre_media": True,
                "reason": "The coverage fits the current image count.",
            }
        plan = (
            await self.runs.budget.snapshot(
                project_id=project_id, user_id=user_id, run_id=row["run_id"]
            )
        )["plan"]
        attempts = await self.client.select_rows(
            "morpheuswire_production_attempts",
            filters={"run_id": "eq." + row["run_id"]},
        )
        if any(
            item["category"] != "agent" or not item["target_id"].endswith(":owner")
            for item in attempts
        ):
            return {
                "available": False,
                "pre_media": False,
                "reason": "Coverage reference changes are available only before media starts.",
            }
        for table in (
            "morpheuswire_production_frame_lanes",
            "morpheuswire_production_clip_lanes",
        ):
            if await self.client.select_rows(
                table, filters={"run_id": "eq." + row["run_id"]}, columns="run_id"
            ):
                return {
                    "available": False,
                    "pre_media": False,
                    "reason": "Coverage reference changes are available only before media starts.",
                }
        if not optional_references_can_fit(evidence):
            return {
                "available": False,
                "pre_media": True,
                "reason": "Required references and retake evidence exceed the current limit. Optional-reference changes cannot resolve this bound.",
            }
        if (
            ancestor
            and not row["context"]["refs"].get("coverage")
            and not any(
                item["revision_stamp"] == row["context"]["revision_stamp"]
                and item["status"] in {"complete", "canceled"}
                for item in attempts
            )
        ):
            return {
                "available": False,
                "pre_media": True,
                "reason": "Coverage changes are authorized. Approve preparation separately.",
            }
        used = sum(
            item["purpose"] == "semantic_replan" and item["status"] != "canceled"
            for item in attempts
        )
        if plan["repair_hold_micro_usd"] <= 0 or used >= plan["semantic_replan_cap"]:
            return {
                "available": False,
                "pre_media": True,
                "reason": "The authorized coverage replan allowance is exhausted.",
            }
        jobs = await self.client.select_rows(
            "morpheuswire_pipeline_jobs",
            filters={
                "project_id": "eq." + project_id,
                "status": "in.(queued,running,cancel_requested)",
                "limit": "1",
            },
            columns="id",
        )
        if jobs:
            return {
                "available": False,
                "pre_media": True,
                "reason": "Wait for current production work to finish before changing coverage.",
            }
        unsettled = {
            item["id"]
            for item in attempts
            if item["status"] not in {"complete", "canceled"}
        }
        if unsettled:
            replacements = await self.client.select_rows(
                "morpheuswire_reasoning_replacements",
                filters={"run_id": "eq." + row["run_id"]},
            )
            if unsettled - {item["original_attempt_id"] for item in replacements}:
                return {
                    "available": False,
                    "pre_media": True,
                    "reason": "The current owner request must finish or be reconciled first.",
                }
        return {
            "available": True,
            "pre_media": True,
            "purpose": "semantic_replan",
            "automatic_dispatch": False,
            "allowed_change": CHANGE,
            "coverage_reference": row["context"]["refs"].get("coverage")
            or ancestor["previous_coverage_reference"],
            "coverage_sha256": digest(coverage),
            "capacity": evidence,
        }

    async def for_context(
        self, *, project_id: str, user_id: str, context: dict
    ) -> dict | None:
        reference = context["refs"].get("coverage_replan")
        if reference is None:
            if context.get("authorized_revision_stamp") not in (
                None,
                context["revision_stamp"],
            ):
                raise ProductionRunError(
                    "Changed coverage consent requires exact durable replan authorization"
                )
            return None
        proof = await self.runs._json(project_id, user_id, reference, "manifest")
        identity = str(UUID(proof["authorization_id"]))
        rows = await self.client.select_rows(
            TABLE,
            filters={
                "authorization_id": "eq." + identity,
                "run_id": "eq." + context["run_id"],
                "owner_user_id": "eq." + user_id,
                "limit": "1",
            },
        )
        if (
            len(rows) != 1
            or rows[0]["authorization_manifest"] != proof
            or rows[0]["authorization_reference"] != reference
            or rows[0]["project_id"] != project_id
            or proof.get("format") != FORMAT
            or proof.get("run_id") != context["run_id"]
            or proof.get("project_id") != project_id
            or proof.get("owner_user_id") != user_id
            or proof.get("purpose") != "semantic_replan"
            or proof.get("allowed_change") != CHANGE
            or proof.get("automatic_dispatch") is not False
            or (
                context["revision_stamp"]
                | {"board_revision": proof["revision_stamp"]["board_revision"]}
            )
            != proof["revision_stamp"]
            or context.get("authorized_revision_stamp")
            != proof["authorized_revision_stamp"]
        ):
            raise ProductionRunError(
                "Coverage replan differs from its exact durable owner authorization"
            )
        return proof

    async def evidence(
        self, *, project_id: str, user_id: str, row: dict
    ) -> tuple[dict, dict, dict | None]:
        context, refs = row["context"], row["context"]["refs"]
        ancestor = await self.for_context(
            project_id=project_id, user_id=user_id, context=context
        )
        reference = refs.get("coverage") or (ancestor or {}).get(
            "previous_coverage_reference"
        )
        if not reference or not all(
            refs.get(key)
            for key in (
                "catalog",
                "looks",
                "executor_config",
                "authoring_authorization",
            )
        ):
            raise ProductionRunError(
                "Coverage changes require complete approved source, catalog, look and owner context"
            )
        coverage = await self.runs._json(
            project_id, user_id, reference, "intent", "CoveragePlan"
        )
        catalog = await self.runs._json(
            project_id, user_id, refs["catalog"], "catalog", "EntityCatalog"
        )
        config = await self.runs._json(
            project_id, user_id, refs["executor_config"], "manifest"
        )
        plan = (
            await self.runs.budget.snapshot(
                project_id=project_id, user_id=user_id, run_id=row["run_id"]
            )
        )["plan"]
        evidence = coverage_capacity(
            coverage,
            catalog,
            coverage_constraints(
                config=config,
                executor_reference=refs["executor_config"],
                catalog=catalog,
                catalog_reference=refs["catalog"],
                plan=plan,
            ),
        )
        if digest(coverage) != reference["sha256"]:
            raise ProductionRunError(
                "Coverage changes require the exact canonical source-owner artifact"
            )
        return coverage, evidence, ancestor

    async def authorize(
        self,
        *,
        project_id: str,
        user_id: str,
        run_id: str,
        authorization_id: str,
        expected_version: int,
        reason: str,
    ) -> dict:
        user_id, run_id, authorization_id = (
            str(UUID(user_id)),
            str(UUID(run_id)),
            str(UUID(authorization_id)),
        )
        reason = reason.strip()
        if not 1 <= len(reason) <= 8000:
            raise ProductionRunError(
                "Give the exact requested optional-reference changes"
            )
        row = await self.runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
        prior = await self.client.select_rows(
            TABLE, filters={"authorization_id": "eq." + authorization_id, "limit": "1"}
        )
        if prior:
            record = prior[0]
            proof = record["authorization_manifest"]
            if (
                record["run_id"] != run_id
                or record["owner_user_id"] != user_id
                or record["project_id"] != project_id
                or proof["reason"] != reason
                or proof["context_version"] != expected_version
            ):
                raise ProductionRunError(
                    "Coverage replan identity was already used for another request"
                )
            coverage = await self.runs._json(
                project_id,
                user_id,
                record["previous_coverage_reference"],
                "intent",
                "CoveragePlan",
            )
            context, proof_ref, context_ref = (
                record["context"],
                record["authorization_reference"],
                record["context_reference"],
            )
            # Restore exact stored manifests instead of minting another request.
            if (
                await self.runs._json(project_id, user_id, proof_ref, "manifest")
                != proof
                or await self.runs._json(project_id, user_id, context_ref, "manifest")
                != context
            ):
                raise ProductionRunError(
                    "Coverage replan cloud history differs from its durable authorization"
                )
        else:
            if row["version"] != expected_version:
                raise ProductionRunError(
                    "Production context changed; refresh before requesting coverage changes"
                )
            coverage, evidence, ancestor = await self.evidence(
                project_id=project_id, user_id=user_id, row=row
            )
            if not evidence["blocked"]:
                raise ProductionRunError(
                    "Coverage fits the current observer count; this narrow repair is unavailable"
                )
            if not optional_references_can_fit(evidence):
                raise ProductionRunError(
                    "Required references and retake evidence exceed the current limit; optional-reference changes cannot resolve it"
                )
            old = row["context"]
            stamp = {
                **old["revision_stamp"],
                "coverage_revision": "coverage-replan-" + authorization_id,
            }
            original_stamp = (ancestor or {}).get(
                "authorized_revision_stamp", old["revision_stamp"]
            )
            previous_ref = (
                old["refs"].get("coverage") or ancestor["previous_coverage_reference"]
            )
            proof = {
                "format": FORMAT,
                "authorization_id": authorization_id,
                "run_id": run_id,
                "project_id": project_id,
                "owner_user_id": user_id,
                "context_version": expected_version,
                "previous_context_reference": row["context_reference"],
                "previous_coverage_reference": previous_ref,
                "previous_revision_stamp": old["revision_stamp"],
                "revision_stamp": stamp,
                "authorized_revision_stamp": original_stamp,
                "parent_revision": coverage["coverage_revision"],
                "purpose": "semantic_replan",
                "allowed_change": CHANGE,
                "automatic_dispatch": False,
                "reason": reason,
                "capacity_evidence": evidence,
                "previous_authorization_reference": old["refs"].get("coverage_replan"),
            }
            proof_ref = (
                await self.runs.cloud.put(
                    project_id=project_id,
                    user_id=user_id,
                    role="manifest",
                    media_type="application/json",
                    content=canonical(proof),
                    source_request_id=authorization_id,
                )
            ).reference()
            context = deepcopy(old)
            context.update(
                revision_stamp=stamp,
                authorized_revision_stamp=original_stamp,
                prerequisites=["coverage"],
            )
            context["refs"].pop("coverage", None)
            context["refs"]["coverage_replan"] = proof_ref
            context_ref = (
                await self.runs.cloud.put(
                    project_id=project_id,
                    user_id=user_id,
                    role="manifest",
                    media_type="application/json",
                    content=canonical(context),
                    source_request_id=authorization_id,
                )
            ).reference()
        return await self.client.rpc(
            "morpheuswire_authorize_coverage_replan",
            {
                "p_project_id": project_id,
                "p_owner_user_id": user_id,
                "p_run_id": run_id,
                "p_expected_version": expected_version,
                "p_authorization_canonical": canonical(proof).decode(),
                "p_authorization_reference": proof_ref,
                "p_previous_coverage_canonical": canonical(coverage).decode(),
                "p_context_canonical": canonical(context).decode(),
                "p_context_reference": context_ref,
            },
        )
