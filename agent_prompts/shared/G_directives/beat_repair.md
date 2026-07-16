Return a complete replacement for `rejected_beat_output`. Correct every listed
reference, state-binding, or SpatialLang diagnostic while preserving accepted
story intent. Use only approved IDs and state tags. Each `act.lines` entry must
be an A statement against the supplied canonical world; never emit build,
query, delta, or camera statements. A repair may change only rejected A-lines
and fields directly implicated by a listed error.
