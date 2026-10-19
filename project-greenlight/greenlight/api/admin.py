"""
Admin API router for Project Greenlight.

Provides admin-only endpoints for user management, pipeline monitoring,
request logging, cost tracking, and admin whitelist management.
All endpoints use the admin client (service role) to bypass RLS.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from greenlight.core.auth import get_current_user, UserContext
from greenlight.core.admin_auth import require_admin, require_super_admin
from greenlight.core.supabase_client import get_admin_client

logger = logging.getLogger(__name__)

router = APIRouter()


# ─── Request/Response Models ─────────────────────────────────────────────────


class AddAdminRequest(BaseModel):
    email: str
    role: str = "admin"  # 'admin' or 'super_admin'


class AddWhitelistRequest(BaseModel):
    emails: list[str]
    note: str = ""


# ─── Admin Check (no 403, used by frontend) ──────────────────────────────────


@router.get("/check")
async def check_admin_status(user: UserContext = Depends(get_current_user)):
    """Check if current user is an admin. Returns status without 403."""
    client = get_admin_client()
    result = (
        client.table("admin_users")
        .select("id, role")
        .eq("user_id", user.user_id)
        .maybe_single()
        .execute()
    )
    if result.data:
        return {"is_admin": True, "role": result.data["role"]}
    return {"is_admin": False, "role": ""}


# ─── Dashboard Overview ──────────────────────────────────────────────────────


@router.get("/dashboard")
async def get_dashboard(admin: UserContext = Depends(require_admin)):
    """Get aggregate dashboard statistics."""
    client = get_admin_client()

    # Total users
    try:
        users_response = client.auth.admin.list_users()
        # list_users returns a list of users directly
        if isinstance(users_response, list):
            total_users = len(users_response)
        elif hasattr(users_response, 'users'):
            total_users = len(users_response.users)
        else:
            total_users = 0
    except Exception as e:
        logger.warning(f"Failed to list users: {e}")
        total_users = 0

    # Total projects
    projects_result = (
        client.table("projects")
        .select("id", count="exact")
        .execute()
    )
    total_projects = projects_result.count or 0

    # Active pipeline runs
    active_result = (
        client.table("pipeline_runs")
        .select("id", count="exact")
        .in_("status", ["initializing", "running"])
        .execute()
    )
    active_pipelines = active_result.count or 0

    # Recent pipeline runs (last 10)
    recent_runs = (
        client.table("pipeline_runs")
        .select("id, project_id, pipeline_type, status, progress, started_at, completed_at, error")
        .order("started_at", desc=True)
        .limit(10)
        .execute()
    ).data or []

    # Enrich recent runs with project names
    project_ids = list(set(r["project_id"] for r in recent_runs if r.get("project_id")))
    project_names = {}
    if project_ids:
        projects_data = (
            client.table("projects")
            .select("id, name")
            .in_("id", project_ids)
            .execute()
        ).data or []
        project_names = {p["id"]: p["name"] for p in projects_data}

    for run in recent_runs:
        run["project_name"] = project_names.get(run.get("project_id"), "Unknown")

    # Cost totals (last 30 days)
    thirty_days_ago = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    cost_result = (
        client.table("cost_tracking")
        .select("total_estimated_cost_usd")
        .gte("created_at", thirty_days_ago)
        .execute()
    ).data or []
    total_cost_30d = sum(float(r.get("total_estimated_cost_usd", 0)) for r in cost_result)

    # Request count today
    today_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).isoformat()
    requests_today_result = (
        client.table("request_logs")
        .select("id", count="exact")
        .gte("created_at", today_start)
        .execute()
    )
    requests_today = requests_today_result.count or 0

    # Error count today (4xx + 5xx)
    errors_today_result = (
        client.table("request_logs")
        .select("id", count="exact")
        .gte("created_at", today_start)
        .gte("status_code", 400)
        .execute()
    )
    errors_today = errors_today_result.count or 0

    return {
        "total_users": total_users,
        "total_projects": total_projects,
        "active_pipelines": active_pipelines,
        "recent_runs": recent_runs,
        "total_cost_30d": round(total_cost_30d, 4),
        "requests_today": requests_today,
        "errors_today": errors_today,
    }


# ─── Users ────────────────────────────────────────────────────────────────────


@router.get("/users")
async def list_users(
    admin: UserContext = Depends(require_admin),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    search: str = Query("", description="Search by email prefix"),
):
    """List all users with project and pipeline run counts."""
    client = get_admin_client()

    # Get all auth users
    try:
        users_response = client.auth.admin.list_users()
        if isinstance(users_response, list):
            all_users = users_response
        elif hasattr(users_response, 'users'):
            all_users = users_response.users
        else:
            all_users = []
    except Exception as e:
        logger.warning(f"Failed to list users: {e}")
        all_users = []

    # Filter by search
    if search:
        search_lower = search.lower()
        all_users = [u for u in all_users if search_lower in (getattr(u, 'email', '') or '').lower()]

    total = len(all_users)

    # Paginate
    start = (page - 1) * per_page
    end = start + per_page
    page_users = all_users[start:end]

    # Get project counts per user
    user_ids = [getattr(u, 'id', str(u)) for u in page_users]

    project_counts = {}
    pipeline_counts = {}

    if user_ids:
        # Project counts
        for uid in user_ids:
            p_result = (
                client.table("projects")
                .select("id", count="exact")
                .eq("user_id", uid)
                .execute()
            )
            project_counts[uid] = p_result.count or 0

        # Pipeline run counts (via projects)
        for uid in user_ids:
            pr_result = (
                client.table("pipeline_runs")
                .select("id, projects!inner(user_id)", count="exact")
                .eq("projects.user_id", uid)
                .execute()
            )
            pipeline_counts[uid] = pr_result.count or 0

    users_data = []
    for u in page_users:
        uid = getattr(u, 'id', str(u))
        users_data.append({
            "id": uid,
            "email": getattr(u, 'email', ''),
            "created_at": getattr(u, 'created_at', ''),
            "last_sign_in_at": getattr(u, 'last_sign_in_at', ''),
            "project_count": project_counts.get(uid, 0),
            "pipeline_run_count": pipeline_counts.get(uid, 0),
        })

    return {
        "users": users_data,
        "total": total,
        "page": page,
        "per_page": per_page,
    }


@router.get("/users/{user_id}")
async def get_user_detail(
    user_id: str,
    admin: UserContext = Depends(require_admin),
):
    """Get detailed user info with projects and pipeline runs."""
    client = get_admin_client()

    # Get user info
    try:
        user_response = client.auth.admin.get_user_by_id(user_id)
        user_info = user_response.user if hasattr(user_response, 'user') else user_response
    except Exception:
        raise HTTPException(status_code=404, detail="User not found")

    # Get user's projects
    projects = (
        client.table("projects")
        .select("id, name, style, genre, created_at, last_modified")
        .eq("user_id", user_id)
        .order("last_modified", desc=True)
        .execute()
    ).data or []

    # Get user's pipeline runs (via project join)
    project_ids = [p["id"] for p in projects]
    pipeline_runs = []
    if project_ids:
        pipeline_runs = (
            client.table("pipeline_runs")
            .select("id, project_id, pipeline_type, status, progress, started_at, completed_at, error")
            .in_("project_id", project_ids)
            .order("started_at", desc=True)
            .limit(50)
            .execute()
        ).data or []

    # Get user's cost totals
    cost_result = (
        client.table("cost_tracking")
        .select("total_estimated_cost_usd, llm_calls, image_generations")
        .eq("user_id", user_id)
        .execute()
    ).data or []

    total_cost = sum(float(r.get("total_estimated_cost_usd", 0)) for r in cost_result)
    total_llm_calls = sum(r.get("llm_calls", 0) for r in cost_result)
    total_images = sum(r.get("image_generations", 0) for r in cost_result)

    return {
        "user": {
            "id": getattr(user_info, 'id', user_id),
            "email": getattr(user_info, 'email', ''),
            "created_at": getattr(user_info, 'created_at', ''),
            "last_sign_in_at": getattr(user_info, 'last_sign_in_at', ''),
        },
        "projects": projects,
        "pipeline_runs": pipeline_runs,
        "cost_summary": {
            "total_cost": round(total_cost, 4),
            "total_llm_calls": total_llm_calls,
            "total_image_generations": total_images,
        },
    }


# ─── Pipeline Runs ───────────────────────────────────────────────────────────


@router.get("/pipeline-runs")
async def list_pipeline_runs(
    admin: UserContext = Depends(require_admin),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    status_filter: Optional[str] = Query(None, alias="status"),
    pipeline_type: Optional[str] = Query(None),
    user_id: Optional[str] = Query(None),
):
    """List all pipeline runs with filtering and pagination."""
    client = get_admin_client()

    query = (
        client.table("pipeline_runs")
        .select("id, project_id, pipeline_type, status, progress, message, started_at, completed_at, error", count="exact")
    )

    if status_filter:
        query = query.eq("status", status_filter)
    if pipeline_type:
        query = query.eq("pipeline_type", pipeline_type)

    # Filter by user_id through projects
    if user_id:
        user_projects = (
            client.table("projects")
            .select("id")
            .eq("user_id", user_id)
            .execute()
        ).data or []
        project_ids = [p["id"] for p in user_projects]
        if project_ids:
            query = query.in_("project_id", project_ids)
        else:
            return {"runs": [], "total": 0, "page": page, "per_page": per_page}

    offset = (page - 1) * per_page
    result = query.order("started_at", desc=True).range(offset, offset + per_page - 1).execute()

    runs = result.data or []

    # Enrich with project names and user emails
    project_ids = list(set(r["project_id"] for r in runs if r.get("project_id")))
    project_map = {}
    if project_ids:
        projects_data = (
            client.table("projects")
            .select("id, name, user_id")
            .in_("id", project_ids)
            .execute()
        ).data or []
        project_map = {p["id"]: p for p in projects_data}

    # Get user emails for the user_ids in projects
    user_ids_set = set(p.get("user_id", "") for p in project_map.values())
    user_emails = {}
    for uid in user_ids_set:
        if uid:
            try:
                u = client.auth.admin.get_user_by_id(uid)
                user_info = u.user if hasattr(u, 'user') else u
                user_emails[uid] = getattr(user_info, 'email', '')
            except Exception:
                user_emails[uid] = ""

    for run in runs:
        proj = project_map.get(run.get("project_id"), {})
        run["project_name"] = proj.get("name", "Unknown")
        run["user_email"] = user_emails.get(proj.get("user_id", ""), "")

    return {
        "runs": runs,
        "total": result.count or 0,
        "page": page,
        "per_page": per_page,
    }


@router.get("/pipeline-runs/{run_id}")
async def get_pipeline_run_detail(
    run_id: str,
    admin: UserContext = Depends(require_admin),
):
    """Get detailed pipeline run with full logs, stages, and cost."""
    client = get_admin_client()

    run = (
        client.table("pipeline_runs")
        .select("*")
        .eq("id", run_id)
        .maybe_single()
        .execute()
    )

    if not run.data:
        raise HTTPException(status_code=404, detail="Pipeline run not found")

    run_data = run.data

    # Get cost data
    cost = (
        client.table("cost_tracking")
        .select("*")
        .eq("pipeline_run_id", run_id)
        .maybe_single()
        .execute()
    ).data

    # Get project info
    project = (
        client.table("projects")
        .select("id, name, user_id")
        .eq("id", run_data["project_id"])
        .maybe_single()
        .execute()
    ).data

    user_email = ""
    if project and project.get("user_id"):
        try:
            u = client.auth.admin.get_user_by_id(project["user_id"])
            user_info = u.user if hasattr(u, 'user') else u
            user_email = getattr(user_info, 'email', '')
        except Exception:
            pass

    run_data["project_name"] = project.get("name", "Unknown") if project else "Unknown"
    run_data["user_email"] = user_email
    run_data["cost"] = cost

    return run_data


# ─── Request Logs ─────────────────────────────────────────────────────────────


@router.get("/request-logs")
async def list_request_logs(
    admin: UserContext = Depends(require_admin),
    page: int = Query(1, ge=1),
    per_page: int = Query(100, ge=1, le=500),
    method: Optional[str] = Query(None),
    status_code: Optional[int] = Query(None),
    path_filter: Optional[str] = Query(None, alias="path"),
    user_id: Optional[str] = Query(None),
):
    """List API request logs with filtering and pagination."""
    client = get_admin_client()

    query = (
        client.table("request_logs")
        .select("*", count="exact")
    )

    if method:
        query = query.eq("method", method.upper())
    if status_code:
        # Filter by status code range (e.g., 400 = all 4xx)
        if status_code < 100:
            query = query.gte("status_code", status_code * 100).lt("status_code", (status_code + 1) * 100)
        else:
            query = query.eq("status_code", status_code)
    if path_filter:
        query = query.ilike("path", f"%{path_filter}%")
    if user_id:
        query = query.eq("user_id", user_id)

    offset = (page - 1) * per_page
    result = query.order("created_at", desc=True).range(offset, offset + per_page - 1).execute()

    return {
        "logs": result.data or [],
        "total": result.count or 0,
        "page": page,
        "per_page": per_page,
    }


# ─── Cost Tracking ────────────────────────────────────────────────────────────


def _get_period_start(period: str) -> str:
    """Get ISO timestamp for the start of a period."""
    now = datetime.now(timezone.utc)
    if period == "24h":
        start = now - timedelta(hours=24)
    elif period == "7d":
        start = now - timedelta(days=7)
    elif period == "30d":
        start = now - timedelta(days=30)
    else:  # 'all'
        start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    return start.isoformat()


@router.get("/costs/summary")
async def get_cost_summary(
    admin: UserContext = Depends(require_admin),
    period: str = Query("30d", pattern="^(24h|7d|30d|all)$"),
):
    """Get aggregated cost summary for a time period."""
    client = get_admin_client()
    period_start = _get_period_start(period)

    records = (
        client.table("cost_tracking")
        .select("*")
        .gte("created_at", period_start)
        .execute()
    ).data or []

    total_cost = sum(float(r.get("total_estimated_cost_usd", 0)) for r in records)
    llm_cost = sum(float(r.get("llm_estimated_cost_usd", 0)) for r in records)
    image_cost = sum(float(r.get("image_estimated_cost_usd", 0)) for r in records)
    total_llm_calls = sum(r.get("llm_calls", 0) for r in records)
    total_tokens_in = sum(r.get("llm_tokens_in", 0) for r in records)
    total_tokens_out = sum(r.get("llm_tokens_out", 0) for r in records)
    total_images = sum(r.get("image_generations", 0) for r in records)

    # Group by provider
    by_provider = {}
    for r in records:
        prov = r.get("llm_provider") or r.get("image_provider") or "unknown"
        if prov not in by_provider:
            by_provider[prov] = {"cost": 0, "calls": 0}
        by_provider[prov]["cost"] += float(r.get("total_estimated_cost_usd", 0))
        by_provider[prov]["calls"] += r.get("llm_calls", 0) + r.get("image_generations", 0)

    return {
        "period": period,
        "total_cost": round(total_cost, 4),
        "llm_cost": round(llm_cost, 4),
        "image_cost": round(image_cost, 4),
        "total_llm_calls": total_llm_calls,
        "total_tokens_in": total_tokens_in,
        "total_tokens_out": total_tokens_out,
        "total_image_generations": total_images,
        "by_provider": {k: {"cost": round(v["cost"], 4), "calls": v["calls"]} for k, v in by_provider.items()},
        "record_count": len(records),
    }


@router.get("/costs/by-user")
async def get_costs_by_user(
    admin: UserContext = Depends(require_admin),
    period: str = Query("30d", pattern="^(24h|7d|30d|all)$"),
):
    """Get cost breakdown by user."""
    client = get_admin_client()
    period_start = _get_period_start(period)

    records = (
        client.table("cost_tracking")
        .select("user_id, total_estimated_cost_usd, llm_calls, image_generations")
        .gte("created_at", period_start)
        .execute()
    ).data or []

    # Aggregate by user
    by_user = {}
    for r in records:
        uid = r.get("user_id") or "unknown"
        if uid not in by_user:
            by_user[uid] = {"cost": 0, "llm_calls": 0, "image_generations": 0}
        by_user[uid]["cost"] += float(r.get("total_estimated_cost_usd", 0))
        by_user[uid]["llm_calls"] += r.get("llm_calls", 0)
        by_user[uid]["image_generations"] += r.get("image_generations", 0)

    # Get emails for user_ids
    user_costs = []
    for uid, data in sorted(by_user.items(), key=lambda x: x[1]["cost"], reverse=True):
        email = ""
        if uid != "unknown":
            try:
                u = client.auth.admin.get_user_by_id(uid)
                user_info = u.user if hasattr(u, 'user') else u
                email = getattr(user_info, 'email', '')
            except Exception:
                pass
        user_costs.append({
            "user_id": uid,
            "email": email,
            "total_cost": round(data["cost"], 4),
            "llm_calls": data["llm_calls"],
            "image_generations": data["image_generations"],
        })

    return {"period": period, "by_user": user_costs}


@router.get("/costs/by-pipeline")
async def get_costs_by_pipeline(
    admin: UserContext = Depends(require_admin),
    period: str = Query("30d", pattern="^(24h|7d|30d|all)$"),
):
    """Get cost breakdown by pipeline type."""
    client = get_admin_client()
    period_start = _get_period_start(period)

    records = (
        client.table("cost_tracking")
        .select("pipeline_type, total_estimated_cost_usd, llm_calls, image_generations, llm_tokens_in, llm_tokens_out")
        .gte("created_at", period_start)
        .execute()
    ).data or []

    by_type = {}
    for r in records:
        pt = r.get("pipeline_type", "unknown")
        if pt not in by_type:
            by_type[pt] = {"cost": 0, "llm_calls": 0, "image_generations": 0, "tokens_in": 0, "tokens_out": 0, "runs": 0}
        by_type[pt]["cost"] += float(r.get("total_estimated_cost_usd", 0))
        by_type[pt]["llm_calls"] += r.get("llm_calls", 0)
        by_type[pt]["image_generations"] += r.get("image_generations", 0)
        by_type[pt]["tokens_in"] += r.get("llm_tokens_in", 0)
        by_type[pt]["tokens_out"] += r.get("llm_tokens_out", 0)
        by_type[pt]["runs"] += 1

    pipeline_costs = []
    for pt, data in sorted(by_type.items(), key=lambda x: x[1]["cost"], reverse=True):
        pipeline_costs.append({
            "pipeline_type": pt,
            "total_cost": round(data["cost"], 4),
            "runs": data["runs"],
            "llm_calls": data["llm_calls"],
            "image_generations": data["image_generations"],
            "tokens_in": data["tokens_in"],
            "tokens_out": data["tokens_out"],
        })

    return {"period": period, "by_pipeline": pipeline_costs}


# ─── Admin Management ─────────────────────────────────────────────────────────


@router.get("/admins")
async def list_admins(admin: UserContext = Depends(require_super_admin)):
    """List all admin users."""
    client = get_admin_client()

    admins = (
        client.table("admin_users")
        .select("*")
        .order("created_at", desc=False)
        .execute()
    ).data or []

    return {"admins": admins}


@router.post("/admins")
async def add_admin(
    request: AddAdminRequest,
    admin: UserContext = Depends(require_super_admin),
):
    """Add a new admin by email. Requires super_admin role."""
    client = get_admin_client()

    if request.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=400, detail="Role must be 'admin' or 'super_admin'")

    # Find user by email in auth.users
    try:
        users_response = client.auth.admin.list_users()
        if isinstance(users_response, list):
            all_users = users_response
        elif hasattr(users_response, 'users'):
            all_users = users_response.users
        else:
            all_users = []
    except Exception as e:
        logger.error("Failed to list users: %s", e)
        raise HTTPException(status_code=500, detail="Failed to list users")

    target_user = None
    for u in all_users:
        if getattr(u, 'email', '') == request.email:
            target_user = u
            break

    if not target_user:
        raise HTTPException(
            status_code=404,
            detail=f"User with email '{request.email}' not found. They must sign up first.",
        )

    target_id = getattr(target_user, 'id', str(target_user))

    # Check if already admin
    existing = (
        client.table("admin_users")
        .select("id")
        .eq("user_id", target_id)
        .maybe_single()
        .execute()
    )
    if existing.data:
        raise HTTPException(status_code=409, detail="User is already an admin")

    # Insert
    result = (
        client.table("admin_users")
        .insert({
            "user_id": target_id,
            "email": request.email,
            "role": request.role,
            "added_by": admin.user_id,
        })
        .execute()
    )

    return {"success": True, "admin": result.data[0] if result.data else None}


@router.delete("/admins/{admin_id}")
async def remove_admin(
    admin_id: str,
    admin: UserContext = Depends(require_super_admin),
):
    """Remove an admin. Cannot remove yourself."""
    client = get_admin_client()

    # Get the admin record
    record = (
        client.table("admin_users")
        .select("id, user_id, email")
        .eq("id", admin_id)
        .maybe_single()
        .execute()
    )

    if not record.data:
        raise HTTPException(status_code=404, detail="Admin not found")

    if record.data["user_id"] == admin.user_id:
        raise HTTPException(status_code=400, detail="Cannot remove yourself as admin")

    client.table("admin_users").delete().eq("id", admin_id).execute()

    return {"success": True, "removed_email": record.data["email"]}


# ─── Email Whitelist Management ──────────────────────────────────────────────


@router.get("/whitelist")
async def list_whitelist(admin: UserContext = Depends(require_admin)):
    """List all approved emails in the whitelist."""
    client = get_admin_client()

    result = (
        client.table("approved_emails")
        .select("*")
        .order("created_at", desc=False)
        .execute()
    )

    return {"emails": result.data or []}


@router.post("/whitelist")
async def add_to_whitelist(
    request: AddWhitelistRequest,
    admin: UserContext = Depends(require_admin),
):
    """Add one or more emails to the approved whitelist."""
    client = get_admin_client()

    if not request.emails:
        raise HTTPException(status_code=400, detail="At least one email is required")

    added = []
    skipped = []

    for email_raw in request.emails:
        email = email_raw.strip().lower()
        if not email:
            continue

        try:
            result = (
                client.table("approved_emails")
                .upsert(
                    {
                        "email": email,
                        "added_by": admin.user_id,
                        "note": request.note,
                    },
                    on_conflict="email",
                )
                .execute()
            )
            if result.data:
                added.append(email)
        except Exception:
            skipped.append(email)

    return {"success": True, "added": added, "skipped": skipped}


@router.delete("/whitelist/{entry_id}")
async def remove_from_whitelist(
    entry_id: str,
    admin: UserContext = Depends(require_admin),
):
    """Remove an email from the approved whitelist."""
    client = get_admin_client()

    # Verify the entry exists
    record = (
        client.table("approved_emails")
        .select("id, email")
        .eq("id", entry_id)
        .maybe_single()
        .execute()
    )

    if not record.data:
        raise HTTPException(status_code=404, detail="Whitelist entry not found")

    client.table("approved_emails").delete().eq("id", entry_id).execute()

    return {"success": True, "removed_email": record.data["email"]}
