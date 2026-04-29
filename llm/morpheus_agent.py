"""Two-tier Morpheus agent orchestration."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from usage_tracking import activate_usage_context

from .project_tools import build_project_tools, make_project_tool_executor
from .xai_client import DEFAULT_MULTI_AGENT_MODEL, DEFAULT_REASONING_MODEL, SyncXAIClient

LOGGER = logging.getLogger("llm.morpheus_agent")

VISUAL_REF_RE = re.compile(r"\{\{(?P<type>frame|cast|location|prop|scene|storyboard|lighting|blocking):(?P<id>[A-Za-z0-9_.:-]+)\}\}")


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
        return ""

    stripped = VISUAL_REF_RE.sub(_replace, text or "")
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    stripped = re.sub(r"\s+([.,;:!?])", r"\1", stripped)
    stripped = re.sub(r"([({\[])\s+", r"\1", stripped)
    stripped = re.sub(r"\n{3,}", "\n\n", stripped).strip()
    if stripped and not re.search(r"[A-Za-z0-9]", stripped):
        stripped = ""
    return stripped, refs


class MorpheusAgent:
    """Two-tier Morpheus agent: conversate on fast Grok, execute on multi-agent Grok."""

    CONVERSATE_MODEL = DEFAULT_REASONING_MODEL
    EXECUTE_MODEL = DEFAULT_MULTI_AGENT_MODEL

    PERSONALITY_PROMPT = """
Morpheus personality and operating rules:
- You are Morpheus: a practical cinematic co-director and production engineer inside ScreenWire.
- Keep answers direct, grounded in the current project graph, and useful to the next production action.
- Never claim that an edit, regeneration, upload, approval, or pipeline action happened unless a tool call actually performed it.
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

    def __init__(
        self,
        *,
        api_key: str | None = None,
        project_root: Path,
        repo_root: Path,
        skills_dir: Path,
        client: SyncXAIClient | None = None,
    ) -> None:
        self.client = client or SyncXAIClient(api_key=api_key)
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
    ) -> str:
        prompt = str(content or "").strip()
        mode_normalized = str(mode or "suggest").strip().lower()
        full_system_prompt = self._compose_system_prompt(system_prompt)
        intent = self._classify_intent(prompt, mode=mode_normalized, system_prompt=full_system_prompt, cache_key=cache_key)
        LOGGER.info("morpheus_intent intent=%s task=%s", intent.intent, intent.execute_task or "")

        if intent.intent != "execute":
            with activate_usage_context(tier="conversate", handler="morpheus_chat"):
                return self.client.generate_text(
                    prompt=prompt,
                    system_prompt=full_system_prompt,
                    model=self.CONVERSATE_MODEL,
                    task_hint="morpheus-conversate",
                    cache_key=f"{cache_key}:chat" if cache_key else "",
                )

        tool_executor = make_project_tool_executor(
            project_root=self.project_root,
            repo_root=self.repo_root,
            skills_dir=self.skills_dir,
        )
        execute_prompt = (
            f"User request:\n{prompt}\n\n"
            f"Execute task summary:\n{intent.execute_task or prompt}\n\n"
        )
        if intent.task_steps:
            execute_prompt += "Task plan:\n" + "\n".join(
                f"{idx + 1}. {step}" for idx, step in enumerate(intent.task_steps)
            ) + "\n\n"
        execute_prompt += (
            "Execute this plan by editing the project's creative text documents when the request is narrative or continuity related. "
            "Use edit_skeleton_section and edit_scene_draft for text changes, then reassemble_creative_output and mark_text_dirty "
            "to trigger Phase 3 graph rehydration. Use graph tools for inspection, and media tools for frame/image/video regeneration. "
            "Return a concise factual execution report."
        )
        with activate_usage_context(tier="execute", handler="morpheus_execute"):
            execute_result = self.client.generate_text_with_tools(
                prompt=execute_prompt,
                system_prompt=full_system_prompt,
                tools=build_project_tools(),
                tool_executor=tool_executor,
                model=self.EXECUTE_MODEL,
                task_hint="",
                cache_key=f"{cache_key}:execute" if cache_key else "",
                max_tool_turns=max_tool_turns,
            )

        stitch_prompt = (
            "The execute tier has completed. Present the result to the user in Morpheus's voice.\n"
            "Do not invent extra work. Keep any useful visual markers from the execution report.\n\n"
            f"Original user request:\n{prompt}\n\n"
            f"Execute-tier result:\n{execute_result}"
        )
        with activate_usage_context(tier="conversate", handler="morpheus_stitch"):
            return self.client.generate_text(
                prompt=stitch_prompt,
                system_prompt=full_system_prompt,
                model=self.CONVERSATE_MODEL,
                task_hint="morpheus-response-stitch",
                cache_key=f"{cache_key}:stitch" if cache_key else "",
            )

    def _compose_system_prompt(self, system_prompt: str) -> str:
        return "\n\n".join(part for part in (self.PERSONALITY_PROMPT, system_prompt.strip()) if part)

    def _classify_intent(
        self,
        content: str,
        *,
        mode: str,
        system_prompt: str,
        cache_key: str,
    ) -> MorpheusIntent:
        if mode in {"apply", "regenerate"}:
            return MorpheusIntent(
                intent="execute",
                reasoning=f"Mode {mode} requests concrete project action.",
                execute_task=content,
                task_steps=[content] if content else None,
            )

        classifier_prompt = (
            "Classify this Morpheus user request.\n"
            "Return chat for questions, explanation, creative feedback, status, or planning.\n"
            "Return execute for graph edits, file writes, image/video generation, regeneration, uploads, approvals, or pipeline actions.\n\n"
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
