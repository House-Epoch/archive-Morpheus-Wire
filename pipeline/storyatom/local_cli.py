from pathlib import Path
import runpy
import sys

vendor = Path(__file__).resolve().parents[2] / "vendors" / "story_atom"
if vendor.is_dir() and str(vendor) not in sys.path:
    sys.path.insert(0, str(vendor))

if __name__ == '__main__':
    # The local Studio always uses Story Atom's project-local journal.
    # Skill packs supply waves 0.5–3.5; the vendor package itself is unchanged.
    from pipeline.storyatom.skill_prompts import install_skill_prompt_source

    install_skill_prompt_source()
    runpy.run_module('storyatom', run_name='__main__')
