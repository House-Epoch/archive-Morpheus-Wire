"""Segment 8 and the documents that have to agree with it.

These tests exist because of one live failure. `viewer_agent` returned
thirty-nine well-reasoned nodes and every one of them was keyed `vw_id`, so the
runner rejected all thirty-nine with "has no usable `cid`" and wrote nothing.
Nothing errored. The wave reported done, wave 4 read an empty `vw_` namespace,
and the hole was invisible until the run finished.

The cause was two documents in one payload disagreeing about the one key that
decides whether a node exists: segment 7 — the role prompt — called the id
`vw_id` in its "What you emit" table, and segment 8 — the mandate — called it
`cid`. The same disagreement sat in every other node-emitting role prompt in the
system, so every unrun wave was carrying the identical defect.

The fix is upstream, in what the agent is told, and never a fallback in the
reader: an id the store infers is an id no agent wrote, which is exactly the
coercion constraint 1 forbids. So what is checked here is the *documents*.

- Every role prompt's emit table names `cid`, never `<prefix>_id`.
- Every roster agent has a worked example, and the mandate embeds it.
- Every example is in the envelope the runner actually reads, with ids that
  validate against the canon and tags from the closed vocabulary.
- Every field name an example uses appears in that agent's own emit table, so
  the example cannot teach a shape the role prompt does not describe.

No network, no store, no model. These read files off disk and compare them.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.agents.roles import (
    CID_KEY,
    EDGES_KEY,
    HAS_MORE_KEY,
    NODES_KEY,
    PATCHES_KEY,
    MalformedExample,
    PromptSet,
    default_prompts,
    example_document,
    output_mandate,
)
from storyatom.waves.spec import AGENTS, FANOUT_ROSTER_THEN_EACH, PATCHES

PROMPTS = default_prompts()

# Envelope keys the mandate names for every agent. They are exempt from the
# "must appear in the emit table" check because they are segment 8's vocabulary
# rather than the role prompt's — that is the whole point of the split.
ENVELOPE_NODE_KEYS = frozenset({CID_KEY, "tags", "body", EDGES_KEY})
ENVELOPE_TOP_KEYS = frozenset({NODES_KEY, EDGES_KEY, PATCHES_KEY, HAS_MORE_KEY})

# The tag namespaces canon leaves open-valued. Everything else in TAG_VOCABULARY
# is closed and a value outside it is a defect in the example.
OPEN_TAG_NAMESPACES = frozenset({"grain", "lane", "authored_by", "locked"})

# `references[]` and `orbital{}` in a table are the field `references` and the
# field `orbital`; the brackets say what shape it holds, not what it is called.
_TOKEN = re.compile(r"`([^`]+)`")


def emit_section(agent: str) -> str:
    """The emit contract: mint/patch rules and field tables, not the example.

    `2_emit.md` opens with OUTPUT ONLY, then `## What you emit`, naming rules,
    `## You mint` / `## You patch`, and `## Structure` (field tables). The
    contract runs until `## A worked answer`. Fenced JSON is dropped so an
    example cannot satisfy "this field is named in the table" by naming itself.
    """
    path = PROMPTS.emit_path(agent)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not text:
        text = PROMPTS.role_text(agent) or ""
    out: list[str] = []
    inside = False
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            # Dropped rather than kept: a fence is three backticks, and leaving
            # one in makes every later `token` pair across the block instead of
            # around a word. The worked JSON inside a fence is illustration, and
            # the field names in it are in the table above it anyway.
            fenced = not fenced
            continue
        if fenced:
            continue
        if line.startswith("## "):
            title = line.strip().lower()
            if title.startswith("## a worked answer"):
                break
            if not inside:
                inside = title.startswith("## what you emit")
                continue
        if inside:
            out.append(line)
    return "\n".join(out)


def emit_names(agent: str) -> set[str]:
    """Every backticked token in that section, with list/object markers stripped."""
    names: set[str] = set()
    for token in _TOKEN.findall(emit_section(agent)):
        names.add(token.strip().rstrip("[]{}"))
    return names


def declared_open_tag_namespaces(agent: str) -> set[str]:
    """`chr/<id>` in the emit table names the open tag namespace `chr`."""
    named = {name.split("/", 1)[0] for name in emit_names(agent) if "/" in name}
    return OPEN_TAG_NAMESPACES | named


def node_field_tables(agent: str) -> str:
    """Markdown tables that describe a node or patch record (they name `cid`).

    Envelope tables name `has_more` beside `nodes[]` / `patches[]`. That is
    the right place for the run flag. The defect is a `| `has_more` |` row
    sitting next to `cid` in the record table.
    """
    tables: list[str] = []
    current: list[str] = []
    for line in emit_section(agent).splitlines():
        if line.startswith("|"):
            current.append(line)
            continue
        if current:
            tables.append("\n".join(current))
            current = []
    if current:
        tables.append("\n".join(current))
    return "\n\n".join(
        table for table in tables if f"| `{CID_KEY}` |" in table
    )


def load(agent: str) -> dict[str, Any]:
    raw = example_document(agent)
    if raw is None:
        raise FileNotFoundError(PROMPTS.emit_path(agent))
    return json.loads(raw)


def llm_agents() -> list[str]:
    """Roster agents that return model JSON. Wave 8 has no agent."""
    return sorted(AGENTS)


def node_agents() -> list[str]:
    return sorted(
        name
        for name, spec in AGENTS.items()
        if spec.emits != PATCHES
    )


def patch_agents() -> list[str]:
    return sorted(n for n, s in AGENTS.items() if s.emits == PATCHES)


class EmitSliceReadsTheContract(unittest.TestCase):
    """The slice used to stop at the next `##` and never reach the field table."""

    def test_the_slice_reaches_the_field_table(self) -> None:
        self.assertIn("sound", emit_names("sfx_agent"))
        self.assertIn("video_acting_plan_v2", emit_names("video_performance_agent"))

    def test_every_emit_opens_with_json_only_demand(self) -> None:
        needle = "Output only correct, syntax-parsable JSON of this demanded output"
        for agent in llm_agents():
            with self.subTest(agent=agent):
                text = PROMPTS.emit_path(agent).read_text(encoding="utf-8")
                self.assertTrue(
                    text.lstrip().startswith("# OUTPUT ONLY"),
                    f"{agent} emit must open with # OUTPUT ONLY",
                )
                self.assertIn(needle, text)


class RolePromptsNameCid(unittest.TestCase):
    """Segment 7 must not call the id anything segment 8 does not."""

    def test_no_emit_table_row_is_keyed_prefix_id(self) -> None:
        # The exact defect: a table row whose key column is `vw_id`. The agent
        # writes the key the table shows it, and it is the wrong one.
        offenders: list[str] = []
        for agent, spec in AGENTS.items():
            section = emit_section(agent)
            for prefix in spec.namespaces:
                row = f"| `{prefix}id` |"
                if row in section:
                    offenders.append(f"{agent}: emit table has a row keyed `{prefix}id`")
        self.assertEqual(
            offenders,
            [],
            "a role prompt's emit table names an id key the runner does not read; "
            "the runner requires `cid` and writes nothing without it",
        )

    def test_every_node_agent_emit_section_names_cid(self) -> None:
        for agent in node_agents():
            with self.subTest(agent=agent):
                self.assertIn(
                    CID_KEY,
                    emit_names(agent),
                    f"{agent}'s emit section never names `{CID_KEY}`, so nothing in "
                    f"segment 7 tells it the key its nodes are stored under",
                )

    def test_every_patch_agent_emit_section_names_its_own_field(self) -> None:
        # A wave-7 lens whose table lists `positions`, `facing`, `eyelines` and
        # owns the single field `position` writes a patch per key and has every
        # one refused. The section has to name the field it may actually write.
        for agent in patch_agents():
            names = emit_names(agent)
            with self.subTest(agent=agent):
                for field in AGENTS[agent].patch_fields:
                    self.assertIn(
                        field,
                        names,
                        f"{agent} may only patch {AGENTS[agent].patch_fields} and its "
                        f"emit section never names `{field}`",
                    )

    def test_every_output_mandate_binds_existing_registry_identity_exactly(self) -> None:
        for agent in sorted(AGENTS):
            mandate = output_mandate(agent)
            with self.subTest(agent=agent):
                self.assertIn("Existing names, CIDs and tags are identity", mandate)
                self.assertIn("exactly, byte-for-byte", mandate)
                self.assertIn("never turn it into `cast_a_qiao`", mandate)
                self.assertIn("never infer a replacement", mandate)
                self.assertIn("You own every identity error in your answer", mandate)
                self.assertIn("mandatory completion audit", mandate)

    def test_error_owning_role_prompts_require_set_closure(self) -> None:
        """Closure obligations survive in emit Structure / Naming after the strip."""
        states = PROMPTS.emit_path("states_agent").read_text(encoding="utf-8")
        props = PROMPTS.emit_path("prop_agent").read_text(encoding="utf-8")
        frames = PROMPTS.emit_path("frame_agent").read_text(encoding="utf-8")
        clips = PROMPTS.emit_path("clip_planner_agent").read_text(encoding="utf-8")

        self.assertIn("byte-for-byte", states)
        self.assertIn("cast_id", states)
        self.assertIn("every top-level `mode_` appears in exactly", props)
        self.assertIn("`container_id`", frames)
        self.assertIn("`delivery_order`", frames)
        self.assertIn("`prop_state`", clips)
        self.assertIn("`frames[]`", clips)


class ExamplesExist(unittest.TestCase):
    def test_every_roster_agent_has_an_example(self) -> None:
        missing = [a for a in llm_agents() if PROMPTS.example_document(a) is None]
        self.assertEqual(
            missing,
            [],
            "the three agents that had examples in the live run were the three with "
            "the fewest envelope problems; an agent with none is being asked to infer "
            "the shape from prose",
        )

    def test_every_example_parses(self) -> None:
        for agent in llm_agents():
            with self.subTest(agent=agent):
                self.assertIsInstance(example_document(agent), str)

    def test_a_malformed_example_raises_and_names_the_path(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            emit = root / "agents" / "viewer_agent"
            emit.mkdir(parents=True)
            (emit / "2_emit.md").write_text(
                "## A worked answer — `viewer_agent`\n\n```json\n{\"nodes\": [\n```\n",
                encoding="utf-8",
            )
            broken = PromptSet(prompts_dir=root)
            with self.assertRaises(MalformedExample) as caught:
                broken.example_document("viewer_agent")
            self.assertIn("2_emit.md", str(caught.exception))


class ExampleEnvelopes(unittest.TestCase):
    def test_no_worked_example_declares_an_unfinished_job(self) -> None:
        """`has_more: false` in every example that still carries the flag.

        The flag used to mean *ask me again*, and an example ending `true` was
        showing a legal shape. There is no second call now: `true` records
        against the run that the agent did not finish its job. Viewer Agent has
        no continuation flag at all; its example must omit it rather than teach
        an emergency exit.
        """
        for agent in llm_agents():
            with self.subTest(agent=agent):
                doc = load(agent)
                if agent == "viewer_agent":
                    self.assertNotIn(HAS_MORE_KEY, doc)
                    continue
                self.assertIs(
                    doc.get(HAS_MORE_KEY),
                    False,
                    f"{agent}'s worked example says it did not finish",
                )

    def test_node_examples_return_a_nodes_list(self) -> None:
        for agent in node_agents():
            with self.subTest(agent=agent):
                doc = load(agent)
                self.assertIsInstance(doc.get(NODES_KEY), list, NODES_KEY)
                if agent == "viewer_agent":
                    self.assertNotIn(HAS_MORE_KEY, doc)
                else:
                    self.assertIsInstance(doc.get(HAS_MORE_KEY), bool, HAS_MORE_KEY)

    def test_cast_example_teaches_complete_renderer_identity(self) -> None:
        nodes = load("cast_agent")[NODES_KEY]
        cast_nodes = [node for node in nodes if str(node.get("cid") or "").startswith("cast_")]
        self.assertTrue(cast_nodes)
        for node in cast_nodes:
            with self.subTest(cid=node["cid"]):
                self.assertIsInstance(node.get("description"), str)
                self.assertTrue(node["description"].strip())
                self.assertIn(node.get("primary_age_id"), node.get("ages") or [])
                self.assertRegex(str(node.get("genotype") or ""), r"^spc_[a-z0-9_]+$")

    def test_states_example_teaches_exact_multitoken_parent_bindings(self) -> None:
        states = load("states_agent")[NODES_KEY]
        self.assertTrue(states)
        for state in states:
            with self.subTest(cid=state["cid"]):
                self.assertEqual(state["cast_id"], "cast_ren_harbourmaster")
                self.assertEqual(state["age_id"], "age_ren_harbourmaster_adult")
                self.assertTrue(state["cid"].startswith("state_ren_harbourmaster_"))

    def test_every_node_carries_a_usable_cid(self) -> None:
        # Verbatim the runner's own test: `_write_nodes` refuses anything else.
        for agent in node_agents():
            for index, node in enumerate(load(agent)[NODES_KEY]):
                with self.subTest(agent=agent, index=index):
                    self.assertIsInstance(node, dict)
                    cid = node.get(CID_KEY)
                    self.assertIsInstance(
                        cid, str, f"{agent} nodes[{index}] has no `{CID_KEY}`"
                    )
                    self.assertTrue(cid.strip())

    def test_patch_examples_return_patches_with_cid_field_and_value(self) -> None:
        for agent in patch_agents():
            doc = load(agent)
            self.assertIsInstance(doc.get(PATCHES_KEY), list, agent)
            self.assertIsInstance(doc.get(HAS_MORE_KEY), bool, agent)
            for index, patch in enumerate(doc[PATCHES_KEY]):
                with self.subTest(agent=agent, index=index):
                    self.assertIsInstance(patch.get(CID_KEY), str)
                    self.assertIsInstance(patch.get("field"), str)
                    self.assertIn("value", patch, "an absent value is not an empty one")

    def test_patch_fields_are_fields_the_lens_owns(self) -> None:
        for agent in patch_agents():
            owned = AGENTS[agent].patch_fields
            for patch in load(agent)[PATCHES_KEY]:
                with self.subTest(agent=agent, field=patch["field"]):
                    self.assertIn(
                        patch["field"],
                        owned,
                        f"{agent} owns {owned}; a patch on any other field is refused "
                        f"because four lenses write these nodes in parallel",
                    )

    def test_no_top_level_node_key_is_an_id_by_another_name(self) -> None:
        # The defect itself, guarded directly. A nested `id` — the lettering
        # style on a panel's dialogue entry — is legitimate; a node-level one is
        # the node claiming an identity the store will never read.
        for agent in node_agents():
            forbidden = {f"{p}id" for p in AGENTS[agent].namespaces} | {"id"}
            for node in load(agent)[NODES_KEY]:
                stray = sorted(set(node) & forbidden)
                with self.subTest(agent=agent, cid=node[CID_KEY]):
                    self.assertEqual(
                        stray,
                        [],
                        f"{agent} writes {stray} beside `{CID_KEY}`; that spelling is "
                        f"what cost the live run an entire wave",
                    )


def walk_nested(value: Any, path: str = "") -> Any:
    """Every dict inside a node's field values, with the path that reached it.

    The node itself is not yielded — `edges` are not either, because an edge is
    the envelope's own shape and `to`/`type`/`evidence` are not identity claims.
    """
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            yield from walk_nested(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk_nested(item, f"{path}[{index}]")


class OneBindingShapePerNodeFamily(unittest.TestCase):
    """A node family is a peer node or an embedded value, and never both.

    `beat_agent` cost a live run this exact question. Its role prompt said
    "beats, in order, each holding events" and gave `events[]` as "the `evt_`
    atoms below", while the worked example made `events` a list of ids and each
    `evt_` a peer node. The model chose the prose: 291 event objects nested
    inside their beats, keyed `evt_id`, and **zero** `evt_` nodes written,
    because the runner walks top-level `nodes[]` and nothing else. Wave 6 then
    composed frames against an empty event registry, and every call in the
    fan-out reported `problems: []`.

    So the shape is settled in one direction — a node family the agent mints is
    referenced by **id** and written as a **peer** — and these are what stop a
    role prompt and its own worked example from drifting apart again. Checking
    syntax, identity uniqueness and declared shape is enforcing the protocol,
    not judging content: nothing here reads what an example says, only whether
    the id it references exists as a node beside it.
    """

    def test_ids_referenced_in_a_collection_have_peer_nodes(self) -> None:
        # The half that fails silently downstream. A beat naming three `evt_`
        # ids and writing one is two frames' worth of pictures composed against
        # a moment nothing declares — and the call reports clean either way.
        for agent in node_agents():
            nodes = load(agent)[NODES_KEY]
            peers = {node[CID_KEY] for node in nodes}
            own = AGENTS[agent].namespaces
            for node in nodes:
                for key, value in node.items():
                    if key in (CID_KEY, EDGES_KEY, "tags"):
                        continue
                    referenced = [value] if isinstance(value, str) else value
                    if not isinstance(referenced, list):
                        continue
                    for item in referenced:
                        if not isinstance(item, str):
                            continue
                        if not any(item.startswith(prefix) for prefix in own):
                            continue
                        with self.subTest(agent=agent, cid=node[CID_KEY], key=key):
                            self.assertIn(
                                item,
                                peers,
                                f"{agent}'s `{key}` names {item!r}, which this agent "
                                f"mints, and no node in the same response declares it",
                            )

    def test_every_owned_node_is_named_by_the_peer_that_owns_it(self) -> None:
        """The mirror, and the half that leaves an orphan in the graph.

        An `evt_` nobody's `events[]` names is an event nothing walking down
        from a scene will ever reach — written, counted, and unreachable. Only
        the four families where an agent mints both halves are checked: `age_`
        under `cast_`, `evt_` under `beat_`, `mode_` under `prop_`, `subloc_`
        under `loc_`. Where the owner belongs to another agent — a `beat_` under
        its `scene_`, a `state_` under its `cast_` — the owner is not in this
        response and no peer here could name it.
        """
        for agent in node_agents():
            nodes = load(agent)[NODES_KEY]
            own = AGENTS[agent].namespaces
            named: set[str] = set()
            for node in nodes:
                for key, value in node.items():
                    if key in (CID_KEY, EDGES_KEY, "tags"):
                        continue
                    for item in value if isinstance(value, list) else [value]:
                        if isinstance(item, str):
                            named.add(item)
            for node in nodes:
                namespace = canon.namespace_for(node[CID_KEY])
                owner_prefix = namespace.owner_prefix if namespace else None
                if owner_prefix is None or owner_prefix not in own:
                    continue
                with self.subTest(agent=agent, cid=node[CID_KEY]):
                    self.assertIn(
                        node[CID_KEY],
                        named,
                        f"{agent} writes {node[CID_KEY]} and no `{owner_prefix}` node "
                        f"beside it names the id; it reaches the graph with nothing "
                        f"pointing at it",
                    )

    def test_no_nested_object_claims_a_node_identity(self) -> None:
        """The 291-event shape, guarded directly.

        A nested object keyed `cid` or `<own prefix>_id` is a node written
        somewhere the runner does not look. A nested `id` is not — a panel's
        dialogue entry and a faction's member entry are *references* with one
        fact attached, and `id` is how they say so. Another agent's
        `<prefix>_id` — a cut's shot naming its `chr_id` — is a reference too,
        because a namespace this agent cannot mint in is one it cannot be
        claiming to declare.
        """
        for agent in node_agents():
            forbidden = {CID_KEY} | {f"{p}id" for p in AGENTS[agent].namespaces}
            for node in load(agent)[NODES_KEY]:
                fields = {k: v for k, v in node.items() if k not in (CID_KEY, EDGES_KEY)}
                for path, nested in walk_nested(fields):
                    stray = sorted(set(nested) & forbidden)
                    with self.subTest(agent=agent, cid=node[CID_KEY], path=path):
                        self.assertEqual(
                            stray,
                            [],
                            f"{agent} nests an object at `{path}` keyed {stray}; the "
                            f"runner walks top-level `{NODES_KEY}` only, so that "
                            f"object is written nowhere and reports nothing",
                        )

    def test_the_control_flag_appears_once_at_the_top_level(self) -> None:
        # `has_more` is the run's flag, not a field. Three role prompts carried
        # it as a row in their node table, which is one document telling the
        # agent to put a top-level key on every node it writes.
        for agent in llm_agents():
            doc = load(agent)
            with self.subTest(agent=agent):
                if agent == "viewer_agent":
                    self.assertNotIn(HAS_MORE_KEY, doc)
                else:
                    self.assertIn(HAS_MORE_KEY, doc)
            for node in doc.get(NODES_KEY, []) + doc.get(PATCHES_KEY, []):
                with self.subTest(agent=agent, cid=node.get(CID_KEY)):
                    self.assertNotIn(
                        HAS_MORE_KEY,
                        node,
                        f"{agent} carries `{HAS_MORE_KEY}` on a node as well as at the "
                        f"top level; the run flag has one place and this is not it",
                    )

    def test_no_emit_table_lists_the_control_flag_as_a_node_field(self) -> None:
        # Guarded in the document rather than only in the example, because the
        # example is what a strong model copies and the table is what a cheap
        # one reads. A `| `has_more` |` row sits inside the node table it is
        # printed in, and there is no other way to read it.
        offenders = [
            agent
            for agent in sorted(AGENTS)
            if f"| `{HAS_MORE_KEY}` |" in node_field_tables(agent)
        ]
        self.assertEqual(
            offenders,
            [],
            "an emit table lists the run flag as a row beside the node's own fields; "
            "it belongs beside `nodes[]`, once, and prose is where it gets explained",
        )


class ExampleIds(unittest.TestCase):
    def test_every_cid_validates_against_the_canon(self) -> None:
        for agent in node_agents():
            for node in load(agent)[NODES_KEY]:
                cid = node[CID_KEY]
                with self.subTest(agent=agent, cid=cid):
                    self.assertEqual(canon.validate(cid), [])

    def test_every_cid_is_in_a_namespace_this_agent_mints(self) -> None:
        for agent in node_agents():
            allowed = AGENTS[agent].namespaces
            for node in load(agent)[NODES_KEY]:
                cid = node[CID_KEY]
                namespace = canon.namespace_for(cid)
                with self.subTest(agent=agent, cid=cid):
                    self.assertIsNotNone(namespace)
                    self.assertIn(
                        namespace.prefix,
                        allowed,
                        f"{agent} mints {allowed}; an id outside them is stored in a "
                        f"namespace it does not own and it dangles",
                    )

    def test_an_owned_example_id_names_a_parent_the_example_declares(self) -> None:
        """The one fault `canon.validate` cannot see, guarded where it starts.

        `subloc_sunroot_shelf` is lowercase, well-formed, carries an owner
        segment and a slug, and passes every string check there is — because no
        string can know that *sunroot* is not a location. What it says is *the
        shelf belonging to `loc_sunroot`*, and nothing declares one. The live
        run minted ten sub-locations that way and every one of them resolved to
        nothing for the whole run.

        So the check is against the graph rather than the grammar: split the id
        on the parents the example itself declares, and require the parent to be
        one of them. Only families where the owner is minted by the same agent
        can be checked here — a `state_` under its `cast_` has no peer in
        `states_agent`'s own response to be checked against.

        This guards the worked example, which is what an agent copies. A wrong
        example is the one document that teaches the fault rather than reporting
        it.
        """
        for agent in node_agents():
            cids = [node[CID_KEY] for node in load(agent)[NODES_KEY]]
            declared = set(cids)
            own = AGENTS[agent].namespaces
            for cid in cids:
                namespace = canon.namespace_for(cid)
                if namespace is None or namespace.owner_prefix is None:
                    continue
                if namespace.owner_prefix not in own:
                    continue
                slugs = frozenset(
                    other[len(namespace.owner_prefix):]
                    for other in declared
                    if other.startswith(namespace.owner_prefix)
                )
                parsed = canon.parse(cid, owner_slugs=slugs)
                with self.subTest(agent=agent, cid=cid):
                    self.assertIsNotNone(parsed)
                    self.assertIn(
                        parsed.owner_cid,
                        declared,
                        f"{agent}'s example mints {cid}, which names "
                        f"`{parsed.owner_cid}` as its owner and declares no such "
                        f"node. The id is well-formed and points at nothing — copy "
                        f"the owner segment off the parent's declared cid rather "
                        f"than slugifying the child's own name",
                    )

    def test_patch_targets_are_ids_that_parse(self) -> None:
        for agent in patch_agents():
            for patch in load(agent)[PATCHES_KEY]:
                cid = patch[CID_KEY]
                with self.subTest(agent=agent, cid=cid):
                    self.assertEqual(canon.validate(cid), [])


class ExampleTags(unittest.TestCase):
    def test_every_tag_namespace_is_in_the_vocabulary(self) -> None:
        for agent in node_agents():
            for node in load(agent)[NODES_KEY]:
                for namespace in node.get("tags", {}):
                    with self.subTest(agent=agent, namespace=namespace):
                        self.assertTrue(
                            namespace in canon.TAG_VOCABULARY
                            or namespace in declared_open_tag_namespaces(agent),
                            f"{namespace!r} is not a tag namespace canon declares",
                        )

    def test_every_closed_tag_value_is_in_its_vocabulary(self) -> None:
        for agent in node_agents():
            for node in load(agent)[NODES_KEY]:
                for namespace, value in node.get("tags", {}).items():
                    if namespace not in canon.TAG_VOCABULARY:
                        continue
                    with self.subTest(agent=agent, tag=f"{namespace}/{value}"):
                        self.assertIn(value, canon.TAG_VOCABULARY[namespace])

    def test_wave_and_authored_by_tags_match_the_roster(self) -> None:
        # A tag is how a claim is found later. One that names the wrong wave or
        # the wrong author is a worked example teaching a lie about provenance.
        for agent in node_agents():
            spec = AGENTS[agent]
            for node in load(agent)[NODES_KEY]:
                tags = node.get("tags", {})
                if not tags:
                    continue
                with self.subTest(agent=agent, cid=node[CID_KEY]):
                    self.assertEqual(tags.get("wave"), spec.wave)
                    self.assertEqual(tags.get("authored_by"), agent)
                    self.assertEqual(tags.get("kind"), spec.kind)


class ExampleFieldsMatchTheRolePrompt(unittest.TestCase):
    """An example may not teach a key the role prompt never described."""

    def test_node_field_names_appear_in_the_emit_section(self) -> None:
        for agent in node_agents():
            names = emit_names(agent)
            for node in load(agent)[NODES_KEY]:
                for key in node:
                    if key in ENVELOPE_NODE_KEYS:
                        continue
                    with self.subTest(agent=agent, key=key):
                        self.assertIn(
                            key,
                            names,
                            f"{agent}'s example writes `{key}` and its emit section "
                            f"never names it",
                        )

    def test_extra_top_level_keys_appear_in_the_emit_section(self) -> None:
        # `roster` on dlgx_agent, `logline` on narrative_agent: real keys the
        # mandate keeps verbatim, and each one has to be described somewhere the
        # agent reads or it is a shape nobody asked for.
        for agent in node_agents():
            names = emit_names(agent)
            for key in load(agent):
                if key in ENVELOPE_TOP_KEYS:
                    continue
                with self.subTest(agent=agent, key=key):
                    self.assertIn(key, names)

    def test_patch_value_keys_appear_in_the_emit_section(self) -> None:
        for agent in patch_agents():
            names = emit_names(agent)
            for patch in load(agent)[PATCHES_KEY]:
                value = patch["value"]
                if not isinstance(value, dict):
                    continue
                for key in value:
                    with self.subTest(agent=agent, key=key):
                        self.assertIn(
                            key,
                            names,
                            f"{agent}'s example puts `{key}` inside its patch value "
                            f"and its emit section never names it",
                        )


class RolePromptsDescribeTheFanOutTheyHave(unittest.TestCase):
    """A prompt may not offer a shape the runner has no way to select.

    `cast_agent` described a roster-then-per-cast mode for a large cast and its
    row is `fanout: none`. Nothing could ever put it in that mode: the ask for a
    lens with no fan-out says *this is your only call*, and no shape in the
    roster turns a fan-out on from a count. So the prompt held a conditional
    whose condition was never stated — and an agent that guessed it was in the
    roster shape would have returned tiers and no bodies, with nothing coming
    back for the bodies, because one call per target is the whole of the loop.

    Checked on the phrase both roster prompts use to name the shape. A prompt is
    prose and this cannot read all of it; what it can do is stop the one sentence
    that promises a second call to an agent that will not get one.
    """

    def test_only_a_roster_agent_describes_a_roster_call(self) -> None:
        for agent in sorted(AGENTS):
            if AGENTS[agent].fanout == FANOUT_ROSTER_THEN_EACH:
                continue
            text = (PROMPTS.role_text(agent) or "").lower()
            with self.subTest(agent=agent):
                self.assertNotIn(
                    "roster call",
                    text,
                    f"{agent} fans out {AGENTS[agent].fanout!r} and its role prompt "
                    f"describes a roster call. Nothing dispatches one, so the mode is "
                    f"unreachable and the agent is reading a branch it can only take "
                    f"by guessing",
                )


class MandateCarriesTheExample(unittest.TestCase):
    def test_the_mandate_embeds_the_example_verbatim(self) -> None:
        for agent in llm_agents():
            with self.subTest(agent=agent):
                mandate = output_mandate(agent)
                self.assertIn(example_document(agent), mandate)
                self.assertIn("A worked answer", mandate)

    def test_the_mandate_names_cid_and_the_consequence_of_omitting_it(self) -> None:
        for agent in llm_agents():
            with self.subTest(agent=agent):
                flat = " ".join(output_mandate(agent).split())
                self.assertIn(f"`{CID_KEY}`", flat)
                if AGENTS[agent].emits == PATCHES:
                    # Node mandates say "not written". Patch mandates say the
                    # write is refused, or that none of the layer's patch is
                    # written — the same consequence, wrapped across lines.
                    self.assertTrue(
                        "not written" in flat
                        or "none of this layer's patch is written" in flat
                        or "refused and reported" in flat,
                        f"{agent}'s patch mandate never says a bad patch is refused",
                    )
                else:
                    self.assertIn("not written", flat)

    def test_the_node_mandate_refuses_this_agents_own_prefix_id(self) -> None:
        # The mandate names the exact wrong spelling rather than a class of
        # them, because the agent reading it has just been shown that spelling
        # in prose one segment earlier. Whitespace is collapsed first: the
        # sentence is wrapped for reading and the wrap point is not the claim.
        for agent in node_agents():
            flat = " ".join(output_mandate(agent).split())
            self.assertIn("spelled exactly that", flat, agent)
            for prefix in AGENTS[agent].namespaces:
                with self.subTest(agent=agent, prefix=prefix):
                    # assertTrue rather than assertIn: the haystack is the whole
                    # mandate and printing it on every failure buries the claim.
                    self.assertTrue(
                        f"`{prefix}id`" in flat,
                        f"{agent}'s mandate never names `{prefix}id` as the wrong "
                        f"spelling, and that is the spelling segment 7 shows it",
                    )

    def test_an_agent_outside_the_roster_gets_no_mandate(self) -> None:
        with self.assertRaises(ValueError):
            output_mandate("assistant_agent")


if __name__ == "__main__":
    unittest.main()
