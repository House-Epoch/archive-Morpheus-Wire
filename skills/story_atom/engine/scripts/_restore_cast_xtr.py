from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
orig = subprocess.check_output(
    ["git", "show", "HEAD:agent_prompts/roles/cast_agent.md"],
    cwd=ROOT,
).decode("utf-8")
# normalize possible encoding
start = orig.find("### `xtr_` and `crd_`")
if start < 0:
    raise SystemExit("xtr section not found")
end = orig.find("## How you will go wrong", start)
if end < 0:
    end = orig.find("## You must not", start)
section = orig[start:end]
print("section lines", section.count("\n"))

path = ROOT / "agent_prompts" / "roles" / "cast_agent.md"
text = path.read_text(encoding="utf-8")
# insert before Appearances — not yours or How you will go wrong
anchor = "### Appearances — not yours"
if anchor not in text:
    anchor = "## How you will go wrong"
if anchor not in text:
    raise SystemExit("no anchor")
if "### `xtr_` and `crd_`" in text:
    print("already has xtr section")
else:
    text = text.replace(anchor, section + "\n" + anchor, 1)
    path.write_text(text, encoding="utf-8")
    print("inserted xtr section")
