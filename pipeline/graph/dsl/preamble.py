"""DSL preamble block prepended to every agent prompt (§3.8).

The constant ``DSL_PREAMBLE`` is the verbatim teaching block that every
Morpheus agent receives at the top of its prompt context.  The orchestrator
concatenates it before the agent-specific instructions.
"""

DSL_PREAMBLE = """\
DSL PREAMBLE — Morpheus mechanical-graphing format

Every output you produce must be in this DSL. No prose, no markdown, no
commentary, no code fences. Your entire response is DSL, terminated with
/// on its own line.

NESTING PREFIXES (four total — three containers and one leaf)

  ///   Top-level entity. Owns everything below it until the next ///.
        Example:  ///CAST_BRUCE_WAYNE
  //:   Second-level entity. Child of the nearest ///.
        Example:  //:STATE_BATMAN
  /::   Third-level entity. Child of the nearest //:. Use only when a
        second-level item itself contains a child that owns its own fields.
        Example:  /::KEY_PLOT_WOODY_JEALOUSY
  /:    Field (leaf). Attaches to whichever container is currently open
        (///, //:, or /::).
        Example:  /:gender_male

SCOPE RULE
  A new container at any level closes the open container at its own level
  and at every deeper level. A new //: closes any open /::. A new ///
  closes everything beneath it. Fields stick to the most recently opened
  container.

VALUE CONVENTIONS
  - Tags are UPPER_SNAKE. Values are lower_snake.
  - Spaces inside a value become underscores. Never a literal space.
  - Lists of values on one field are comma-separated outside the value,
    e.g., /:traits_brave,/:traits_haunted.
  - {TAG} or {ID} or {value} in schema templates is a slot the agent
    must fill with a concrete unique identifier or value.
  - /:none is a valid value for any optional field. Prefer /:none over
    omitting the field entirely.

NEVER
  - Never invent a field name not in the schema you receive.
  - Never wrap output in markdown code fences.
  - Never explain what you are about to do — produce DSL only.
  - Never emit prose outside a /:prose_{value} field (beat_writer only).

TERMINATION
  End your output with /// on its own line. If you produce multiple
  top-level records, separate them with blank lines and terminate the
  entire response with a single /// line.
"""
