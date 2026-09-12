"""The ordinary Story Atom CLI with Morpheus cloud submission persistence."""
import runpy

from pipeline.storyatom.submissions import configured_host
from storyatom.llm.submissions import configure_submission_journal


if __name__ == '__main__':
    # Lazy construction: inspection/intake commands do not need a paid-job fence.
    host = None

    def factory(store, identity):
        global host
        if host is None:
            host = configured_host()
        return host.journal(store, identity)

    configure_submission_journal(factory)
    runpy.run_module('storyatom', run_name='__main__')
