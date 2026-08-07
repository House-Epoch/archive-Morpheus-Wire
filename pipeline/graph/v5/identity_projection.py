"""Make one identity fact read the same everywhere it is consumed.

Story Atom denormalizes a character's physiology. ``cast.phenotype`` carries it,
and every ``CastAgeNode.physiological`` carries its own copy of the same facts.
An inject names one node and one field path, so an edit to ``phenotype.hair``
left every age row still holding the authored value.

That is not a cosmetic mismatch. ``EnsembleMediaRuntime._cast_prompt`` builds
the reference cascade base -> age plate -> state, each conditioned on the
previous image, and the age plate is instructed to "show age-appropriate
stature, face, and hair for this period only" from ``age.physiological``. So the
stale age copy did not merely fail to update — it actively repainted the old
hair over a correct base. The agent reported success, the graph agreed, the Cast
tab agreed, and the pixels contradicted all three.

**Derived values are computed on read, never written back.** Authored rows keep
Story Atom's originals as provenance; the vendored process is neither patched
nor re-run to fix this, and nothing here touches ``vendors/story_atom``.

**Inheritance is detected by comparison, not by a provenance flag.** The vendor
does not record whether an age's hair was inherited from the cast or authored
as a genuine age-specific difference, and we cannot add a flag without changing
its schema. But we have both graphs at resolve time, so:

    age.physiological[key] == AUTHORED cast.phenotype[key]  -> inherited, follow the edit
    age.physiological[key] != AUTHORED cast.phenotype[key]  -> deliberate, leave alone

A child whose hair genuinely differs from the adult keeps its own value. A row
that was merely echoing the cast follows the override. No schema change, no
vendor patch, and it degrades to a no-op when there is nothing to project.
"""

from __future__ import annotations

from pipeline.graph.v5.models import NarrativeGraphV5

# Phenotype keys that must NOT flow to an age row even when they match.
# Empty today: the projected set is computed as the intersection of the keys
# each node actually carries, which self-adapts to vendor drift instead of
# going stale the first time Story Atom renames a descriptor. This exists so a
# key that turns out to mean something different on an age has somewhere to be
# excluded without inverting the design.
NON_INHERITED_PHENOTYPE_KEYS: frozenset[str] = frozenset()


def apply_identity_projection(
    authored: NarrativeGraphV5, resolved: NarrativeGraphV5
) -> NarrativeGraphV5:
    """Push overridden cast identity onto the age rows that were inheriting it.

    ``authored`` is the graph as Story Atom left it and ``resolved`` is that
    graph with injects merged. The pair is required: the authored value is the
    only evidence of what an age row was inheriting from.
    """
    authored_phenotypes = {
        cast.cast_id: dict(cast.phenotype or {}) for cast in authored.cast
    }
    resolved_phenotypes = {
        cast.cast_id: dict(cast.phenotype or {}) for cast in resolved.cast
    }

    # Only keys whose effective value actually moved are worth projecting.
    overrides: dict[str, dict[str, str]] = {}
    for cast_id, resolved_phenotype in resolved_phenotypes.items():
        authored_phenotype = authored_phenotypes.get(cast_id)
        if authored_phenotype is None:
            continue
        changed = {
            key: value
            for key, value in resolved_phenotype.items()
            if key not in NON_INHERITED_PHENOTYPE_KEYS
            and authored_phenotype.get(key) != value
        }
        if changed:
            overrides[cast_id] = changed
    if not overrides:
        return resolved

    projected_ages = []
    touched = False
    for age in resolved.ages:
        changed_fields = overrides.get(age.cast_id)
        physiological = dict(age.physiological or {})
        if not changed_fields or not physiological:
            projected_ages.append(age)
            continue
        authored_phenotype = authored_phenotypes.get(age.cast_id) or {}
        updated = dict(physiological)
        for key, value in changed_fields.items():
            if key not in physiological:
                # The age does not describe this trait at all; adding it would
                # invent detail the vendor never authored for this period.
                continue
            if physiological[key] != authored_phenotype.get(key):
                # A real age-specific difference — a child's hair is not the
                # adult's. The edit must not flatten it.
                continue
            updated[key] = value
        if updated != physiological:
            projected_ages.append(age.model_copy(update={"physiological": updated}))
            touched = True
        else:
            projected_ages.append(age)

    if not touched:
        return resolved
    return resolved.model_copy(update={"ages": projected_ages})


__all__ = ["apply_identity_projection", "NON_INHERITED_PHENOTYPE_KEYS"]
