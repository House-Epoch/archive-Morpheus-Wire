from pathlib import Path
import runpy
import sys

# The story_atom skill's engine: its own agent prompts, its own CLI.
engine = Path(__file__).resolve().parents[2] / "skills" / "story_atom" / "engine"
if engine.is_dir() and str(engine) not in sys.path:
    sys.path.insert(0, str(engine))

if __name__ == '__main__':
    # The local Studio always uses Story Atom's project-local journal.
    runpy.run_module('storyatom', run_name='__main__')
