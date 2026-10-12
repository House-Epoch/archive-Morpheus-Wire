from pathlib import Path
import runpy
import sys

vendor = Path(__file__).resolve().parents[2] / "vendors" / "story_atom"
if vendor.is_dir() and str(vendor) not in sys.path:
    sys.path.insert(0, str(vendor))

if __name__ == '__main__':
    # The local Studio always uses Story Atom's project-local journal.
    runpy.run_module('storyatom', run_name='__main__')
