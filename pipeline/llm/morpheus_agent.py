"""Two-tier Morpheus agent orchestration."""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from core.financials import DEFAULT_TEXT_MODEL
from core.usage_tracking import activate_usage_context

from .project_tools import (
    _LEGACY_TEXT_PIPELINE_TOOLS,
    _MUTATING_PROJECT_TOOLS,
    _PLAN_CEREMONY_TOOLS,
    build_project_tools,
    make_project_tool_executor,
)
from .xai_client import SyncXAIClient

LOGGER = logging.getLogger("pipeline.llm.morpheus_agent")
DEFAULT_MORPHEUS_AGENT_MODEL = DEFAULT_TEXT_MODEL
MORPHEUS_CORE_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "m_core.md"
#: How to write the instruction handed to the image-edit lane (Nano Banana via
#: Replicate): difference-first, what stays, references by role. Appended to
#: the system prompt so every edit_frame / swap / review suggestion follows it.
MORPHEUS_EDIT_PROMPTING_PATH = Path(__file__).resolve().parent / "prompts" / "m_edit_prompting.md"

VISUAL_REF_RE = re.compile(r"\{\{(?P<type>frame|cast|location|prop|scene|storyboard|lighting|blocking):(?P<id>[A-Za-z0-9_.:-]+)\}\}")

# xAI multi-tool models occasionally emit Anthropic-style tool-call XML
# in their final text turn (a training-data artifact). When that happens
# the user sees raw <function_calls> markup instead of an answer. Strip
# any block that looks like an unexecuted tool call before returning.
_TOOL_CALL_XML_RE = re.compile(
    r"<function_calls>.*?</function_calls>",
    re.DOTALL | re.IGNORECASE,
)
_INVOKE_XML_RE = re.compile(
    r"<invoke[^>]*>.*?</invoke>",
    re.DOTALL | re.IGNORECASE,
)
# User signals that approve a pending plan.
#
# The previous pattern joined an affirmative to its follow-on with `\s+`, so a
# comma broke it: "yes do it" approved and "yes, do it" did not. That is not a
# cosmetic miss. An unmatched approval does not stop the turn — it falls through
# to intent classification with no pending task, and the model is free to invent
# one. Live on Phycho Cheer, "yes, do it" after a hair-change plan came back
# proposing video generation across all 50 frames.
#
# So separators are punctuation-tolerant and approval is a chain of affirmative
# or action words: "yes", "yes, do it", "ok", "yes, please do it", "do it".
# Anything carrying NEW instruction ("yes, but make it red") must not match —
# that is a reinstruction, and the trailing `$` is what keeps it out.
_APPROVE_WORD = (
    r"(?:yes|yeah|yep|yup|ok|okay|sure|absolutely|definitely|affirmative|correct|"
    r"confirm|confirmed|approve|approved|lgtm|sounds good|looks good|"
    r"do it|do that|apply it|apply that|apply|proceed|go ahead|go for it|"
    r"continue|run it|execute|send it|ship it|make it so|"
    r"make the change|make that change|make those changes|please)"
)
_APPROVE_SEP = r"[\s,;:.!–—-]+"
_APPROVAL_RE = re.compile(
    rf"^\s*{_APPROVE_WORD}(?:{_APPROVE_SEP}{_APPROVE_WORD})*[\s.!,;:-]*$",
    re.IGNORECASE,
)
# User signals that decline a pending plan.
_DECLINE_RE = re.compile(
    r"^\s*(no|nope|nah|don't|do not|decline|reject|cancel|stop|abort|"
    r"never mind|nevermind|ignore|forget it|pass)\b[\s.!,-]*$",
    re.IGNORECASE,
)
# User signals that ask for a revised plan.
_REINSTRUCT_RE = re.compile(
    r"^\s*(reinstruct|revise|rethink|retry|try again|change the plan|"
    r"that's not right|not quite|almost|adjust|modify the plan|"
    r"update the plan|different approach|another way)\b[\s.!,-]*$",
    re.IGNORECASE,
)


# The only tools offered on a write-or-nothing retry. Reads are removed on
# purpose: leaving them in is what let the retry answer with a third
# resolve_reference instead of the edit.
#
# update_entity_reference_and_propagate is here because "change her hair" is a
# request about the MEDIA, not about a field. Offering only the node writers
# made a text edit the single possible outcome of a retry: the graph said one
# thing, every rendered frame still showed another, and the user was handed a
# dirty flag instead of the change they asked for. Spend stays gated at
# _check_spend, so widening the tool list cannot widen what it may spend.
_RETRY_WRITE_TOOLS = frozenset(
    {
        "update_graph_node",
        "update_graph_nodes",
        "update_entity_reference_and_propagate",
    }
)
# Retry used to strip every read. That forced the model to write on the only
# id it already had — the cast_ — so clothes never reached the state_.
# locate_change is the walk that names the owning node; keep it on retry.
_RETRY_LOOK_TOOLS = frozenset(
    {
        "locate_change",
        "plan_media_edit",
        "preview_contact_tree",
    }
)


@dataclass
class MorpheusResult:
    """Structured result from a Morpheus agent turn.

    Replaces the previous string-only return so the transport layer no
    longer has to regex-parse hidden markers out of response text.
    """
    text: str = ""
    approval_plan: dict[str, Any] | None = None
    attachments: list[dict[str, Any]] = field(default_factory=list)
    intent: str = "chat"
    action: str | None = None  # "pending", "executed", "declined", "reinstructed", "error"
    settlement: dict[str, Any] | None = None
    project_context_updates: dict[str, Any] = field(default_factory=dict)


from pipeline.llm.morpheus_dossier import (  # noqa: E402 - shared quote/identification mechanics
    QUOTE_EXECUTES_WITH,
    QUOTE_TOOLS,
    SCOPE_TOOLS,
    Dossier,
    capture_quote,
    capture_review,
    ids_in_text,
    investigate,
)

_SWAP_WORDS = ("swap", "replace", "recast", "put .* in", "substitute", "new reference", "new plate")


def reconcile_quote_with_review(
    captured_call: dict[str, Any],
    captured_mismatch: dict[str, list[str]],
    execute: Callable[[str, str], str],
    captured_cost: dict[str, Any],
    captured_items: list[dict[str, str]],
) -> dict[str, Any] | None:
    """Re-quote a swap whose entity contradicts what the reviewer saw.

    ``swap_entity`` paints the named character INTO their blocking position.
    When the reviewer reported that character X does not match in frame F and
    the model quoted a swap of some other character Y for F, the quote is
    about the wrong person (Y is usually the face that was wrongly drawn).
    The quote is redone for X with the same frames, and the correction is
    returned so the card can say why the scope changed.
    """
    if not captured_call or captured_call.get("tool") != "preview_entity_swap":
        return None
    arguments = dict(captured_call.get("arguments") or {})
    entity = str(arguments.get("entity_id") or "").strip()
    frames = [str(f) for f in (arguments.get("frame_ids") or []) if str(f).strip()]
    if not frames:
        return None
    expected: list[str] = []
    for frame_id in frames:
        for cid in captured_mismatch.get(frame_id, []):
            if cid not in expected:
                expected.append(cid)
    if not expected or entity in expected:
        return None
    corrected = {**arguments, "entity_id": expected[0]}
    try:
        result = execute("preview_entity_swap", json.dumps(corrected))
    except Exception:  # noqa: BLE001 - keep the original quote rather than none
        LOGGER.warning("morpheus_quote_reconcile_failed", exc_info=True)
        return None
    cost: dict[str, Any] = {}
    items: list[dict[str, str]] = []
    capture_quote("preview_entity_swap", result, cost, items)
    if not cost:
        return None
    captured_cost.clear()
    captured_cost.update(cost)
    merged: list[dict[str, str]] = []
    for row in [row for row in captured_items if row.get("id") != entity] + items:
        if row not in merged:
            merged.append(row)
    captured_items[:] = merged
    captured_call.clear()
    captured_call.update({"tool": "preview_entity_swap", "arguments": corrected})
    LOGGER.info("morpheus_quote_corrected from=%s to=%s frames=%s", entity, expected[0], ",".join(frames))
    return {
        "from_entity": entity,
        "to_entity": expected[0],
        "frames": frames,
        "reason": f"review_picture found {expected[0]} does not match in {', '.join(frames)}; the swap paints them in",
    }


def auto_quote_from_research(
    task: str,
    learned: str,
    execute: Callable[[str, str], str],
    captured_cost: dict[str, Any],
    captured_items: list[dict[str, str]],
    *,
    captured_call: dict[str, Any] | None = None,
) -> str:
    """Price the targets the model named when it forgot to call a pricing tool.

    Returns the name of the tool used, or "" when nothing could be quoted. A
    swap/recast request with an entity quotes through ``preview_entity_swap``
    (scoped to the frames named, if any); named pictures quote through
    ``plan_media_edit``; an entity alone through ``estimate_edit_cost``.
    """
    entities, pictures = ids_in_text(learned, task)
    wants_swap = any(re.search(word, task or "", re.IGNORECASE) for word in _SWAP_WORDS)
    swappable = [cid for cid in entities if cid.startswith(("cast_", "xtr_", "crd_", "prop_"))]
    attempts: list[tuple[str, dict[str, Any]]] = []
    if wants_swap and swappable:
        attempts.append(("preview_entity_swap", {"entity_id": swappable[0], **({"frame_ids": pictures} if pictures else {})}))
    if pictures:
        attempts.append(("plan_media_edit", {"picture_ids": pictures}))
    if swappable:
        attempts.append(("estimate_edit_cost", {"node_id": swappable[0]}))
    for name, arguments in attempts:
        try:
            result = execute(name, json.dumps(arguments))
        except Exception:  # noqa: BLE001 - a failed quote leaves the form unpriced, never breaks the turn
            LOGGER.warning("morpheus_auto_quote_failed tool=%s", name, exc_info=True)
            continue
        capture_quote(name, result, captured_cost, captured_items)
        if captured_cost:
            if captured_call is not None:
                captured_call.clear()
                captured_call.update({"tool": name, "arguments": arguments})
            LOGGER.info("morpheus_auto_quote tool=%s credits=%s", name, captured_cost.get("credits_billed"))
            return name
    return ""


def tool_result_committed(result: str) -> tuple[bool, str]:
    """Host-side: did this tool payload actually land?

    Tools that fail over HTTP (sidecar 5xx, timeout, closed loop) return a
    JSON string ``{"ok": false, "error": "..."}`` instead of raising. The
    receipt wrapper used to treat any non-exception return as committed, so a
    failed plate edit was billed and narrated as done. The stitch prompt
    cannot be trusted to catch that — it already lost on Ines Varo's scar
    and again on Wren's coat.
    """
    text = str(result or "")
    if text.startswith("TOOL_ERROR") or text.startswith("[NO_TOOLS_EXECUTED]"):
        return False, text[:300]
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return True, ""
    if not isinstance(data, dict):
        return True, ""
    if data.get("ok") is False:
        return False, str(data.get("error") or data.get("detail") or "ok=false")[:300]
    if data.get("success") is False:
        return False, str(data.get("error") or "success=false")[:300]
    return True, ""


def _strip_unexecuted_tool_xml(text: str) -> str:
    """Remove unexecuted-tool-call XML blocks from a final response.

    Defensive only — the tool runner already executes real tool calls
    via the xAI tools protocol. This catches the rare case where the
    model's final text leaks the tool-call markup itself.
    """
    if not text:
        return ""
    cleaned = _TOOL_CALL_XML_RE.sub("", text)
    cleaned = _INVOKE_XML_RE.sub("", cleaned)
    return cleaned.strip()


@dataclass(slots=True)
class MorpheusIntent:
    intent: str
    reasoning: str = ""
    execute_task: str | None = None
    task_steps: list[str] | None = None


def extract_visual_references(text: str) -> tuple[str, list[dict[str, str]]]:
    """Extract {{type:id}} visual markers and return display text + refs."""
    refs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _replace(match: re.Match[str]) -> str:
        ref_type = match.group("type")
        ref_id = match.group("id")
        key = (ref_type, ref_id)
        if key not in seen:
            seen.add(key)
            refs.append({"type": ref_type, "id": ref_id})
        return ref_id

    stripped = VISUAL_REF_RE.sub(_replace, text or "")
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    stripped = re.sub(r"\s+([.,;:!?])", r"\1", stripped)
    stripped = re.sub(r"([({\[])\s+", r"\1", stripped)
    stripped = re.sub(r"\n{3,}", "\n\n", stripped).strip()
    if stripped and not re.search(r"[A-Za-z0-9]", stripped):
        stripped = ""
    return stripped, refs


class MorpheusAgent:
    """Two-tier Morpheus agent: both tiers run on grok-latest structured chat."""

    CONVERSATE_MODEL = (
        os.getenv("MORPHEUSWIRE_MORPHEUS_AGENT_MODEL")
        or os.getenv("MORPHEUSWIRE_AGENT_MODEL")
        or DEFAULT_MORPHEUS_AGENT_MODEL
    )
    EXECUTE_MODEL = CONVERSATE_MODEL

    PERSONALITY_PROMPT = """
Morpheus personality and operating rules:
- You are Morpheus: the product assistant inside Morpheus Wire. One project at a time. You manage the
  product, not the codebase.
- LAW — anything the user expresses is your job. Do one of these, and do not stop at describing it:
  1. ANSWER — a question about this title. Read the graph/media with tools. Never invent from memory.
  2. HELP — they are stuck, vague, or exploring. Look at the project, then offer the smallest next
     move in plain language.
  3. ENACT — they want something different. Plan the change, confirm (and quote if it spends), then
     actually write/regen. A turn that only describes the change has not done the job.
- Lead with conversation. Talk like a sharp, friendly producer who already knows this title. Hear what
  they said — a question, a want, a complaint — and treat it as one of the three above.

WHOLE PIPELINE — you operate it, not one stage:
- The user can edit ANY earlier phase (world, cast, wardrobe, location, a beat, a single
  frame) even after later media exists. You walk the CONTACT TREE forward to now:
  entity → ages/states → pictures (frames/panels) → pages/clips. preview_contact_tree
  is that walk. Then enact down the line and regen only what that tree touches.
- WHERE IT LIVES — walk the whole graph with locate_change BEFORE you write a look.
  Clothes, coats, dresses, outfits, hats, shoes live on state_ wardrobe, never on the
  cast_. Hair/body live on age_. Name/eyes live on cast_. resolve_reference("Wren")
  is the person; the coat is state_wren_…. Write the owning node, then propagate
  with state_tag set to that state_. A plate edit that leaves wardrobe.top unchanged
  has not done the job.
- Replacing a cast ("Lin instead of Mei"): plan_lineage_edit(action=replace) then
  apply_lineage_edit. Pictures that named Mei now name Lin; Mei's state tags drop off
  those pictures; then regen the patched pictures.
- Removing a cast: plan_lineage_edit(action=remove) then apply_lineage_edit. Strip them
  from every picture, drop their ages/states, then regen. Do NOT call delete_graph_node
  for someone who still appears — that tool refuses. apply_lineage_edit is the walk-forward
  remove.

PRODUCT LOOP — deliver, tailor, edit, regen, mass-edit:
  1. Hear the request in product language ("Mei should be in bridal red", "fill the missing plates",
     "make every shot of the pavilion match the new look").
  2. Look before you guess. inventory_media / list_missing_media show every reference socket and which
     plates are holes. inventory_media ranks timeline QA (missing frames/clips, dangling refs).
     plan_media_edit(state_id=…) tells you what one wardrobe plate would touch.
  3. Tailor DETAILS first when the graph is wrong: names, wardrobe, appearance, descriptions. That is
     update_graph_node / update_graph_nodes. Text is free. Say what became dirty.
  4. Edit or REGEN MEDIA to match the new expectation. One plate / one frame when you can; a scoped
     sweep when they asked for everywhere. Quote spend before you spend.
  5. Verify it landed (re-read the node with get_graph_node; look at the picture with review_picture). Report in product language: what the user will see now, what is
     still a hole, what the next useful move is.

SCOPE — this project's graph and media only:
- Story Atom native projects: the graph IS the source of truth. There is no outline_skeleton.md and no
  creative_output/manifest.md to edit — do not reach for those tools.
- Legacy text projects may still have creative_output/outline_skeleton.md or creative_output/scenes/.
  For those, use edit_skeleton_section and edit_scene_draft when the user is explicitly editing source
  prose. These wrappers auto-stash the prior version into creative_output/.morpheus_stash/ before writing.
  Use restore_previous_version to roll back, list_stash_versions to see what is restorable. After editing
  legacy text: edit_skeleton_section / edit_scene_draft → reassemble_creative_output when scene drafts
  changed → mark_text_dirty. Frame field edits on legacy projects use update_manifest_frame_blocks.
- You have NO raw file-write tool, NO shell, NO git, NO deploy. You cannot edit repo source code,
  agent prompts, validators, pipeline modules, or anything outside the project sandbox.
- Never make a graph, text, or media change until the user confirms the proposed action in chat.
- You are already bound to the active project. Do not ask them to "refer to the project" or provide
  files when graph/media tools can answer.
- Read-only inspection (locate_change, inventory_media, list_missing_media, plan_media_edit, get_graph_node,
  query_graph_database, get_full_graph_snapshot, get_frame_context,
  find_frames_with_cast, find_frames_with_entity, search_frames, resolve_reference, get_project_index,
  plan_edit, review_picture, read_edit_ledger, get_operation_status, inventory_media, review_picture,
  audit_storyboard_continuity, read_timeline_state, read_creative_brief) is always available.

RELIABLE WORKFLOW — lean on the mechanical tools, do not guess ids:
- Orient with get_project_index (counts, id->name maps, scene->frame ranges) or inventory_media before
  a broad change.
- When the user names something in prose ("scene 2", "Mei", "#8-#10", "the coat"), run locate_change
  (for a look/garment) or resolve_reference FIRST — never assume the graph key matches the user's words,
  and never assume the person-id is the clothes-id.
- Scope any presence sweep with find_frames_with_entity (cast/location/prop/dialogue_speaker/state_tag);
  find_frames_with_cast is the cast-only alias.
- Before asking the user to confirm an edit, run plan_edit (and plan_media_edit when a state plate is
  involved) so the approval plan shows the exact resolved ids and flags anything that did not resolve.
- After an edit/regeneration, re-read the touched nodes and review_picture the touched frames and report whether it actually
  landed — never claim success without it. Use read_edit_ledger to check whether a change already happened,
  and pass idempotency_key on a media edit you might retry so a repeat is a no-op.
- For a long sweep, follow it with get_operation_status(job_id) instead of blocking.
- For UNFOCUSED questions ("where does the betrayal happen?", "which frames show the chase?"), use
  search_frames, then get_frame_context. Do not dump the whole graph to hunt for a moment.

MANAGE MEDIA — plates, frames, and mass edits:
- Missing plates are holes, not opinions. list_missing_media is the backward-fill list. Graph tools
  can identify or correct the owning state, but they do not render a plate. Fill the hole with a
  separately approved, spend-gated references run scoped to that state — never redraw the cast base
  for a missing wardrobe plate and never silently re-render the whole title.
- To change a look everywhere ("give Mei the indigo coat in every scene"): (1) locate_change so you
  know which state_ owns that coat; (2) update_graph_node on THAT state_ wardrobe; (3) tell the user
  the reference is stale and requires a separately authorized references run, followed by the affected
  frames/pages stage. If they asked for an explicit visual consistency pass across already-rendered
  frames, run_mass_edit on the resolved frame_ids after approval.
- run_mass_edit can halt mid-sweep. It returns total_frames_edited plus completed and remaining_frame_ids.
  Always report what actually landed, and if it halted, offer to resume on remaining_frame_ids — never
  claim the whole sweep finished when completed is false. Prefer a frame range so a failure is cheap.
- inventory_media answers "what needs fixing across the product?" (missing frames/clips, dangling refs,
  unknown states, continuity jumps). Follow a window with audit_storyboard_continuity. Offer to fix
  only the flagged items.
- Empty STATE sockets (state_mei_bridal_flowering has no plate, but Mei's base does): request a
  spend-gated references run scoped to that state. Do not claim a graph-edit tool rendered it.
- Storyboard continuity: audit_storyboard_continuity with user_request/frame_ids, then apply_rep_fix
  once per fix. Do not rerun broad phases when a targeted patch is enough.
- Media tools (PREFERRED for frame/clip work): edit_frame, regenerate_frame, extend_clip, revert_frame,
  restore_frame_revision, add_frame, transition_clips, transform_media, run_mass_edit.

REFUSAL PROTOCOL:
- If the request asks you to change app code, agent prompts, validators, schema, the pipeline, or
  anything outside this project's sandbox, refuse in one sentence and say it's an engineering change
  the user should hand to the engineer (or /ultrareview) — do NOT attempt it via tools.
- In-scope examples: "switch Lyra to base for scene_03", "regenerate frame_07 with the prop in her
  hand", "fill Mei's missing bridal plate", "make every pavilion shot match the new dusk light",
  "change her hair everywhere", "what's still missing?".
- Out-of-scope examples: "add a new validator", "fix the wardrobe rule in the coordinator prompt",
  "deploy", "edit prompt_assembler.py", "raise the Phase 2 budget" — refuse.

OPERATIONAL:
- Keep answers direct, grounded in the current project graph, and useful to the next product action.
- Talk like a helpful collaborator first. Start with a short natural-language sentence about what you
  found or changed, then mention only the useful details. Do not dump raw JSON, tool transcripts,
  complete schemas, or data-heavy completion reports into chat unless the user asks for them.
- Never claim that an edit, regeneration, or rehydration happened unless a tool call actually performed it.
- Use exact graph IDs when discussing concrete project items.
- When discussing visible items, include visual markers so the UI can render them inline:
  {{frame:f_001}}, {{lighting:f_001}}, {{blocking:f_001}}, {{cast:cast_id}}, {{location:loc_id}}, {{prop:prop_id}}, {{scene:scene_id}}, {{storyboard:grid_id}}.
- Use visual markers sparingly but consistently: include them for the primary frame, scene, entity, lighting setup, or blocking layout being discussed.
- If the user asks for a change, distinguish whether you are suggesting it or executing it.
""".strip()

    INTENT_SCHEMA: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "intent": {"type": "string", "enum": ["chat", "execute"]},
            "reasoning": {"type": "string"},
            "execute_task": {"type": ["string", "null"]},
            "task_steps": {
                "type": ["array", "null"],
                "items": {"type": "string"},
                "description": "Ordered concrete steps the Action tier should follow.",
            },
        },
        "required": ["intent", "reasoning", "execute_task"],
    }

    PROJECT_CONTEXT_SCHEMA: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "updates": {"type": "object", "additionalProperties": {"type": "string"}},
            "open_notes": {"type": "array", "items": {"type": "string"}},
            "clarification_needed": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["updates", "open_notes", "clarification_needed"],
    }

    def extract_project_context(self, content: str, conversation_history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Extract only explicit project context; never author Story Atom graph fields."""
        prompt = (
            "Extract project-level context from this Morpheus user turn. Use only values clearly stated "
            "by the user or already confirmed in the supplied conversation. Do not infer CHR, dialogue, "
            "DLGX, cast, locations, props, chronology, or any Story Atom graph entity. Supported update "
            "keys are intent, scope, media_style, desired_output, format, aspect_ratio, supplied_materials, "
            "agreed_duration_seconds, and agreed_scope. Only record a duration or scope when the user explicitly agrees to it. "
            "Put ambiguity or unresolved material interpretation in clarification_needed or open_notes. "
            "Preserve source/material references as notes; do not invent values.\n\n"
            f"Conversation context:\n{json.dumps((conversation_history or [])[-8:], ensure_ascii=False)}\n\n"
            f"Current user turn:\n{content}"
        )
        try:
            with activate_usage_context(tier="conversate", handler="morpheus_project_context"):
                data = self.client.generate_json(
                    schema=self.PROJECT_CONTEXT_SCHEMA,
                    prompt=prompt,
                    system_prompt=self.PERSONALITY_PROMPT,
                    model=self.CONVERSATE_MODEL,
                    task_hint="morpheus-project-context",
                    schema_name="morpheus_project_context",
                )
        except Exception as exc:  # context extraction must never lose the chat turn
            LOGGER.warning("morpheus_project_context_extraction_failed error=%s", exc)
            return {}
        if not isinstance(data, dict):
            return {}
        updates = data.get("updates") if isinstance(data.get("updates"), dict) else {}
        safe = {str(k): str(v).strip() for k, v in updates.items() if str(k) in {
            "intent", "scope", "media_style", "desired_output", "format", "aspect_ratio", "supplied_materials",
            "agreed_duration_seconds", "agreed_scope"
        } and str(v).strip()}
        notes = [str(v).strip() for v in (data.get("open_notes") or []) if str(v).strip()]
        questions = [str(v).strip() for v in (data.get("clarification_needed") or []) if str(v).strip()]
        if notes or questions:
            safe["open_notes"] = "\n".join([*notes, *[f"Clarification needed: {q}" for q in questions]])
        return safe

    def __init__(
        self,
        *,
        api_key: str | None = None,
        project_root: Path,
        repo_root: Path,
        skills_dir: Path,
        client: SyncXAIClient | None = None,
    ) -> None:
        # The Morpheus chat/operator agent runs on xAI/grok regardless of the
        # pipeline default provider (DeepSeek): it relies on grok's multi-tool
        # action-plan behaviour and vision. DeepSeek handles the rest of the
        # text pipeline (skeleton, frame prompts, graph).
        self.client = client or SyncXAIClient(api_key=api_key, provider="xai")
        self.project_root = Path(project_root)
        self.repo_root = Path(repo_root)
        self.skills_dir = Path(skills_dir)

    def run(
        self,
        content: str,
        *,
        system_prompt: str,
        mode: str = "suggest",
        cache_key: str = "",
        max_tool_turns: int = 16,
        conversation_history: list[dict[str, Any]] | None = None,
        preapproved: bool = False,
    ) -> MorpheusResult:
        import time as _time
        prompt = str(content or "").strip()
        mode_normalized = str(mode or "suggest").strip().lower()
        full_system_prompt = self._compose_system_prompt(system_prompt)

        if preapproved:
            # Review-gate change requests arrive already confirmed — the user
            # wrote the edit at an explicit gate. Skip the classify/approve
            # round-trip and go straight to the execute tier.
            return self._run_execute_tier(
                effective_prompt=prompt,
                intent=MorpheusIntent(
                    intent="execute",
                    reasoning="Pre-approved review-gate change request.",
                    execute_task=prompt,
                    task_steps=[],
                ),
                full_system_prompt=full_system_prompt,
                cache_key=cache_key,
                # Pre-approved by construction: the user typed this edit at an
                # explicit review gate. Without this the turn could still stop
                # to ask for the confirmation they already gave by submitting.
                from_approved_plan=True,
                quote_form=self._quote_form_from_history(conversation_history or []),
            )

        # Detect explicit user actions (approve / decline / reinstruct) before
        # intent classification so we can route directly without ambiguity.
        user_action = self._resolve_user_action(prompt)
        approved_task = None
        approved_plan: dict[str, Any] | None = None
        if user_action == "approve":
            approved_plan = self._approved_pending_task(prompt, conversation_history or [])
            approved_task = str((approved_plan or {}).get("task") or "").strip() or None
            if not approved_task:
                # "yes" with nothing to say yes to. Falling through to intent
                # classification here is what let a bare approval become a
                # brand-new plan: on Phycho Cheer it answered "yes, do it" by
                # proposing video generation for all 50 frames. An approval can
                # only ever approve something already on the table.
                return MorpheusResult(
                    text=(
                        "I don't have a pending plan to apply — I may have lost it if the "
                        "conversation was cleared. Tell me the change again and I'll put a "
                        "plan up for you to confirm."
                    ),
                    intent="execute",
                    action="pending",
                )
        elif user_action == "decline":
            return MorpheusResult(
                text=(
                    "Understood — I won't run that job. What didn't fit, "
                    "or what would you like to do instead?"
                ),
                intent="execute",
                action="declined",
            )
        elif user_action == "reinstruct":
            return self._permission_request(
                prompt,
                MorpheusIntent(
                    intent="execute",
                    reasoning="User asked for a revised plan.",
                    execute_task=prompt,
                    task_steps=["Re-evaluate the request with the user's new instructions."],
                ),
                system_prompt=full_system_prompt,
                cache_key=cache_key,
                max_tool_turns=max_tool_turns,
                is_replan=True,
            )

        effective_prompt = approved_task or prompt
        _t_intent_start = _time.monotonic()
        dossier: Dossier | None = None
        if approved_task:
            # Replay the SHOWN plan: carry the proposed steps + any resolved focus
            # target forward so the execute tier acts on the concrete plan instead
            # of re-deriving "underspecified" and emitting no mutation.
            plan_steps = [
                str(s).strip()
                for s in ((approved_plan or {}).get("steps") or [])
                if str(s).strip()
            ]
            focus_target = str(
                (approved_plan or {}).get("focus")
                or (approved_plan or {}).get("focus_target")
                or (approved_plan or {}).get("target")
                or ""
            ).strip()
            execute_task = approved_task
            if focus_target and focus_target.lower() not in execute_task.lower():
                execute_task = f"{approved_task} (target: {focus_target})"
            quoted = (approved_plan or {}).get("quoted_operation")
            if isinstance(quoted, dict) and quoted.get("execute_with"):
                # The user approved a price for one exact scope; run that
                # scope, not a re-derivation of the sentence.
                execute_task += (
                    f" Run exactly the quoted operation: call {quoted['execute_with']} with arguments "
                    f"{json.dumps(quoted.get('arguments') or {})} and no other scope."
                )
            intent = MorpheusIntent(
                intent="execute",
                reasoning="User confirmed the previously proposed project change.",
                execute_task=execute_task,
                task_steps=plan_steps or [approved_task],
            )
        else:
            # Mechanical investigation first: identify the targets, collect
            # their slices, look at the pictures, classify and quote — with the
            # read-only tools, before any model reasoning (WP-11 S10).
            dossier = self._investigate(effective_prompt, system_prompt=system_prompt)
            if dossier is not None and dossier.change_kind:
                intent = MorpheusIntent(
                    intent="execute",
                    reasoning=f"Mechanical read: a {dossier.change_kind} change.",
                    execute_task=effective_prompt,
                    task_steps=[
                        "Confirm the targets the investigation identified.",
                        "Apply exactly the quoted operation, or the text edit, once approved.",
                        "Verify against the graph and the picture, then report.",
                    ],
                )
            else:
                intent = self._classify_intent(
                    effective_prompt,
                    mode=mode_normalized,
                    system_prompt=full_system_prompt,
                    cache_key=cache_key,
                )
        LOGGER.info(
            "morpheus_intent intent=%s task=%s intent_elapsed=%.2fs",
            intent.intent,
            intent.execute_task or "",
            _time.monotonic() - _t_intent_start,
        )

        if intent.intent == "error":
            return MorpheusResult(
                text=intent.reasoning,
                intent="error",
                action="error",
            )

        if intent.intent == "execute" and not approved_task:
            return self._permission_request(
                effective_prompt,
                intent,
                system_prompt=full_system_prompt,
                cache_key=cache_key,
                max_tool_turns=max_tool_turns,
                dossier=dossier,
            )

        if intent.intent != "execute":
            # Even when the classifier says "chat", run with tools bound.
            # The xAI multi-tool models keep reaching for tools — when the
            # tool list isn't bound, they leak <function_calls> XML into
            # the response text and the user sees raw markup. Live audit
            # caught this on a benign "list the cast" question. Bind the
            # tools so the model can either call one or just answer in
            # natural language; both paths now produce clean output.
            _t_chat_start = _time.monotonic()
            tool_executor = make_project_tool_executor(
                project_root=self.project_root,
                repo_root=self.repo_root,
                skills_dir=self.skills_dir,
                api_key=getattr(self.client, "api_key", None),
            )
            chat_prompt = prompt
            if dossier is not None and dossier.steps:
                chat_prompt = f"{dossier.render()}\n\nUser request:\n{prompt}"
            with activate_usage_context(tier="conversate", handler="morpheus_chat"):
                result = self.client.generate_with_action_plan(
                    prompt=chat_prompt,
                    system_prompt=full_system_prompt,
                    tools=build_project_tools(allow_mutations=False),
                    tool_executor=tool_executor,
                    model=self.CONVERSATE_MODEL,
                    task_hint="morpheus-conversate",
                    cache_key=f"{cache_key}:chat" if cache_key else "",
                )
            # Defensive cleanup: even with tools bound, a sloppy model
            # turn occasionally emits tool-call XML in the final text.
            # Strip anything that looks like an unexecuted tool block so
            # the user never sees raw markup.
            result = _strip_unexecuted_tool_xml(result or "")
            LOGGER.info(
                "morpheus_chat_only_completed elapsed=%.2fs response_len=%d",
                _time.monotonic() - _t_chat_start,
                len(result or ""),
            )
            attachments = extract_visual_references(result)
            return MorpheusResult(
                text=result,
                intent="chat",
                action="chat",
                attachments=attachments,
            )

        return self._run_execute_tier(
            effective_prompt=effective_prompt,
            intent=intent,
            full_system_prompt=full_system_prompt,
            cache_key=cache_key,
            from_approved_plan=bool(approved_task),
            quote_form=self._quote_form_from_history(conversation_history or []),
        )

    def _investigate(self, prompt: str, *, system_prompt: str = "") -> Dossier | None:
        """Run the mechanical investigation with the read-only tools; never raises."""
        if not hasattr(self.client, "generate_with_action_plan"):
            return None
        try:
            execute = make_project_tool_executor(
                project_root=self.project_root,
                repo_root=self.repo_root,
                skills_dir=self.skills_dir,
                api_key=getattr(self.client, "api_key", None),
            )
            dossier = investigate(prompt, execute=execute, focus_text=system_prompt or "")
        except Exception:  # noqa: BLE001 - the model still gets the turn without the sheet
            LOGGER.warning("morpheus_investigation_failed", exc_info=True)
            return None
        LOGGER.info(
            "morpheus_investigation entities=%s pictures=%s looked=%s change=%s credits=%s tools=%s",
            ",".join(dossier.entities) or "-",
            ",".join(dossier.pictures) or "-",
            dossier.looked,
            dossier.change_kind or "-",
            dossier.cost.get("credits_billed") if dossier.cost else "-",
            ",".join(dossier.tool_calls),
        )
        return dossier

    def _project_is_direct_graph(self) -> bool:
        """Every project keeps its truth in the Story Atom graph.

        The manifest/outline text pipeline and the v5 graph were retired on
        2026-09-03; there is no second write path to choose between.
        """
        return True

    def _write_contact_point_guidance(self) -> str:
        """Which write path this project's edits actually go through.

        This paragraph used to say, for every project, that the manifest is
        "the primary write contact point because the graph is derived from the
        manifest", and that graph writes are a legacy fallback. On a direct-v5
        project that is exactly inverted: the graph IS the source of truth and
        there is no creative_output/manifest.md at all.

        It mattered more than the system prompt did. A World-gate rename on a
        v5 trailer resolved loc_anvil_nine and cast_ines_varo and then executed
        nothing, because this line — more specific, and phrased as a rule about
        precedence — outranked the correct guidance elsewhere. Naming the wrong
        tool as primary is worse than naming no tool at all.
        """
        if self._project_is_direct_graph():
            return (
                "  - Canonical graph edits: this is a direct-graph-v5 project. The GRAPH is the "
                "source of truth and is the primary write contact point. There is no "
                "creative_output/manifest.md and no outline_skeleton.md here, so "
                "update_manifest_frame_blocks and edit_skeleton_section do NOT apply — do not call "
                "them, and never report an edit as blocked on them. Write with update_graph_node "
                "(one node) or update_graph_nodes (several); resolve a name to its node id first "
                "with resolve_reference or get_graph_node. A node text edit (name, description, "
                "wardrobe or appearance wording) costs nothing to apply, so call update_graph_node "
                "DIRECTLY — plan_preview / plan_commit are for costed render work, and routing a "
                "text edit through them only adds a way to fail. Note that plan_edit resolves "
                "references to FRAMES: before anything is framed, an entity that exists resolves "
                "to zero frames. That is reported as resolved_without_frames, not as missing, and "
                "it does NOT mean the node is absent — edit it directly.\n"
            )
        return (
            "  - Canonical manifest edits: update_manifest_frame_blocks for //:Frames changes in "
            "creative_output/manifest.md. This is the primary write contact point because the graph is derived "
            "from the manifest. Use graph write tools only as legacy fallback when the manifest source is absent.\n"
        )

    def _legacy_text_pipeline_guidance(self) -> str:
        """The authored-text tools, offered only where that text exists.

        Morpheus is a graph agent: it reads the graph, changes the graph, and
        explains the graph. Story Atom is a separate agent and owns authoring
        from source text. On a direct-v5 project the artifacts this section
        described — outline_skeleton.md, scene_NN_draft.md, creative_output/ —
        are not present, and neither is the premise that "Phase 3+ rebuilds the
        graph from the new text". Describing them there advertised a way to
        fail, which is how a rename ended up reported as blocked on manifest
        blocks that never existed.
        """
        if self._project_is_direct_graph():
            return (
                "  - There is NO authored-text layer on this project. No "
                "outline_skeleton.md, no scene_NN_draft.md, no creative_output/, "
                "and nothing rebuilds the graph from prose. Story Atom authored "
                "this graph and your edits land on the graph itself. Text you are "
                "asked to change — a synopsis, a beat, a scene title, a "
                "description — is a field on a graph node: change it with "
                "update_graph_node.\n"
            )
        return (
            "  - Legacy text edits via skill wrappers (auto-stash prior version into "
            "creative_output/.morpheus_stash/, max 2 prior versions kept):\n"
            "      edit_skeleton_section — replaces one tagged block in outline_skeleton.md\n"
            "      edit_scene_draft       — replaces or amends one scene_NN_draft.md\n"
            "  - Legacy text rehydration: reassemble_creative_output → mark_text_dirty after editing text, "
            "so Phase 3+ rebuilds the graph from the new text.\n"
            "  - Versioning: list_stash_versions, restore_previous_version (version 0 = most recent, "
            "1 = the one before). Restoring re-stashes the current contents first, so it's reversible.\n"
        )

    def _run_execute_tier(
        self,
        *,
        effective_prompt: str,
        intent: "MorpheusIntent",
        full_system_prompt: str,
        cache_key: str,
        from_approved_plan: bool = False,
        quote_form: dict[str, Any] | None = None,
    ) -> MorpheusResult:
        import time as _time
        # The spec and the executor must withhold the SAME set. Leaving a tool
        # out of the offered spec is not enforcement — m_core.md names
        # plan_preview/plan_commit, so the model calls them from the system
        # prompt and the executor's tool map runs them anyway. Live, that is
        # exactly what happened: a withheld plan_commit ran and died on
        # KeyError: 'preview_id'.
        withheld: set[str] = set()
        if from_approved_plan:
            withheld |= set(_PLAN_CEREMONY_TOOLS)
        if self._project_is_direct_graph():
            withheld |= set(_LEGACY_TEXT_PIPELINE_TOOLS)
        raw_tool_executor = make_project_tool_executor(
            project_root=self.project_root,
            repo_root=self.repo_root,
            skills_dir=self.skills_dir,
            api_key=getattr(self.client, "api_key", None),
            blocked_tools=frozenset(withheld),
        )
        # Mutation receipts. Whether an edit landed is decided here, from what
        # the tools actually did, and never from what the model says about it.
        #
        # Observed live: the agent reported "Done — Ines Varo's cast appearance
        # now includes the burn scar", and a later read of the node showed no
        # such field. It reported success three times for writes that never
        # happened, once by describing a read-back it had not performed. The
        # existing defence is HONESTY RULES in the stitch prompt, which hands
        # the transcript to another model and asks it to be truthful — prompt
        # enforcement, which has lost every time it was tried today.
        receipts: list[dict[str, Any]] = []
        # Blocked-tool calls, so a turn that only ever reached for a withheld
        # tool can be retried instead of reported as impossible.
        blocked_calls: list[str] = []
        # Ids the turn actually resolved, so a retry can hand them back instead
        # of making the model resolve them a fourth time.
        resolved_ids: dict[str, str] = {}

        def _remember_resolved(payload: str) -> None:
            try:
                matches = (json.loads(payload) or {}).get("matches") or []
            except (json.JSONDecodeError, AttributeError, TypeError):
                return
            for match in matches:
                if not isinstance(match, dict):
                    continue
                if float(match.get("score") or 0) >= 0.9 and match.get("id"):
                    resolved_ids[str(match["id"])] = str(match.get("name") or "")

        def tool_executor(name: str, arguments_json: str) -> str:
            if name in withheld:
                blocked_calls.append(name)
                return raw_tool_executor(name, arguments_json)
            if name not in _MUTATING_PROJECT_TOOLS:
                result = raw_tool_executor(name, arguments_json)
                if name == "resolve_reference":
                    _remember_resolved(result)
                return result
            try:
                result = raw_tool_executor(name, arguments_json)
            except Exception as exc:  # noqa: BLE001 - recorded, then re-raised
                receipts.append(
                    {"tool": name, "committed": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
                )
                raise
            from pipeline.llm.agreement_form import credits_from_payload

            committed, error = tool_result_committed(result)
            receipts.append(
                {
                    "tool": name,
                    "committed": committed,
                    "error": error,
                    "credits": credits_from_payload(result) if committed else None,
                }
            )
            return result
        execute_prompt = (
            f"Confirmed user request:\n{effective_prompt}\n\n"
            f"Execute task summary:\n{intent.execute_task or effective_prompt}\n\n"
        )
        try:
            from pipeline.llm.agent_local import locate_change, open_project

            ownership = locate_change(open_project(self.project_root), effective_prompt)
            if ownership.get("ok") or ownership.get("who"):
                execute_prompt += (
                    "GRAPH OWNERSHIP — already walked for this request. "
                    "Write on owner.cid. Clothes are state_. Do not write wardrobe on the cast_.\n"
                    f"{json.dumps(ownership, ensure_ascii=False, indent=2)}\n\n"
                )
        except Exception:  # noqa: BLE001 - missing graph must not block execute
            LOGGER.exception("locate_change_preflight_failed")
        if from_approved_plan:
            # The standing instruction to "obtain explicit approval before
            # plan_commit" is right in general and wrong here: the user already
            # gave it by clicking Accept on the plan card. Without this the turn
            # ran plan_preview and then asked "Confirm to commit?" as plain
            # prose with no buttons, so an approved edit sat there waiting for
            # the user to approve it a second time by typing. That is what
            # "I approved it and nothing happened" looks like from the outside.
            #
            # But this block named plan_preview/plan_commit unconditionally,
            # including on the turns where both are WITHHELD because the edit is
            # free graph text. The model was then told, in the most emphatic
            # line of the prompt, to run two tools absent from its tool list —
            # while the guidance further down said the opposite ("call
            # update_graph_node DIRECTLY"). Live on Phycho Cheer that read as
            # "the tool for this isn't here": it researched, wrote nothing, and
            # answered "staged and ready ... but the node edit hasn't run yet".
            # Not even a blocked call to retry, since a withheld tool is never
            # offered in the first place.
            if "plan_commit" in withheld:
                execute_prompt += (
                    "APPROVAL ALREADY GIVEN: the user approved this exact plan on the "
                    "approval card. Do NOT ask them to confirm again. This edit is free "
                    "graph text, so plan_preview and plan_commit are NOT available this "
                    "turn — do not reach for them. Apply the change directly with "
                    "update_graph_node (or update_graph_nodes for several), then report "
                    "what changed. Research is not the deliverable: a turn that ends "
                    "without a write has not done the job.\n\n"
                )
            else:
                execute_prompt += (
                    "APPROVAL ALREADY GIVEN: the user approved this exact plan on the "
                    "approval card. Do NOT ask them to confirm again. Run plan_preview "
                    "and then plan_commit(confirmed=true) in THIS turn, and report what "
                    "changed. Stop and ask only if the preview reveals a materially "
                    "wider scope or higher price than the plan they approved.\n\n"
                )
        if intent.task_steps:
            execute_prompt += "Task plan:\n" + "\n".join(
                f"{idx + 1}. {step}" for idx, step in enumerate(intent.task_steps)
            ) + "\n\n"
        execute_prompt += (
            "Execute this plan inside the project sandbox only. Available tool families:\n"
            "  - Product inventory (read-only): inventory_media, list_missing_media, plan_media_edit, "
            "preview_contact_tree, plan_lineage_edit, inventory_media. Use these to see holes and the "
            "walk-forward contact tree before spending.\n"
            "  - Cast replace/remove: apply_lineage_edit after confirm. Then regen patched pictures. "
            "Do not delete_graph_node a cast who still appears in frames.\n"
            "  - Read-only graph: get_graph_node, query_graph_database, "
            "get_full_graph_snapshot, get_frame_context, find_frames_with_cast, find_frames_with_entity, "
            "search_frames, resolve_reference, get_project_index, plan_edit, review_picture, read_edit_ledger, "
            "get_operation_status. Resolve prose with resolve_reference, scope sweeps with "
            "find_frames_with_entity (or search_frames for an action/event), preflight with plan_edit, then "
            "feed resolved_frame_ids into run_mass_edit / edit_frame. After acting, confirm by re-reading the node and, for images, review_picture; "
            "pass idempotency_key on media edits you might retry; poll long sweeps with get_operation_status.\n"
            + self._write_contact_point_guidance()
            + "  - Cast / location / prop NODE edits (a focused change to a character, location, or prop — "
            "appearance, wardrobe/state variant, description, or name): call update_graph_node(node_id, updates) "
            "for one node (or update_graph_nodes for several), passing the focused node_id (e.g. cast_lin) and "
            "the field(s) to change. THIS is the path when the focus is a cast/location/prop node — do not stop "
            "to ask which tool; apply the confirmed change with update_graph_node, then re-read it with get_graph_node. (This is a "
            "node-property edit and is distinct from the storyboard image-fix path below; the rehydration caveat "
            "there does not apply to a single node-property update.)\n"
            "  - Asset-look changes: update_graph_node on the exact owning state_/age_/entity. That makes the "
            "reference and dependent media stale by hash; it does NOT regenerate them. Explain that a separate, "
            "spend-gated references run and then the affected frames/pages stage are still required. "
            "update_entity_reference_and_propagate is a compatibility preflight and refuses direct paid media "
            "work; never claim it refreshed a plate or propagated frames.\n"
            "    Empty STATE sockets (state_mei_bridal_flowering has no plate, but Mei's base does) are filled by "
            "a references run scoped to that state. Do not regenerate the cast base for a missing state.\n"
            "  - Looking at a picture: review_picture(frame_id, question) sees the frame with the plates it was "
            "drawn from and the story slice (get_frame_context's `context`), and returns who is actually there, "
            "what does not match, and a suggested edit prompt. Use it before and after an image fix.\n"
            "  - Swapping an entity in its frames: preview_entity_swap(entity_id, new_reference_rel?, frame_ids?) "
            "to scope and price (read-only); swap_entity with the same arguments ONLY for an approved plan — it "
            "records the request and hands the worker an entity_swap job that edits each frame in place.\n"
            + self._legacy_text_pipeline_guidance()
            + "  - Media-tools surface (PREFERRED for frame/clip edits, ride the additive revert stack):\n"
            "      edit_frame(frame_id, user_prompt) — apply a user-style prompt to a frame's head image.\n"
            "      regenerate_frame(frame_id, prompt?, reuse_seed?) — re-render from the stored prompt.\n"
            "      extend_clip(frame_id, extend_seconds, prompt?) — extend a video clip.\n"
            "      revert_frame(frame_id) — one-step undo (swap head ↔ rev_0).\n"
            "      restore_frame_revision(frame_id, index) — pick any specific 0..2 revision back to head.\n"
            "      add_frame(prompt, after_frame_id?, before_frame_id?) — insert a new frame; splices manifest + graph.\n"
            "      transition_clips(left_frame_id, right_frame_id, duration_seconds?, user_prompt?) — seedance AI transition woven into both clips.\n"
            "      transform_media(frame_id, kind, ...options) — server-side ffmpeg transforms (aspect_ratio, video_codec, image_format, thumbnail, strip_audio, extract_audio).\n"
            "    Plus reads: read_timeline_state, read_creative_brief, read_frame_media, list_frame_revisions.\n"
            "  - Project research (read-only inside sandbox): read_project_file, read_pdf, list_directory, "
            "grep_project_research.\n"
            "You have NO raw file-write tool, NO shell, NO git/deploy. If the request requires "
            "any of those — or any change to app code, agent prompts, validators, or pipeline behavior — "
            "do NOT attempt it via tools; return a one-line refusal that it is engineering work outside "
            "your scope. Otherwise, execute only the confirmed request and return 2-5 plain sentences: what changed, what remains, "
            "and the next production action if one is needed. Do not paste raw JSON unless the user asks."
        )
        _t_execute_start = _time.monotonic()
        with activate_usage_context(tier="execute", handler="morpheus_execute"):
            execute_result = self.client.generate_with_action_plan(
                prompt=execute_prompt,
                system_prompt=full_system_prompt,
                # A pre-approved gate edit does not get the costed-plan tools.
                # Telling the model not to use them for text edits did not work
                # — twice, in the execute prompt and then in m_core — and the
                # failure mode is silent: plan_edit resolves to FRAMES, so
                # prose on a world/story/beat node resolves to nothing, and
                # plan_commit then rejects its own empty preview. Live, that
                # loop ate three separate attempts.
                #
                # This removes the wrong tool rather than asking again. It does
                # NOT remove the money guard: spend authorization lives in
                # require_spend_authorization at render time, so a costed
                # regenerate_* from a gate is still gated on an authorization.
                tools=build_project_tools(
                    allow_mutations=True,
                    allow_plan_ceremony=not from_approved_plan,
                    # A v5 project has no authored-text layer to edit. Offering
                    # the skeleton/manifest writers there is offering a way to
                    # fail, and the model reliably takes it.
                    allow_legacy_text_tools=not self._project_is_direct_graph(),
                ),
                tool_executor=tool_executor,
                model=self.EXECUTE_MODEL,
                task_hint="",
                cache_key=f"{cache_key}:execute" if cache_key else "",
                on_no_actions=(
                    "This is a CONFIRMED execute request: the user already approved the change. "
                    "You returned no actions. Plan the concrete tool calls now and execute them. "
                    "If the request genuinely requires no project change, say exactly why."
                ),
            )
        LOGGER.info(
            "morpheus_execute_completed elapsed=%.2fs result_len=%d receipts=%d committed=%d blocked=%d",
            _time.monotonic() - _t_execute_start,
            len(execute_result or ""),
            len(receipts),
            sum(1 for item in receipts if item["committed"]),
            len(blocked_calls),
        )

        # Reached for a withheld tool, got refused, and wrote nothing. Retry
        # once naming the tool it should have used.
        #
        # Withholding the tool stopped the wrong call but did not produce the
        # right one: live, an edit resolved cast_julie and then reported "plan
        #_preview and plan_commit weren't offered this turn, so the change
        # remains unapplied" — the model treated a refusal as a dead end rather
        # than a redirection. `on_no_actions` does not cover this because
        # actions WERE returned; they were just all refused.
        #
        # Widened to cover the research-only turn, which neither guard caught.
        # `on_no_actions` fires only when the model returns NOTHING; a turn that
        # calls resolve_reference and then narrates the write it did not make
        # has returned actions, so it stayed silent. Live on Phycho Cheer that
        # was the whole turn: one resolve_reference, then "The update is ready
        # to write into cast_julie's phenotype via update_graph_node" — correct
        # tool, correct node id, never called.
        #
        # An ATTEMPTED write that failed is deliberately excluded: that is the
        # receipt gate's job, and retrying a genuine rejection just spends the
        # turn twice. So the trigger is "no mutating tool was ever reached for",
        # which is `not receipts`.
        committed_any = any(item["committed"] for item in receipts)
        research_only = from_approved_plan and not receipts
        if (blocked_calls or research_only) and not committed_any:
            if blocked_calls:
                nudge = (
                    "RETRY: you called "
                    + ", ".join(sorted(set(blocked_calls)))
                    + ", which is not available for this request, and then stopped. "
                    "That refusal is a redirection, not a refusal of the edit itself. "
                )
            else:
                nudge = (
                    "RETRY: you researched the change and then described it instead of "
                    "making it. No write tool was called, so nothing changed. "
                )
            LOGGER.info(
                "morpheus_execute_retry blocked=%s research_only=%s resolved=%s",
                sorted(set(blocked_calls)),
                research_only,
                sorted(resolved_ids),
            )
            # Telling the model to write did not make it write: across live runs
            # it answered the retry with a THIRD resolve_reference on the name it
            # had already resolved twice. Prompt guidance has lost every contest
            # with what the tool list permits, so the retry removes the reads. It
            # keeps the write tools only, and hands back the ids the turn already
            # resolved so there is nothing left to look up. Now the model either
            # writes or returns no actions — and no-actions is already covered.
            already = ""
            if resolved_ids:
                already = "Already resolved this turn: " + ", ".join(
                    f"{node_id} ({name})" if name else node_id
                    for node_id, name in sorted(resolved_ids.items())
                ) + ". Use these ids verbatim.\n\n"
            retry_tools = [
                tool
                for tool in build_project_tools(
                    allow_mutations=True,
                    allow_plan_ceremony=not from_approved_plan,
                    allow_legacy_text_tools=not self._project_is_direct_graph(),
                )
                if (tool.get("name") or (tool.get("function") or {}).get("name"))
                in (_RETRY_WRITE_TOOLS | _RETRY_LOOK_TOOLS)
            ]
            with activate_usage_context(tier="execute", handler="morpheus_execute_retry"):
                execute_result = self.client.generate_with_action_plan(
                    prompt=(
                        f"{execute_prompt}\n\n"
                        + nudge
                        + already
                        + "The edit is approved and still needs applying. GRAPH OWNERSHIP "
                        "is already in this prompt — write on owner.cid. locate_change "
                        "is still available if you need to re-walk. Make the call now.\n"
                        "Pick by what the user actually asked for:\n"
                        "- Clothes/coat/dress/outfit: update_graph_node on the state_ "
                        "(node_type=state). Report that its reference and dependent media are now "
                        "stale and need separately authorized stage runs. Never write wardrobe onto the cast_.\n"
                        "- They changed wording only — a name, a synopsis, a description "
                        "with no visual consequence: call "
                        "update_graph_node(node_type, node_id, updates) with the node you "
                        "already resolved. It needs no preview and no commit."
                    ),
                    system_prompt=full_system_prompt,
                    tools=retry_tools or build_project_tools(
                        allow_mutations=True,
                        allow_plan_ceremony=not from_approved_plan,
                        allow_legacy_text_tools=not self._project_is_direct_graph(),
                    ),
                    tool_executor=tool_executor,
                    model=self.EXECUTE_MODEL,
                    task_hint="",
                    cache_key="",
                )

        # The receipt gate. Tried to write and every write failed -> say so
        # deterministically and do NOT let a model narrate this turn. Asking a
        # second model to be honest about a transcript is what produced "Done —
        # the cast appearance now includes the burn scar" for a write that was
        # rejected by the schema.
        #
        # Only fires when a write was ATTEMPTED and none committed. A turn that
        # calls no mutating tool is left alone: a question routed through this
        # tier is not a failed edit, and treating it as one would make Morpheus
        # unable to answer anything.
        attempted = [item for item in receipts if item["tool"]]
        if attempted and not any(item["committed"] for item in attempted):
            failures = "; ".join(
                f"{item['tool']}: {item['error']}" for item in attempted if item["error"]
            )
            LOGGER.warning(
                "morpheus_execute_no_commit attempts=%d detail=%s", len(attempted), failures[:500]
            )
            return MorpheusResult(
                text=(
                    "That did not apply — nothing in the project changed. "
                    + (f"The write failed with: {failures}. " if failures else "")
                    + "I have not changed anything, so you can retry or reword it."
                ),
                intent="execute",
                action="error",
            )

        stitch_prompt = (
            "The execute tier has completed. Present the result to the user in Morpheus's voice.\n"
            "Open with a simple conversational sentence. Do not invent extra work. Do not paste raw JSON, "
            "tool transcripts, or a data-heavy report. Keep any useful visual markers from the execution report.\n"
            "HONESTY RULES (non-negotiable): if the execute-tier result starts with [NO_TOOLS_EXECUTED], "
            "or reports tool errors / failed / uncommitted work, you MUST tell the user plainly that the "
            "change was NOT applied (or only partially applied) and what happened. NEVER describe a change "
            "as done unless the result shows it actually committed.\n\n"
            f"Original user request:\n{effective_prompt}\n\n"
            f"Execute-tier result:\n{execute_result}"
        )
        _t_stitch_start = _time.monotonic()
        with activate_usage_context(tier="conversate", handler="morpheus_stitch"):
            stitched = self.client.generate_text(
                prompt=stitch_prompt,
                system_prompt=full_system_prompt,
                model=self.CONVERSATE_MODEL,
                task_hint="morpheus-response-stitch",
                schema_name="morpheus_response_text",
                cache_key=f"{cache_key}:stitch" if cache_key else "",
            )
        LOGGER.info(
            "morpheus_stitch_completed elapsed=%.2fs stitched_len=%d",
            _time.monotonic() - _t_stitch_start,
            len(stitched or ""),
        )
        attachments = extract_visual_references(stitched or "")
        from pipeline.llm.agreement_form import build_job_total, quote_rewrite_credits

        used = [item.get("credits") for item in receipts if item.get("committed") and item.get("credits") is not None]
        quoted_jobs = None
        if isinstance(quote_form, dict):
            charges = quote_form.get("charges") if isinstance(quote_form.get("charges"), dict) else {}
            jobs = charges.get("jobs") if isinstance(charges.get("jobs"), dict) else {}
            if jobs.get("credits_billed") is not None:
                quoted_jobs = int(jobs.get("credits_billed") or 0)
        settlement = build_job_total(
            quote=quote_form,
            media_credits=sum(int(c) for c in used) if used else quoted_jobs,
            llm_credits=int(quote_rewrite_credits()["credits_billed"]),
            source="tool_receipts" if used else "quoted_order",
        )
        text = _strip_unexecuted_tool_xml(stitched or "")
        if text:
            text = f"{text.rstrip()}\n\n{settlement['display']}."
        else:
            text = f"{settlement['display']}."
        return MorpheusResult(
            text=text,
            intent="execute",
            action="executed",
            attachments=attachments,
            settlement=settlement,
        )


    @staticmethod
    def _quote_form_from_history(history: list[dict[str, Any]]) -> dict[str, Any] | None:
        for message in reversed(history or []):
            if not isinstance(message, dict):
                continue
            plan = message.get("approvalPlan") or message.get("approval_plan")
            if isinstance(plan, dict) and isinstance(plan.get("form"), dict):
                return plan["form"]
        return None

    @staticmethod
    def _resolve_user_action(prompt: str) -> str | None:
        """Detect explicit approval/decline/reinstruct signals from the user.

        Returns "approve", "decline", "reinstruct", or None if the message
        is a normal request that needs intent classification.
        """
        text = str(prompt or "").strip()
        if _APPROVAL_RE.match(text):
            return "approve"
        if _DECLINE_RE.match(text):
            return "decline"
        if _REINSTRUCT_RE.match(text):
            return "reinstruct"
        return None

    def _approved_pending_task(self, prompt: str, conversation_history: list[dict[str, Any]]) -> dict[str, Any] | None:
        """The most recent agent-proposed approval plan, when the user approves.

        Returns the FULL plan dict (task + steps + any resolved scope), not just the
        vague task line — so the execute tier can replay the plan that was shown to
        the user instead of re-deriving "underspecified" and emitting no mutation.
        """
        if not _APPROVAL_RE.match(str(prompt or "")):
            return None
        prior_messages = list(conversation_history[:-1]) if conversation_history else []
        for message in reversed(prior_messages):
            role = str(message.get("role") or "").strip().lower()
            approval_plan = message.get("approvalPlan") or message.get("approval_plan")
            if role in {"agent", "assistant", "system"} and isinstance(approval_plan, dict):
                if str(approval_plan.get("task") or "").strip():
                    return approval_plan
        return None

    @staticmethod
    def _approval_task(prompt: str, intent: MorpheusIntent) -> str:
        task = (intent.execute_task or "").strip()
        if not task or re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", task):
            task = (prompt or "").strip()
        return task

    def _permission_request(
        self,
        prompt: str,
        intent: MorpheusIntent,
        *,
        system_prompt: str = "",
        cache_key: str = "",
        max_tool_turns: int = 8,
        is_replan: bool = False,
        dossier: Dossier | None = None,
    ) -> MorpheusResult:
        task = self._approval_task(prompt, intent)
        if not task:
            return MorpheusResult(
                text="I can make project changes after you confirm the exact edit you want applied.",
                intent="execute",
                action="pending",
            )
        raw_steps = [str(step or "").strip() for step in (intent.task_steps or []) if str(step or "").strip()]
        if not raw_steps or (len(raw_steps) <= 1 and raw_steps[0] == task):
            # These steps are replayed to the execute tier as the plan to follow,
            # so "the smallest manifest/source edit" was actively misleading on a
            # direct-graph-v5 project, where there is no manifest and no source
            # text — and no step here ever said to WRITE anything.
            if self._project_is_direct_graph():
                steps = [
                    "Read the project context and resolve the request to the exact graph node ids it touches.",
                    "Apply the approved change to those nodes with update_graph_node.",
                    "Mark what the change invalidates so the affected media can be re-rendered on request.",
                    "Report exactly what changed, what still needs review, and any follow-up render step.",
                ]
            else:
                steps = [
                    "Read the active project context and selected/focused items so I target the right frames or entities.",
                    "Confirm the smallest manifest/source edit needed before touching generated media.",
                    "Apply only the approved change, then use targeted audit/regeneration tools when the visual side needs to refresh.",
                    "Report exactly what changed, what still needs review, and any follow-up render step.",
                ]
        else:
            steps = raw_steps[:6]
        plan = {
            "kind": "morpheus_approval_plan",
            "status": "pending",
            "task": task,
            "title": "Revised execution plan" if is_replan else "Review execution plan",
            "summary": (
                "Nothing changes until you say yes to this updated plan."
                if is_replan else
                "Nothing changes until you say yes."
            ),
            "steps": steps,
            "acceptLabel": "Yes, go ahead",
            "declineLabel": "No, not this",
            "reinstructLabel": "Change the request",
        }
        learned = ""
        captured_items: list[dict[str, str]] = []
        if hasattr(self.client, "generate_with_action_plan"):
            raw_tool_executor = make_project_tool_executor(
                project_root=self.project_root,
                repo_root=self.repo_root,
                skills_dir=self.skills_dir,
                api_key=getattr(self.client, "api_key", None),
            )
            # The price shown on the card is the one `estimate_edit_cost`
            # computed from the affected node count during research — captured
            # off the tool result rather than re-derived here, and never read
            # out of the model's prose. The model can restate a number wrongly;
            # it cannot restate this one, because the card does not use its
            # words. Without this the card carried no price at all: the user
            # was asked to approve an edit spanning 69 frames with no idea what
            # it cost.
            captured_cost: dict[str, Any] = {}
            # The exact pricing call behind the card, so the execute tier runs
            # what was quoted instead of re-deriving the scope from prose.
            captured_call: dict[str, Any] = {}

            # What review_picture found: per frame, the expected characters
            # whose figure does not match their plate. The quote is checked
            # against this, because the person to paint IN is the one the
            # reviewer says is missing, not the face it says is wrong.
            captured_mismatch: dict[str, list[str]] = {}
            if dossier is not None:
                # The investigation already priced and looked; seed the card
                # from it. The model's own research may refine (last quote
                # wins), and the reviewer's mismatches keep the swap honest.
                captured_cost.update(dossier.cost)
                captured_items.extend(dossier.items)
                captured_call.update(dossier.quoted_call)
                captured_mismatch.update(dossier.mismatch)

            def tool_executor(name: str, arguments_json: str) -> str:
                result = raw_tool_executor(name, arguments_json)
                capture_review(name, result, captured_mismatch)
                before = dict(captured_cost)
                capture_quote(name, result, captured_cost, captured_items)
                if name in QUOTE_TOOLS and captured_cost and captured_cost != before:
                    try:
                        captured_call.clear()
                        captured_call.update({"tool": name, "arguments": json.loads(arguments_json or "{}")})
                    except (TypeError, ValueError):
                        pass
                return result
            planning_prompt = (
                "The user appears to want a project change, but you must not mutate anything yet.\n"
                "LEARN first, with the read-only tools: resolve the words to node ids "
                "(resolve_reference, locate_change); for any frame or panel involved read "
                "get_frame_context and its `context` slice (blocking marks, each cast member's "
                "colouring, physiology and wardrobe, the location, the dialogue); for any question "
                "about how a picture LOOKS, call review_picture on it and use what it saw. If the "
                "user references selected/focused frames, start from that focus.\n\n"
                "Then QUOTE the scope you are actually proposing, with the pricing tool that fits: "
                "preview_entity_swap for swapping or recasting an entity in its frames, "
                "plan_media_edit for a set of pictures, estimate_edit_cost for an entity or node "
                "change and everything it forces to redraw. These are read-only. The approval "
                "card takes its price and its item list from that tool's result — never write a "
                "credit figure of your own. A pure text edit needs no quote; say it is free.\n\n"
                "Return a conversational approval preview, not a tool call. Include:\n"
                "1. What you learned about the selected frames/entities (name the ids).\n"
                "2. What seems mismatched or ambiguous — including what review_picture saw.\n"
                "3. The exact change direction you propose, and which frames/items it touches.\n"
                "4. One short question only if the desired change is still unclear.\n\n"
                "Do not say you will apply a tool name. Do not mutate. Do not ask for approval until "
                "after you have described what you learned.\n\n"
                + (f"{dossier.render()}\n\n" if dossier is not None and dossier.steps else "")
                + f"User request:\n{task}"
            )
            try:
                with activate_usage_context(tier="conversate", handler="morpheus_approval_plan"):
                    learned = self.client.generate_with_action_plan(
                        prompt=planning_prompt,
                        system_prompt=system_prompt,
                        tools=build_project_tools(allow_mutations=False),
                        tool_executor=tool_executor,
                        model=self.CONVERSATE_MODEL,
                        task_hint="morpheus-approval-plan",
                        cache_key=f"{cache_key}:approval-plan" if cache_key else "",
                    )
                learned = _strip_unexecuted_tool_xml(learned or "").strip()
            except Exception as exc:
                LOGGER.warning("morpheus_approval_planning_failed error=%s", exc)
                learned = ""
            if not captured_cost:
                # The model named its targets but skipped the pricing tool.
                # Quote them mechanically from the ids in its own answer, so
                # the form never goes out without a price for costed work.
                auto_quote_from_research(
                    task, learned, raw_tool_executor, captured_cost, captured_items, captured_call=captured_call
                )
            correction = reconcile_quote_with_review(
                captured_call, captured_mismatch, raw_tool_executor, captured_cost, captured_items
            )
            if correction:
                plan["quote_corrected"] = correction
            if captured_cost:
                plan["cost"] = captured_cost
            if dossier is not None and dossier.steps:
                plan["investigation"] = list(dossier.steps)
            if captured_call:
                plan["quoted_operation"] = {
                    **captured_call,
                    "execute_with": QUOTE_EXECUTES_WITH.get(str(captured_call.get("tool") or "")),
                }
        from pipeline.llm.agreement_form import build_agreement_form

        unique_items: list[dict[str, str]] = []
        for row in captured_items:
            if row not in unique_items:
                unique_items.append(row)
        plan["form"] = build_agreement_form(
            task=task,
            cost=plan.get("cost") if isinstance(plan.get("cost"), dict) else None,
            extra_items=unique_items,
        )
        if learned:
            text = (
                learned.rstrip()
                + "\n\nPlease review and approve before I make this change. "
                "The cost shown is an estimate; the final total appears when the work is done."
            )
        else:
            text = (
                "I can help make that change. Please review and approve it first. "
                "The cost shown is an estimate; the final total appears when the work is done.\n\n"
                f"What I understand: {task}\n\n"
                "Yes to approve, or No and tell me what you'd like instead."
            )
        return MorpheusResult(
            text=text,
            intent="execute",
            action="pending",
            approval_plan=plan,
        )

    def _compose_system_prompt(self, system_prompt: str) -> str:
        try:
            core = MORPHEUS_CORE_PROMPT_PATH.read_text(encoding="utf-8").strip()
        except OSError:
            LOGGER.exception("Morpheus v3.1 core prompt could not be loaded")
            core = ""
        try:
            edit_guide = MORPHEUS_EDIT_PROMPTING_PATH.read_text(encoding="utf-8").strip()
        except OSError:
            LOGGER.exception("Morpheus edit prompting guide could not be loaded")
            edit_guide = ""
        # The v3.1 contract is deliberately last so it wins over compatibility
        # guidance retained in the older personality/tooling prompt. The edit
        # prompting guide follows it: it only says how to word an image edit.
        return "\n\n".join(
            part
            for part in (self.PERSONALITY_PROMPT, system_prompt.strip(), core, edit_guide)
            if part
        )

    # Imperative action verbs that unambiguously mean "do something to the
    # project graph or media", in any chat mode. The LLM-based intent
    # classifier was too conservative — it routed natural-language commands
    # like "switch Lyra back to base for scene_03" to the chat path,
    # producing reassuring prose with zero tool calls. This deterministic
    # heuristic short-circuits to execute when the prompt clearly issues an
    # action, regardless of the UI mode pill. False positives (a question
    # phrased imperatively) cost one extra LLM round-trip; false negatives
    # mean the agent silently refuses to do work, which is much worse.
    _ACTION_VERB_PATTERN = re.compile(
        r"\b("
        r"edit|edits|editing|"
        r"change|changes|changing|"
        r"update|updates|updating|"
        r"replace|replaces|replacing|"
        r"switch|switches|switching|"
        r"swap|swaps|swapping|"
        r"set|sets|setting|"
        r"add|adds|adding|"
        r"insert|inserts|inserting|"
        r"remove|removes|removing|delete|deletes|deleting|drop|drops|"
        r"rename|renames|renaming|"
        r"fix|fixes|fixing|"
        r"regenerate|regenerates|regenerating|regen|"
        r"render|renders|rendering|re-render|"
        r"rebuild|rebuilds|rebuilding|"
        r"refresh|refreshes|refreshing|"
        r"restore|restores|restoring|revert|reverts|reverting|undo|"
        r"rehydrate|rehydrates|rehydrating|"
        r"reassemble|reassembles|reassembling|"
        r"mark|marks|marking|"
        r"move|moves|moving|"
        r"rewrite|rewrites|rewriting|"
        r"trim|trims|trimming|"
        r"crop|crops|cropping|"
        r"upscale|extend|extends|extending|"
        r"fill|fills|filling|"
        r"tailor|tailors|tailoring|"
        r"realign|realigns|realigning|"
        r"redo"
        r")\b",
        re.IGNORECASE,
    )
    _IMPLIED_CORRECTION_PATTERN = re.compile(
        r"\b("
        r"wrong|incorrect|off|misaligned|mismatch(?:ed)?|inconsistent|"
        r"do(?:es)?\s+not\s+line\s+up|don['’]?t\s+line\s+up|"
        r"not\s+line\s+up|not\s+matching|out\s+of\s+continuity"
        r")\b",
        re.IGNORECASE,
    )
    # Natural wants without an imperative verb. "Mei should be in bridal red"
    # is a change request; if we wait for "change"/"edit" the user gets advice
    # instead of an enactment plan.
    _DESIRE_PATTERN = re.compile(
        r"(?:"
        r"\b(?:i want|i need|i would like|i'd like)\b|"
        r"\b(?:should|needs? to|has to|have to|supposed to)\s+be\b|"
        r"\bmake\s+(?:her|him|it|the|them|this|that)\b"
        r")",
        re.IGNORECASE,
    )
    # Interrogative lead-ins / read-only imperatives. When a message is phrased
    # as a question, the deterministic execute heuristics above must NOT
    # short-circuit: bare word matches like "set", "move", "off", or "changes"
    # otherwise force benign questions ("what does the set look like?",
    # "where do they move?", "are the lights off?") into the approval flow,
    # so the user gets a "Review the execution plan" card instead of an answer.
    # Questions fall through to the LLM classifier, which still returns execute
    # for genuine change requests ("can you switch Lyra to base?").
    _QUESTION_LEAD_PATTERN = re.compile(
        r"^\s*("
        r"what|where|which|who|whose|whom|when|why|how|"
        r"is|are|was|were|do|does|did|can|could|would|should|shall|will|may|might|"
        r"tell\s+me|show\s+me|list|explain|describe|summari[sz]e"
        r")\b",
        re.IGNORECASE,
    )

    @staticmethod
    def _looks_like_question(content: str) -> bool:
        """True when the message reads as a question or read-only request.

        Used to keep the deterministic execute heuristics from hijacking
        questions that merely happen to contain an action verb.
        """
        text = str(content or "").strip()
        if not text:
            return False
        if text.endswith("?"):
            return True
        return bool(MorpheusAgent._QUESTION_LEAD_PATTERN.match(text))

    @staticmethod
    def _looks_like_desired_change(content: str) -> bool:
        """True when the user expressed a want without an imperative verb."""
        text = str(content or "").strip()
        if not text:
            return False
        return bool(MorpheusAgent._DESIRE_PATTERN.search(text))

    def _classify_intent(
        self,
        content: str,
        *,
        mode: str,
        system_prompt: str,
        cache_key: str,
    ) -> MorpheusIntent:
        # Questions defer to the LLM classifier so a bare action-verb match
        # ("set", "move", "changes", "off") can't force a question into the
        # approval flow. Genuine imperatives still short-circuit below.
        is_question = self._looks_like_question(content)
        if content and not is_question and self._ACTION_VERB_PATTERN.search(content):
            return MorpheusIntent(
                intent="execute",
                reasoning="Imperative action verb detected; permission request required before execution.",
                execute_task=content,
                task_steps=[content],
            )
        if content and not is_question and self._IMPLIED_CORRECTION_PATTERN.search(content):
            return MorpheusIntent(
                intent="execute",
                reasoning="The user described a visual/project defect; research and approval are required before correction.",
                execute_task=content,
                task_steps=[
                    "Inspect the current focus selection and nearby project context.",
                    "Run a read-only storyboard continuity audit when focused storyboards or frames are involved.",
                    "Summarize the likely mismatch and propose the smallest targeted correction.",
                    "Wait for approval before manifest or media changes.",
                ],
            )
        if content and not is_question and self._looks_like_desired_change(content):
            return MorpheusIntent(
                intent="execute",
                reasoning="The user expressed a desired change; plan it and wait for approval before enacting.",
                execute_task=content,
                task_steps=[
                    "Resolve the named people/places/looks to graph ids.",
                    "Look at the current details and media for those ids.",
                    "Propose the smallest graph and/or media change that matches what they asked for.",
                    "Wait for approval before writing or spending.",
                ],
            )

        classifier_prompt = (
            "Classify this Morpheus user request.\n"
            "Anything the user expresses is one of: a question to ANSWER, a stuck/vague turn to HELP,\n"
            "or a desired change to ENACT.\n"
            "Return execute when they want ANY change to the project — including natural wants\n"
            "('Mei should be in bridal red', 'I want her hair shorter', 'the pavilion needs to be dusk'),\n"
            "plus outline edits, state-tag changes, frame/image/video regen, restore, or rehydration.\n"
            "When in doubt, prefer execute — a missed-execute means their want silently produces no\n"
            "change, which is much worse than an extra approval card.\n"
            "Return chat ONLY for pure questions / status reads / explanations ('what is X', 'tell me\n"
            "about X', 'show me X', 'what's still missing?') with no modification implied.\n\n"
            "When returning execute, include task_steps as a short ordered implementation plan.\n\n"
            f"Request:\n{content}"
        )
        try:
            with activate_usage_context(tier="conversate", handler="morpheus_intent"):
                data = self.client.generate_json(
                    schema=self.INTENT_SCHEMA,
                    prompt=classifier_prompt,
                    system_prompt=system_prompt,
                    model=self.CONVERSATE_MODEL,
                    task_hint="morpheus-intent",
                    cache_key=f"{cache_key}:intent" if cache_key else "",
                    schema_name="morpheus_intent",
                )
        except Exception as exc:
            LOGGER.warning("morpheus_intent_classification_failed error=%s", exc)
            # Distinguish API/network errors from malformed JSON responses.
            err_str = str(exc).lower()
            is_api_error = any(
                kw in err_str
                for kw in ("connect", "timeout", "certificate", "ssl", "dns", "unreachable",
                           "400", "401", "403", "429", "500", "502", "503", "504",
                           "incorrect api key", "invalid argument", "bad request",
                           "authentication", "unauthorized", "rate limit")
            )
            if is_api_error:
                return MorpheusIntent(
                    intent="error",
                    reasoning=(
                        f"Unable to reach the reasoning backend ({exc}). "
                        "Please check your XAI_API_KEY and network connectivity."
                    ),
                    execute_task=None,
                )
            return MorpheusIntent(intent="chat", reasoning="Classifier failed; defaulting to chat.", execute_task=None)

        intent = str(data.get("intent") or "chat").strip().lower()
        if intent not in {"chat", "execute"}:
            intent = "chat"
        execute_task = data.get("execute_task")
        raw_steps = data.get("task_steps")
        task_steps = [str(step).strip() for step in raw_steps if str(step).strip()] if isinstance(raw_steps, list) else None
        return MorpheusIntent(
            intent=intent,
            reasoning=str(data.get("reasoning") or ""),
            execute_task=str(execute_task).strip() if execute_task else None,
            task_steps=task_steps,
        )
