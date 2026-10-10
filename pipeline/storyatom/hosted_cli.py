import os
from pathlib import Path
import runpy
import sys

vendor = Path(__file__).resolve().parents[2] / "vendors" / "story_atom"
if vendor.is_dir() and str(vendor) not in sys.path:
    sys.path.insert(0, str(vendor))

if __name__ == '__main__':
    # The explicit desktop/CLI entrypoint uses Story Atom's local SQLite
    # journal. A spending flag is never a persistence-mode switch.
    is_local = os.getenv("MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION") == "1"
    if not is_local:
        from pipeline.storyatom.submissions import configured_host
        from storyatom.llm.submissions import configure_submission_journal

        host = None

        def factory(store, identity):
            global host
            if host is None:
                host = configured_host()
            return host.journal(store, identity)

        configure_submission_journal(factory)

    runpy.run_module('storyatom', run_name='__main__')
