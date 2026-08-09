"""What this machine would actually do if you started a run. No calls, no cost.

Every line here answers a question that has cost a real run: is the key set, which
concrete model is this tier pointing at today, how much room does an answer have
before the provider truncates it, and which waves would fire for the scope I am
about to pick. A missing DeepSeek key does not announce itself at wave 5 — it
announces itself as a run that has already spent an hour.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.config import MODEL_TIERS, load_config  # noqa: E402
from storyatom.policy import SCOPES, resolve_policy  # noqa: E402
from storyatom.waves.spec import AGENTS, WAVE_ORDER, agents_for  # noqa: E402


def main() -> int:
    cfg = load_config()
    ok = True

    print("\nKEYS")
    for tier in MODEL_TIERS:
        s = cfg.provider_settings(tier)
        state = "set" if s.api_key else f"MISSING — set {s.api_key_env}"
        if not s.api_key:
            ok = False
        print(f"  {tier:12} {s.provider:9} {s.api_key_env:16} {state}")

    print("\nMODEL TIERS")
    for tier in MODEL_TIERS:
        s = cfg.provider_settings(tier)
        print(f"  {tier:12} -> {s.model:24} max output {s.max_output_tokens:>8,} tokens")

    print("\nWAVES")
    for wave in WAVE_ORDER:
        names = sorted(n for n, s in AGENTS.items() if s.wave == wave)
        if not names:
            continue
        tiers = {AGENTS[n].model for n in names}
        print(f"  wave {wave:4} {len(names):2} agents  [{', '.join(sorted(tiers))}]")
        print(f"           {', '.join(names)}")

    print("\nWHAT EACH SCOPE RUNS")
    for scope in SCOPES:
        policy = resolve_policy("balanced", scope, project="doctor", run="doctor")
        counts = []
        for wave in WAVE_ORDER:
            n = len(agents_for(wave, policy))
            if n:
                counts.append(f"{wave}:{n}")
        print(f"  {scope:16} {' '.join(counts)}")

    print("\nPATHS")
    print(f"  sandboxes   {cfg.sandbox_root}")
    print(f"  roles       {cfg.roles_dir}")
    roles = len(list(cfg.roles_dir.glob('*.md'))) if cfg.roles_dir.exists() else 0
    examples = ROOT / "agent_prompts" / "examples"
    n_ex = len(list(examples.glob('*.json'))) if examples.exists() else 0
    print(f"  role prompts {roles:>3}   output examples {n_ex:>3}   agents {len(AGENTS):>3}")
    if roles < len(AGENTS) or n_ex < len(AGENTS):
        ok = False
        print("  WARNING: an agent without a role prompt cannot run, and one without an")
        print("           example is the shape of defect that has cost whole waves.")

    print("\nGATES")
    print(f"  default     {', '.join(cfg.gate_waves) if cfg.gate_waves else '(none)'}")

    print("\n" + ("READY — a run would start." if ok else "NOT READY — see the lines above."))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
