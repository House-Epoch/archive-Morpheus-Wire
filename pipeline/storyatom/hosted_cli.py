import os
import runpy

if __name__ == '__main__':
    # Cloud submission persistence is only required for remote worker queues.
    # In local development and desktop execution, Story Atom journals directly
    # into its local SQLite store.db without requiring remote fences or Supabase.
    is_local = os.getenv("MORPHEUSWIRE_LOCAL_DEV") == "1" or os.getenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION") == "0"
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
