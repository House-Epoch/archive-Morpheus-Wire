"""Antigravity CLI (agy) Bridge.

Provides a unified command-line interface for Google Antigravity (agy).
Supports:
  - Standard prompt flags: `agy -p "<prompt>" [--output-format plain|json]`
  - Exec command: `agy exec "<prompt>"`
  - Multi-turn conversation: `agy --conversation-id <id> -p "<prompt>"`
  - Direct agentapi commands: `agy new-conversation`, `agy send-message`, `agy get-conversation-metadata`
  - Story Atom Graph context awareness: `agy --project-dir <path> -p "<prompt>"`
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass


def find_agentapi_path() -> Optional[Path]:
    """Locate language_server.exe or agentapi.bat in known Antigravity locations."""
    home = Path.home()
    candidates = [
        home / "AppData" / "Local" / "Programs" / "antigravity" / "resources" / "bin" / "language_server.exe",
        home / ".gemini" / "antigravity" / "bin" / "agentapi.bat",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def get_conversation_transcript_path(conversation_id: str) -> Path:
    home = Path.home()
    return home / ".gemini" / "antigravity" / "brain" / conversation_id / ".system_generated" / "logs" / "transcript.jsonl"


def _hydrate_full_content(record: dict[str, Any], transcript_path: Path) -> dict[str, Any]:
    """If transcript.jsonl truncated content, read the full content from transcript_full.jsonl."""
    truncated = record.get("truncated_fields") or []
    if "content" in truncated:
        full_path = transcript_path.with_name("transcript_full.jsonl")
        if full_path.is_file():
            try:
                target_idx = record.get("step_index")
                for f_line in reversed(full_path.read_text(encoding="utf-8", errors="replace").splitlines()):
                    if not f_line.strip():
                        continue
                    try:
                        f_rec = json.loads(f_line)
                    except json.JSONDecodeError:
                        continue
                    if target_idx is not None and f_rec.get("step_index") == target_idx:
                        record["content"] = f_rec.get("content", record.get("content", ""))
                        if f_rec.get("input_tokens") is not None:
                            record["input_tokens"] = f_rec["input_tokens"]
                        if f_rec.get("output_tokens") is not None:
                            record["output_tokens"] = f_rec["output_tokens"]
                        if f_rec.get("cache_read_tokens") is not None:
                            record["cache_read_tokens"] = f_rec["cache_read_tokens"]
                        break
            except Exception:
                pass
    return record


def read_model_response_from_transcript(
    transcript_path: Path,
    expected_step_index: Optional[int] = None,
    timeout_seconds: float = 240.0,
    poll_interval: float = 0.2,
) -> dict[str, Any]:
    """Poll transcript.jsonl until the model's planner response is written and done."""
    deadline = time.monotonic() + timeout_seconds
    last_response_with_content: dict[str, Any] = {}

    while time.monotonic() < deadline:
        if transcript_path.is_file():
            try:
                lines = transcript_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
                for line in reversed(lines):
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if record.get("source") == "MODEL" and record.get("type") == "PLANNER_RESPONSE":
                        idx = record.get("step_index")
                        if expected_step_index is not None and idx is not None and idx < expected_step_index:
                            continue
                        record = _hydrate_full_content(record, transcript_path)
                        content = str(record.get("content") or "").strip()
                        if content:
                            last_response_with_content = record
                        if record.get("status") == "DONE" and content and not record.get("tool_calls"):
                            return record
            except Exception:
                pass
        time.sleep(poll_interval)

    if last_response_with_content:
        return _hydrate_full_content(last_response_with_content, transcript_path)
    raise TimeoutError(f"Timed out waiting for model response with content in {transcript_path}")


def run_agentapi(command: list[str], timeout: float = 30.0) -> dict[str, Any]:
    agentapi = find_agentapi_path()
    if not agentapi:
        raise RuntimeError("Antigravity agentapi binary not found.")

    if agentapi.suffix.lower() == ".exe":
        cmd = [str(agentapi), "agentapi", *command]
    else:
        cmd = [str(agentapi), *command]

    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=(os.name == "nt" and agentapi.suffix.lower() == ".bat"),
    )
    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip()
        raise RuntimeError(f"agentapi error (code {res.returncode}): {err}")

    try:
        return json.loads(res.stdout)
    except Exception as exc:
        raise RuntimeError(f"agentapi output not valid JSON: {res.stdout}") from exc


def execute_prompt(
    prompt: str,
    *,
    model: str = "flash",
    conversation_id: Optional[str] = None,
    system_instruction: str = "",
    project_dir: Optional[str] = None,
    timeout: float = 240.0,
) -> dict[str, Any]:
    """Execute a prompt turn via agentapi with optional cached graph context."""
    def _log_debug(msg: str, data: Any = None) -> None:
        try:
            log_dir = Path.home() / ".morpheuswire" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "agy_debug.log"
            ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            entry = f"[{ts}] [AGY_BRIDGE] {msg}"
            if data is not None:
                if isinstance(data, (dict, list)):
                    entry += f"\n{json.dumps(data, indent=2, default=str)}"
                else:
                    entry += f"\n{data}"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(entry + "\n\n")
        except Exception:
            pass

    full_prompt = prompt
    if project_dir:
        try:
            from pipeline.llm.storyatom_graph_cache import get_storyatom_graph_cache
            cache_mgr = get_storyatom_graph_cache()
            ctx_prompt = cache_mgr.format_context_prompt(project_dir)
            if ctx_prompt:
                full_prompt = f"{ctx_prompt}\n\n---\n\nUser Request: {prompt}"
        except Exception:
            pass

    if system_instruction:
        full_prompt = f"[SYSTEM: {system_instruction}]\n\n{full_prompt}"

    # Map model name
    model_arg = model.lower()
    if "lite" in model_arg:
        model_arg = "flash_lite"
    elif "pro" in model_arg:
        model_arg = "pro"
    else:
        model_arg = "flash"

    _log_debug(f"Prompt requested (model={model} -> {model_arg}, conv_id={conversation_id})", {
        "model": model,
        "mapped_model": model_arg,
        "prompt_chars": len(full_prompt),
        "prompt_preview": full_prompt[:250],
        "project_dir": project_dir,
    })

    prompt_payload = full_prompt
    temp_file: Optional[Path] = None
    if len(full_prompt) > 30000:
        repo_root = Path(__file__).resolve().parents[1]
        scratch_dir = repo_root / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        temp_file = scratch_dir / f"agy_prompt_{uuid.uuid4().hex[:8]}.txt"
        temp_file.write_text(full_prompt, encoding="utf-8")
        rel_posix = temp_file.relative_to(repo_root).as_posix()
        prompt_payload = (
            f"Read the instructions in @{rel_posix}.\n"
            "MANDATORY EXECUTION DIRECTIVES:\n"
            "1. Output ONLY the raw JSON object requested in the instructions above.\n"
            "2. Do NOT run external workspace search commands, scan python files, or inspect repository notes.\n"
            "3. Do NOT include markdown code fences (```json or ```), explanations, notes, or commentary.\n"
            "4. Your entire response must be strictly valid parseable JSON."
        )

    try:
        if conversation_id:
            # Continue existing conversation
            t_path = get_conversation_transcript_path(conversation_id)
            current_step = 0
            if t_path.is_file():
                try:
                    lines = t_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
                    current_step = len(lines)
                except Exception:
                    pass
            run_agentapi(["send-message", conversation_id, prompt_payload], timeout=timeout)
            resp = read_model_response_from_transcript(t_path, expected_step_index=current_step, timeout_seconds=timeout)
            result = {
                "conversation_id": conversation_id,
                "content": resp.get("content", ""),
                "input_tokens": resp.get("input_tokens"),
                "output_tokens": resp.get("output_tokens"),
                "cache_read_tokens": resp.get("cache_read_tokens", 0),
            }
            _log_debug("Prompt completed (continued conversation)", result)
            return result
        else:
            # Create new conversation
            out = run_agentapi(["new-conversation", f"--model={model_arg}", prompt_payload], timeout=timeout)
            new_conv = out.get("response", {}).get("newConversation", {})
            cid = new_conv.get("conversationId", "")
            if not cid:
                raise RuntimeError(f"agentapi did not return conversationId: {out}")
            t_path = get_conversation_transcript_path(cid)
            resp = read_model_response_from_transcript(t_path, expected_step_index=1, timeout_seconds=timeout)
            result = {
                "conversation_id": cid,
                "content": resp.get("content", ""),
                "input_tokens": resp.get("input_tokens"),
                "output_tokens": resp.get("output_tokens"),
                "cache_read_tokens": resp.get("cache_read_tokens", 0),
            }
            _log_debug("Prompt completed (new conversation)", result)
            return result
    finally:
        if temp_file and temp_file.is_file():
            try:
                temp_file.unlink()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Antigravity CLI (agy) Bridge for LLM calls, multi-turn conversations, and Story Atom caching."
    )
    parser.add_argument("-p", "--prompt", dest="prompt_flag", help="Prompt text to send to Antigravity")
    parser.add_argument("positional_prompt", nargs="?", default="", help="Prompt or subcommand")
    parser.add_argument("--model", "-m", default="flash", help="Model to use (flash, pro, flash_lite)")
    parser.add_argument("--conversation-id", "-c", dest="conversation_id", help="Conversation ID to continue")
    parser.add_argument("--system", "-s", dest="system_instruction", default="", help="System instruction")
    parser.add_argument("--project-dir", dest="project_dir", help="Project directory to load cached Story Atom graph")
    parser.add_argument("--output-format", choices=["plain", "json", "stream-json"], default="plain", help="Output format")
    parser.add_argument("--timeout", type=float, default=180.0, help="Timeout in seconds")
    parser.add_argument("--version", action="version", version="agy (Antigravity CLI) version 1.0.0")

    # Pass-through subcommand support: new-conversation, send-message, get-conversation-metadata
    raw_args = sys.argv[1:]
    if raw_args and raw_args[0] in ("new-conversation", "send-message", "get-conversation-metadata"):
        try:
            result = run_agentapi(raw_args)
            print(json.dumps(result, indent=2))
            return 0
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    args = parser.parse_args()
    prompt = (args.prompt_flag or args.positional_prompt or "").strip()
    if prompt == "-":
        prompt = sys.stdin.read().strip()
    if not prompt:
        parser.print_help()
        return 0

    try:
        res = execute_prompt(
            prompt=prompt,
            model=args.model,
            conversation_id=args.conversation_id,
            system_instruction=args.system_instruction,
            project_dir=args.project_dir,
            timeout=args.timeout,
        )
        if args.output_format == "json":
            print(json.dumps(res, indent=2))
        else:
            print(res.get("content", ""))
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
