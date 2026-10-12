"""Assemble a real wave-7 blocking slice from the live store."""
import sys, json, pathlib
ROOT = pathlib.Path(r"C:/Users/thriv/Documents/Project Box/0.creation engine/story-atom")
sys.path.insert(0, str(ROOT))

from storyatom.store.db import Store  # type: ignore
from storyatom.waves.spec import AGENTS, PATCH_FIELDS
from storyatom.waves.runner import WaveRunner
from storyatom.policy import resolve_policy

RUN = pathlib.Path(r"C:/Users/thriv/Downloads/story-atom-runs/interknotted-ep1-201389d835")
store = Store(RUN / "store.db", "interknotted-ep1-201389d835")

spec = AGENTS["blocking_agent"]
print("load_bearing:", spec.load_bearing)
print("patch_fields:", spec.patch_fields)
print("PATCH_FIELDS:", PATCH_FIELDS)


class FakeClient:
    async def chat_json(self, system, user, **kw):
        raise NotImplementedError


class FakePool:
    config = None
    def client_for(self, *a, **k):
        return FakeClient()


class FakePrompts:
    def role_prompt(self, name, policy):
        return (ROOT / "agent_prompts" / "roles" / f"{name}.md").read_text(encoding="utf-8")
    def output_mandate(self, name):
        return ""


policy = resolve_policy("balanced", "comic", project="interknotted-ep1", run="verify")
runner = WaveRunner(
    store=store,
    grid=None,
    policy=policy,
    client_pool=FakePool(),
    prompts=FakePrompts(),
    sandbox=pathlib.Path(r"C:/data/tmp/claude/sandbox-verify"),
)

from storyatom.waves.spec import _resolved  # type: ignore
spec = _resolved(spec, policy)
print("resolved fanout_over:", spec.fanout_over)
target = sys.argv[1] if len(sys.argv) > 1 else "page_0002"
text = runner._slice(spec, target)
out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else pathlib.Path("slice.md")
out.write_text(text, encoding="utf-8")
print("wrote", out, len(text), "chars")
