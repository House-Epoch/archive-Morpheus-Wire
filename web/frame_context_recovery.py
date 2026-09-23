"""Do not authorize historical slot recovery for Director-owned frame turns."""


async def saved_frame_context(runs, *, project_id, user_id, run, job, result, detail):
    # Historical slot/coverage recovery cards cannot authorize the current
    # Director-owned chronological turn contract.
    return None
