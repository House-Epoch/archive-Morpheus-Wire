"""Give every agent design note a link to its exact prompt, both copies.

The vault holds two notes per agent and they answer different questions:

    Story Atom v1.5/<agent>.md            WHY the lens is shaped this way
    Story Atom v1.5/prompts/<agent>.md    WHAT it is actually sent, verbatim

The prompt notes link out to the design notes. Nothing linked back, so the whole
`prompts/` folder was unreachable by following links — orphaned in Obsidian's
graph and effectively invisible.

The design notes have twins at `agent_prompts/notes/<agent>.md` that must stay
content-identical, so the line is written into both. That is safe: nothing under
`notes/` is ever sent to a model — only `roles/` and `examples/` reach a payload —
and the notes already carry wikilinks throughout.

Idempotent. Run it again after adding an agent.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NOTES = REPO / "agent_prompts" / "notes"
VAULT = Path(
    r"C:\Users\thriv\Documents\Project Box\0.creation engine"
    r"\Creation Engine\06_planning\Story Atom v1.5"
)
PROMPTS = VAULT / "prompts"

MARKER = "> **The prompt itself:**"


def line_for(agent: str) -> str:
    return (
        f"{MARKER} [[prompts/{agent}|what this lens is actually sent]] — the role "
        f"prompt verbatim, its scope overlays, its worked example, and which "
        f"registries reach it in which segment. This note says why; that one says "
        f"what.\n"
    )


def insert(text: str, agent: str) -> str | None:
    """Put the link straight after the H1. None if it is already there."""
    if MARKER in text:
        return None
    lines = text.splitlines(keepends=True)
    for i, ln in enumerate(lines):
        if ln.startswith("# "):
            rest = lines[i + 1:]
            # Skip the blank line the H1 is followed by, so the link sits
            # directly under the title rather than after the first callout.
            j = 0
            while j < len(rest) and rest[j].strip() == "":
                j += 1
            head = lines[: i + 1] + ["\n", line_for(agent), "\n"]
            return "".join(head + rest[j:])
    return None  # no H1 — leave it alone rather than guessing


def main() -> None:
    if not PROMPTS.is_dir():
        raise SystemExit(f"no prompts folder at {PROMPTS}")

    have_prompt = {p.stem for p in PROMPTS.glob("*_agent.md")}
    print(f"prompt notes on disk: {len(have_prompt)}")

    done, skipped, owed = 0, 0, []
    for note in sorted(NOTES.glob("*_agent.md")):
        agent = note.stem
        if agent not in have_prompt:
            owed.append(agent)
            continue

        for path in (note, VAULT / f"{agent}.md"):
            if not path.is_file():
                print(f"  !! missing {path}")
                continue
            text = path.read_text(encoding="utf-8")
            new = insert(text, agent)
            if new is None:
                skipped += 1
                continue
            path.write_text(new, encoding="utf-8")
            done += 1

    print(f"linked {done} files, {skipped} already had it")
    if owed:
        print(f"no prompt note yet, left alone: {', '.join(owed)}")

    # The twins have to match or the next content-identity check fails.
    bad = []
    for note in sorted(NOTES.glob("*_agent.md")):
        twin = VAULT / f"{note.stem}.md"
        if twin.is_file() and twin.read_text(encoding="utf-8") != note.read_text(
            encoding="utf-8"
        ):
            bad.append(note.stem)
    print(f"twins identical: {'yes' if not bad else 'NO — ' + ', '.join(bad)}")


if __name__ == "__main__":
    main()
