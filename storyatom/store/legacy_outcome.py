"""Read-only historical paid replacement evidence; no new replacement authoring."""

def mapping(store, sequence):
    table = store._conn.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_outcome_replacements'").fetchone()
    if not table:
        return None
    row = store._conn.execute('SELECT * FROM legacy_outcome_replacements WHERE project=? AND replacement_sequence=?',
                             (store.project,sequence)).fetchone()
    return dict(row) if row else None
