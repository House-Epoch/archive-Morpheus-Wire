"""The ordinary Story Atom CLI with Morpheus cloud submission persistence."""
import runpy
from functools import wraps

from pipeline.storyatom.submissions import configured_host, record_call_agent_exception
from storyatom.llm.submissions import configure_submission_journal


def _install_call_agent_exception_observer(runner_module, host_provider):
    """Durably annotate a thrown call only when its response is already journaled."""
    original = runner_module.call_agent

    @wraps(original)
    async def observed(*args, **kwargs):
        try:
            return await original(*args, **kwargs)
        except Exception as exc:
            store = kwargs.get('store')
            sequence = kwargs.get('authoring_sequence')
            if store is not None and sequence is not None:
                try:
                    await record_call_agent_exception(host_provider(), store, sequence, exc)
                except Exception:
                    # Preserve the Story Atom execution exception. Observability
                    # failure cannot replace it or alter caller-visible behavior.
                    pass
            raise

    runner_module.call_agent = observed


if __name__ == '__main__':
    # Lazy construction: inspection/intake commands do not need a paid-job fence.
    host = None

    def factory(store, identity):
        global host
        if host is None:
            host = configured_host()
        return host.journal(store, identity)

    configure_submission_journal(factory)
    import storyatom.waves._runner_llm as wave_runner
    _install_call_agent_exception_observer(wave_runner, lambda: host)
    runpy.run_module('storyatom', run_name='__main__')
