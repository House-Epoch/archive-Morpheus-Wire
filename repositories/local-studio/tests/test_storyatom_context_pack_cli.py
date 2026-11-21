"""Story Atom context packs reach each local CLI as a readable folder.

When Story Atom delivers a call's source and registries as files, the prompt names
the pack folder on a `STORYATOM-CONTEXT-DIR:` line. Each runner must grant its CLI
read access to that folder; a CLI that cannot open the pack answers blind.
"""

import json
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import urllib.request

from pipeline.llm.local_cli_adapters import (
    StoryAtomCLIResult,
    _storyatom_context_dirs,
    run_storyatom_agy,
    run_storyatom_cli,
)
from pipeline.llm.storyatom_cli_gateway import TELEMETRY_DIR, TELEMETRY_FILE, StoryAtomCLIGateway


def _main_call(run: MagicMock):
    """The CLI invocation itself (the runner may also probe the binary first)."""
    return next(c for c in run.call_args_list if c.args and "--model" in c.args[0])


def _prompt(folder: Path) -> str:
    return f"# CONTEXT ON DISK\nSTORYATOM-CONTEXT-DIR: {folder.as_posix()}\nRead INDEX.md.\n\n# THE ASK\nEmit."


def test_marker_names_existing_folders_only(tmp_path: Path) -> None:
    missing = tmp_path / "gone"
    text = _prompt(tmp_path) + f"\nSTORYATOM-CONTEXT-DIR: {missing.as_posix()}\n"
    assert _storyatom_context_dirs(text) == [Path(tmp_path.as_posix())]
    assert _storyatom_context_dirs("no marker here") == []


def test_agy_adds_the_pack_folder_and_allows_reading_it(tmp_path: Path) -> None:
    result = {"event": "result", "result": {"status": "SUCCESS", "response": json.dumps({"nodes": []}),
                                            "usage": {"input_tokens": 1, "output_tokens": 1}}}
    with patch("subprocess.run") as run:
        proc = MagicMock(returncode=0, stdout=json.dumps(result), stderr="")
        run.return_value = proc
        run_storyatom_agy(model_id="gemini-3.8-flash", reasoning_effort="low", system="s",
                          user=_prompt(tmp_path), timeout_seconds=10.0, cancelled=threading.Event())
    call = _main_call(run)
    command = call.args[0]
    assert command[command.index("--add-dir") + 1] == str(Path(tmp_path.as_posix()))
    message = json.loads(call.kwargs["input"])["message"]["content"]
    assert "Read the context files" in message
    assert "Do not invoke tools or read or write workspace files" not in message


def test_agy_without_a_pack_keeps_its_no_tools_rule() -> None:
    result = {"event": "result", "result": {"status": "SUCCESS", "response": json.dumps({"nodes": []})}}
    with patch("subprocess.run") as run:
        run.return_value = MagicMock(returncode=0, stdout=json.dumps(result), stderr="")
        run_storyatom_agy(model_id="gemini-3.8-flash", reasoning_effort="low", system="s",
                          user="inline only", timeout_seconds=10.0, cancelled=threading.Event())
    call = _main_call(run)
    assert "--add-dir" not in call.args[0]
    assert "Do not invoke tools" in json.loads(call.kwargs["input"])["message"]["content"]


def test_claude_gets_read_tools_and_the_pack_folder(tmp_path: Path) -> None:
    envelope = {"result": json.dumps({"nodes": []}), "usage": {"input_tokens": 1, "output_tokens": 1}}
    with patch("pipeline.llm.local_cli_adapters.ClaudeCLIAdapter.locate_binary", return_value="claude"), \
            patch("subprocess.run") as run:
        run.return_value = MagicMock(returncode=0, stdout=json.dumps(envelope), stderr="")
        run_storyatom_cli(provider_id="claude", model_id="sonnet", reasoning_effort="low", system="s",
                          user=_prompt(tmp_path), timeout_seconds=10.0, cancelled=threading.Event())
    command = run.call_args.args[0]
    assert command[command.index("--tools") + 1] == "Read,Grep,Glob,Bash"
    assert command[command.index("--add-dir") + 1] == str(Path(tmp_path.as_posix()))
    assert "bypassPermissions" in command


def test_claude_without_a_pack_runs_without_tools() -> None:
    envelope = {"result": json.dumps({"nodes": []})}
    with patch("pipeline.llm.local_cli_adapters.ClaudeCLIAdapter.locate_binary", return_value="claude"), \
            patch("subprocess.run") as run:
        run.return_value = MagicMock(returncode=0, stdout=json.dumps(envelope), stderr="")
        run_storyatom_cli(provider_id="claude", model_id="sonnet", reasoning_effort="low", system="s",
                          user="inline only", timeout_seconds=10.0, cancelled=threading.Event())
    command = run.call_args.args[0]
    assert command[command.index("--tools") + 1] == ""
    assert "--add-dir" not in command


def test_gateway_records_each_call_with_its_delivery_and_pack_reads(tmp_path: Path) -> None:
    pack = tmp_path / "proj" / "context" / "abc"
    pack.mkdir(parents=True)
    result = StoryAtomCLIResult(
        provider_id="codex", requested_model_id="gpt-6-luna", actual_model_id="gpt-6-luna",
        model_identity_source="test", reasoning_effort="low", invocation_id="inv-1",
        content=json.dumps({"nodes": []}), input_tokens=10, output_tokens=5, cli_version="t",
        elapsed_ms=42, completion_status="completed", sandbox_policy="t", approval_policy="never",
        tool_calls=2, tool_commands=("python query.py node cast_mei", "python query.py rows r0001-r0400"),
    )

    def fake_codex(**kwargs):
        # The model reads its pack while the call runs.
        (pack / "queries.jsonl").write_text(json.dumps({"ts": 9e12, "cmd": "node"}) + "\n", encoding="utf-8")
        return result

    with patch("pipeline.llm.storyatom_cli_gateway.run_storyatom_codex", side_effect=fake_codex):
        gateway = StoryAtomCLIGateway(provider_id="codex", model_id="gpt-6-luna", reasoning_effort="low",
                                      run_id="run-1", working_directory=str(tmp_path)).start()
        try:
            body = json.dumps({"messages": [{"role": "system", "content": "s"},
                                            {"role": "user", "content": _prompt(pack)}]}).encode("utf-8")
            req = urllib.request.Request(f"{gateway.base_url}/chat/completions", data=body, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {gateway.token}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                assert resp.status == 200
        finally:
            gateway.close()
    records = [json.loads(line) for line in (tmp_path / TELEMETRY_DIR / TELEMETRY_FILE).read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    record = records[0]
    assert record["status"] == "ok"
    assert record["delivery"] == "files"
    assert record["context_dirs"] == [Path(pack.as_posix()).as_posix()]
    assert record["tool_calls"] == 2
    assert record["pack_queries"] == 1
    assert record["user_chars"] == len(_prompt(pack))


def test_gateway_tags_the_cli_with_its_call_and_counts_exactly_its_reads(tmp_path: Path) -> None:
    context = tmp_path / "proj" / "context"
    context.mkdir(parents=True)
    seen: dict = {}

    def fake_codex(**kwargs):
        env = kwargs["call_env"]
        seen.update(env)
        lines = [{"ts": 1, "call_id": env["STORYATOM_CALL_ID"], "cmd": "rows", "out_chars": 900},
                 {"ts": 1, "call_id": env["STORYATOM_CALL_ID"], "cmd": "node", "out_chars": 100},
                 {"ts": 9e12, "call_id": "someone-else", "cmd": "rows", "out_chars": 5000}]
        (context / "queries.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
        return StoryAtomCLIResult(
            provider_id="codex", requested_model_id="gpt-6-luna", actual_model_id="gpt-6-luna",
            model_identity_source="t", reasoning_effort="low", invocation_id="inv", content=json.dumps({"nodes": []}),
            input_tokens=1, output_tokens=1, cli_version="t", elapsed_ms=5, completion_status="completed",
            sandbox_policy="t", approval_policy="never")

    prompt = _prompt(context) + "\nSTORYATOM-AGENT: viewer_agent@3.5\n"
    with patch("pipeline.llm.storyatom_cli_gateway.run_storyatom_codex", side_effect=fake_codex):
        gateway = StoryAtomCLIGateway(provider_id="codex", model_id="gpt-6-luna", reasoning_effort="low",
                                      run_id="run-1", working_directory=str(tmp_path)).start()
        try:
            body = json.dumps({"messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
            req = urllib.request.Request(f"{gateway.base_url}/chat/completions", data=body, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {gateway.token}"})
            urllib.request.urlopen(req, timeout=10).read()
        finally:
            gateway.close()
    record = json.loads((tmp_path / TELEMETRY_DIR / TELEMETRY_FILE).read_text(encoding="utf-8").splitlines()[-1])
    assert seen["STORYATOM_CALL_AGENT"] == "viewer_agent"
    assert record["call_id"] == seen["STORYATOM_CALL_ID"]
    assert (record["agent"], record["wave"]) == ("viewer_agent", "3.5")
    assert (record["pack_queries"], record["read_chars"]) == (2, 1000)


def test_director_reads_the_newest_story_graph_pack_and_logs_its_turns(tmp_path: Path) -> None:
    from pipeline.llm import director_chat

    context = tmp_path / "story_atom" / "sw_test" / "context"
    pack = context / "packs" / "abc"
    pack.mkdir(parents=True)
    (pack / "manifest.json").write_text(json.dumps({"query": "store/tools/x/query.py"}), encoding="utf-8")
    (context / "latest.json").write_text(json.dumps({"pack": "packs/abc"}), encoding="utf-8")
    pointer = director_chat._story_graph_pointer(tmp_path)
    assert (pack / "INDEX.md").as_posix() in pointer
    assert "subgraph" in pointer
    assert director_chat._story_graph_pointer(tmp_path / "elsewhere") == ""
    director_chat._record_turn(tmp_path, {"status": "ok", "prompt_chars": 10})
    logged = json.loads((tmp_path / "telemetry" / "director_calls.jsonl").read_text(encoding="utf-8"))
    assert logged["status"] == "ok"


def test_a_run_that_stopped_inside_stage1_is_not_complete(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import _stopped_inside_stage1, stage1_complete

    (tmp_path / "status.json").write_text(json.dumps({"status": "failed", "phase": "3.5"}), encoding="utf-8")
    assert _stopped_inside_stage1(tmp_path) is True
    assert stage1_complete(tmp_path, "trailer") is False
    (tmp_path / "status.json").write_text(json.dumps({"status": "complete", "phase": "3.5"}), encoding="utf-8")
    assert _stopped_inside_stage1(tmp_path) is False
    (tmp_path / "status.json").write_text(json.dumps({"status": "failed", "phase": "7"}), encoding="utf-8")
    assert _stopped_inside_stage1(tmp_path) is False


def test_an_inline_call_is_named_by_the_engine_header(tmp_path: Path) -> None:
    result = StoryAtomCLIResult(
        provider_id="codex", requested_model_id="gpt-6-luna", actual_model_id="gpt-6-luna",
        model_identity_source="t", reasoning_effort="low", invocation_id="inv", content=json.dumps({"nodes": []}),
        input_tokens=1, output_tokens=1, cli_version="t", elapsed_ms=5, completion_status="completed",
        sandbox_policy="t", approval_policy="never")
    with patch("pipeline.llm.storyatom_cli_gateway.run_storyatom_codex", return_value=result):
        gateway = StoryAtomCLIGateway(provider_id="codex", model_id="gpt-6-luna", reasoning_effort="low",
                                      run_id="run-1", working_directory=str(tmp_path)).start()
        try:
            body = json.dumps({"messages": [{"role": "user", "content": "the inline payload"}]}).encode("utf-8")
            req = urllib.request.Request(f"{gateway.base_url}/chat/completions", data=body, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {gateway.token}",
                "X-StoryAtom-Call": "cast_agent@2"})
            urllib.request.urlopen(req, timeout=10).read()
        finally:
            gateway.close()
    record = json.loads((tmp_path / TELEMETRY_DIR / TELEMETRY_FILE).read_text(encoding="utf-8").splitlines()[-1])
    assert (record["agent"], record["wave"], record["delivery"]) == ("cast_agent", "2", "inline")
