# Pipeline Runner Spec — ScreenWire AI Headless MVP

> Legacy planning document. The current pipeline is more programmatic than this
> spec and does not spawn a Voice Director or external audio-generation stage.

## Task
Build a Python script that drives the full pipeline from Phase 0→7 without any human input. This is the test harness that proves the pipeline works end-to-end.

## Location
$APP_DIR/pipeline/orchestrator.py (package shell)

`run_pipeline.py` remains the delegated legacy runner until the phase modules
are fully extracted. Phase 0 scaffold verification, the Phase 1 creative
outline driver, the Phase 2 writer checkpoint, the Phase 3 graphing driver,
the Phase 4 reference driver, and the Phase 5 frame driver now live under
`pipeline/phases/`, with legacy helper internals still delegated during the
staged split.

## What It Does

The runner is a sequential Python script that:
1. Starts the FastAPI server as a subprocess
2. Waits for server to be ready (poll /health)
3. Runs through each phase, using deterministic modules and the active creative prompts
4. Auto-approves all gates
5. Monitors agent completion by polling state files
6. Advances phases
7. Runs Phase 7 (export) programmatically via ffmpeg
8. Reports results

## Dependencies
- The FastAPI server (server.py) must be running on port 8000
- Agent prompts must exist at $APP_DIR/agent_prompts/
- Test project must be scaffolded at test_project/sw_test001_greenhouse-letter/
- .env must exist with API keys
- claude CLI must be available on PATH

## Implementation

```python
#!/usr/bin/env python3
"""ScreenWire AI — Headless Pipeline Runner (MVP Test Harness)"""
```

### Configuration
```python
APP_DIR = "$APP_DIR"
PROJECT_DIR = f"{APP_DIR}/test_project/sw_test001_greenhouse-letter"
PROMPTS_DIR = f"{APP_DIR}/agent_prompts"
SKILLS_DIR = f"{APP_DIR}/pipeline/agent/skills"
SERVER_URL = "http://localhost:8000"
```

### Phase Flow

#### Phase 0 — Already Complete
The scaffold agent already created onboarding_config.json and set phase_0 to complete. Runner just verifies.

#### Phase 1 — Creative Outline
1. Run scene mapper pre-pass
2. Run Creative Coordinator skeleton generation
3. Build deterministic Bible and Scene Packs
4. Update manifest: phase_1 complete, phase_2 ready

#### Phase 2 — Stage 2 node-REP Frame Contracts
1. Validate creative_output/manifest.md
2. Run mandatory Stage 2 node-REP frame-contract agents
3. Write phase2_node_rep_summary.json and phase2_node_rep_frame_contracts.json
4. Assemble creative_output.md from node-REP artifacts
5. Verify Stage 2 JSON contracts and assembled creative output
6. Update manifest: phase_2 complete, phase_3 ready

#### Phase 3 — Graphing
1. Run cc_parser over the resolved Phase 2 text, then deterministic token/tag passes, continuity validator, prompt assembler
2. Verify outputs exist: dialogue.json, cast/*.json, locations/*.json, props/*.json, manifest has frames[]
3. Update manifest: phase_3 complete, phase_4 ready

#### Phase 4 — Reference Image Populate
1. Generate visual reference assets programmatically
2. Wait for generation and validation to complete
3. Verify: all cast have composites, all locations have primaries, all props have images
4. Update manifest: phase_4 complete, phase_5 ready

#### Phase 5 — Frame Generation
1. Generate frame images from assembled prompts
2. Wait for generation and validation to complete
3. Verify: all frames have composed images
4. Update manifest: phase_5 complete, phase_6 ready

#### Phase 6 — Video Generation
1. Generate video clips from frame prompts and images
2. Wait for completion (this is the longest phase — could take 20-60 mins)
3. Verify: all frames have video clips
4. Update manifest: phase_6 complete, phase_7 ready

#### Phase 7 — Export (Programmatic, No Agent)
1. Read manifest frames in sequenceIndex order
2. Normalize all clips via ffmpeg (libx264, 24fps, 1280x720, aac 48khz stereo)
3. Write concat_list.txt
4. ffmpeg concat demuxer with -c copy
5. ffmpeg loudnorm pass (-16 LUFS)
6. ffprobe verification
7. Update manifest: project complete

### Legacy Agent Spawning

This section documents the early MVP harness and is not the active runtime.
The active runner uses deterministic modules and the remaining creative prompts
instead of the retired director/decomposer/verifier prompts.

```python
import subprocess

def run_agent(agent_id: str, prompt_file: str, project_dir: str, model: str = "claude-opus-4-6") -> subprocess.CompletedProcess:
    """Spawn a Claude CLI agent and wait for it to finish."""
    with open(prompt_file, 'r') as f:
        system_prompt = f.read()

    # Set environment so skills know the project dir
    env = {**os.environ, "PROJECT_DIR": project_dir}

    result = subprocess.run(
        ["claude", "-p", system_prompt,
         "--dangerously-skip-permissions",
         "--output-format", "stream-json",
         "--model", model],
        cwd=project_dir,
        env=env,
        capture_output=True,
        text=True,
        timeout=1800  # 30 min timeout per agent
    )
    return result
```

This is simpler than using the server's Agent Process Manager. For MVP, we just want to prove the pipeline works. The server's APM will be used in the full build.

### Phase Advancement

After each agent completes, the runner:
1. Reads project_manifest.json
2. Updates the phase status
3. Writes the updated manifest back
4. Prints a summary of what was produced

### Monitoring Output

For each agent run, the runner should:
- Print the agent name and phase being executed
- Print timing (start/end/duration)
- Print a summary of files created (ls the relevant output dirs)
- On agent failure: print stderr, print last 50 lines of the agent's events.jsonl if it exists

### Error Handling

- If an agent fails (non-zero exit, timeout): log the error, print agent output, and STOP. Don't try to continue to the next phase.
- If a verification step fails (expected files don't exist): log what's missing and STOP.

### The Script Should Be Runnable As:

```bash
cd "$APP_DIR"
# Start server in background first:
# python3 server.py &
# Then run pipeline:
python3 -m pipeline.orchestrator
```

Or it can start the server itself as a subprocess.

### Output

When complete, print:
- Total pipeline duration
- Per-phase duration breakdown
- Files created count per phase
- Final export path
- Any warnings or issues encountered

## Important Notes
- The runner does NOT use the Agent Process Manager in server.py — it spawns claude directly via subprocess for simplicity
- The server still needs to be running for the skills (sw_generate_image etc.) to work, since they call localhost:8000
- Agent prompts must tell agents to run skills using the full path: python3 {SKILLS_DIR}/skill_name
- Set PROJECT_DIR env var so skills know where the project is
- The runner should start the server automatically if it's not already running
- Include a --dry-run flag that prints the plan without executing
- Include a --phase flag to run a single specific phase (for debugging)
