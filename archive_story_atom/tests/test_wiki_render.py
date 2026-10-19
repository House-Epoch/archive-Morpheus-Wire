"""Wave 8's page — what has to be on it, and what has to stay off it.

The wiki model is checked in `test_wiki_model.py`; this checks the rendering of
it. Four of the assertions are about the same fact from two sides: `dlgx_` is a
separate namespace so that an invented line can be told from a real one, so the
mark that says so must be **on** the page when the store holds an authored line
and **off** it when the store does not. A mark that appears either way says
nothing, and under STRICT its absence is the only proof a reader gets.

The rest are about the boundary. The renderer is handed typed blocks and
dispatches on the type; it parses nothing. So a value carrying a pipe or a middle
dot — the two characters the old boundary used as syntax — has to reach the page
whole, and a block type this module has never met has to print rather than
vanish.

Determinism is the last one. Same model in, same bytes out — no clock in the
body, no set iteration, no sampled document id — because a PDF that differs
between two renders of one store cannot be diffed, and a view nobody can diff
quietly becomes a view nobody checks.

Reading a PDF back needs no third-party parser here: reportlab writes its page
streams Flate-compressed inside ASCII85, both of which are in the standard
library, and the text this file looks for is drawn as literal strings.
"""

from __future__ import annotations

import base64
import re
import shutil
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:  # reportlab is in requirements.txt; the tests say so rather than erroring
    import reportlab  # noqa: F401

    HAS_REPORTLAB = True
except ImportError:  # pragma: no cover - exercised only where it is missing
    HAS_REPORTLAB = False

from storyatom.package.scoped import scoped  # noqa: E402
from storyatom.store import Store  # noqa: E402
from storyatom.wiki.model import build_wiki_model  # noqa: E402

if HAS_REPORTLAB:
    from storyatom.wiki.pdf_render import (  # noqa: E402
        AUTHORED_LABEL,
        SOURCE_LABEL,
        render_wiki_pdf,
    )

RUN = "r_0011"

_STREAM = re.compile(rb"stream\r?\n(.*?)endstream", re.DOTALL)
_LITERAL = re.compile(rb"\((?:\\.|[^()\\])*\)")
_PAGE = re.compile(rb"/Type\s*/Page[^s]")


# --------------------------------------------------------------------------- #
# Reading a PDF back with nothing but the standard library
# --------------------------------------------------------------------------- #

def pdf_streams(data: bytes) -> list[bytes]:
    """Every stream in the file, decoded as far as stdlib filters go.

    A stream this cannot decode is returned as it was found rather than dropped:
    a test that silently skipped the page it could not read would pass on a
    document that had nothing on it.
    """
    found: list[bytes] = []
    for match in _STREAM.finditer(data):
        raw = match.group(1)
        try:
            raw = base64.a85decode(raw, adobe=True)
        except ValueError:
            pass
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
        found.append(raw)
    return found


_ESCAPES = {
    ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t",
    ord("b"): b"\b", ord("f"): b"\f",
    ord("("): b"(", ord(")"): b")", ord("\\"): b"\\",
}


def _unescape(body: bytes) -> bytes:
    """A PDF literal string's own escapes, undone. `\\(`, `\\)` and `\\267` all count."""
    out = bytearray()
    index = 0
    while index < len(body):
        char = body[index]
        if char != 0x5C or index + 1 >= len(body):
            out.append(char)
            index += 1
            continue
        nxt = body[index + 1]
        if nxt in _ESCAPES:
            out += _ESCAPES[nxt]
            index += 2
            continue
        if 0x30 <= nxt <= 0x37:
            digits = bytearray()
            index += 1
            while index < len(body) and 0x30 <= body[index] <= 0x37 and len(digits) < 3:
                digits.append(body[index])
                index += 1
            out.append(int(digits, 8) & 0xFF)
            continue
        out.append(nxt)
        index += 2
    return bytes(out)


def pdf_pages(data: bytes) -> list[str]:
    """Every page's drawn text, in the order the pages were laid out."""
    out: list[str] = []
    for chunk in pdf_streams(data):
        if b"Tj" not in chunk and b"TJ" not in chunk:
            continue
        out.append(
            " ".join(
                _unescape(literal.group(0)[1:-1]).decode("cp1252", "replace")
                for literal in _LITERAL.finditer(chunk)
            )
        )
    return out


def pdf_text(data: bytes) -> str:
    return "\n".join(pdf_pages(data))


def page_count(data: bytes) -> int:
    return len(_PAGE.findall(data))


# --------------------------------------------------------------------------- #
# One store, rendered
# --------------------------------------------------------------------------- #

@unittest.skipUnless(HAS_REPORTLAB, "reportlab is not installed")
class RenderCase(unittest.TestCase):
    """A store small enough to reason about and wide enough to exercise the page.

    Windows keeps a lock on an open SQLite file, so the store is closed before
    its directory is removed — a leaked connection has to fail in teardown rather
    than in the assertion that matters.
    """

    authored = True
    scope: str | None = "film"
    #: The run's own record of itself, handed to the model and to the renderer —
    #: the same fact sheet reaching both, exactly as `package.render` hands it.
    meta: dict[str, Any] = {}

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-pdf-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        _populate(self.store, authored=self.authored)
        self.model = build_wiki_model(
            scoped(self.store, self.scope),
            scope=self.scope,
            usage=_usage(),
            total_rows=120,
            meta=self.meta,
        )

    def render(self, name: str = "wiki.pdf", **kwargs: Any) -> bytes:
        kwargs.setdefault("meta", self.meta)
        dest = render_wiki_pdf(self.model, self.dir / name, **kwargs)
        return dest.read_bytes()


class TheDocument(RenderCase):

    def test_a_pdf_is_produced(self) -> None:
        data = self.render()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 2000)

    def test_it_runs_to_more_than_one_page(self) -> None:
        """A cover, a contents and seven parts cannot share a sheet."""
        self.assertGreater(page_count(self.render()), 1)

    def test_the_cover_names_the_medium_large_and_the_run_beneath_it(self) -> None:
        """One project makes four of these files. Page one has to tell them apart."""
        model = build_wiki_model(
            scoped(self.store, self.scope),
            scope=self.scope,
            meta={
                "piece": "Harbour",
                "project_id": "harbour",
                "freedom": "balanced",
                "run": RUN,
                "date": "2026-08-08T22:33:40+00:00",
                "frame_budget": 40,
            },
            usage={
                "totals": {
                    "calls": 10,
                    "input_tokens": 1000,
                    "output_tokens": 200,
                    "total_cost_usd": 0.12,
                    "currency": "USD",
                },
                "by_model": {
                    "grok-4.3": {
                        "calls": 8,
                        "input_tokens": 800,
                        "output_tokens": 150,
                        "total_cost_usd": 0.10,
                    },
                    "deepseek-v4-flash": {
                        "calls": 2,
                        "input_tokens": 200,
                        "output_tokens": 50,
                        "total_cost_usd": 0.02,
                    },
                },
            },
        )
        dest = render_wiki_pdf(model, self.dir / "named.pdf")
        cover = pdf_pages(dest.read_bytes())[0]
        for fact in (
            "Harbour",
            "FILM",
            "balanced",
            RUN,
            "2026-08-08",
            "DASH BRIEF",
            "Options selected",
            "Node types",
            "tree skeleton",
            "Estimated provider cost",
            "grok-4.3",
            "deepseek-v4-flash",
            "$0.12",
        ):
            self.assertIn(fact, cover, f"the cover never names {fact!r}")

    def test_the_cover_names_the_other_cuts_this_project_holds(self) -> None:
        cover = pdf_pages(self.render())[0]
        self.assertIn("comic", cover)
        self.assertIn("film", cover)

    def test_a_fact_the_caller_did_not_supply_is_said_out_loud(self) -> None:
        """A blank where the freedom tier goes reads like a run that had none."""
        self.assertIn("not recorded", pdf_text(self.render()))

    def test_the_contents_lists_the_parts(self) -> None:
        text = pdf_text(self.render())
        for part in (
            "Where this run stands",
            "The piece",
            "The record",
            "The package bundles",
        ):
            self.assertIn(part, text)

    def test_package_bundles_have_glossary_and_leaf_headers(self) -> None:
        """Part Seven: three passes (IMAGE → VIDEO → DIALOGUE) + click-through glossary."""
        text = pdf_text(self.render())
        self.assertIn("Package glossary", text)
        self.assertIn("IMAGE", text)
        self.assertIn("VIDEO", text)
        self.assertTrue("DIALOGUE" in text or "SOUND" in text)
        # Pass order: IMAGE batch appears before VIDEO before DIALOGUE/SOUND.
        i_img = text.find("IMAGE")
        i_vid = text.find("VIDEO")
        i_dlg = text.find("DIALOGUE")
        if i_dlg < 0:
            i_dlg = text.find("SOUND")
        self.assertGreater(i_img, 0)
        self.assertGreater(i_vid, i_img)
        self.assertGreater(i_dlg, i_vid)
        data = self.render("packages.pdf")
        self.assertIn(b"/Dest", data)

    def test_the_piece_comes_before_the_reference_behind_it(self) -> None:
        """The organising principle: the cut first, the registries after it."""
        pages = pdf_pages(self.render())
        piece = next(i for i, p in enumerate(pages) if "The cut" in p)
        company = next(i for i, p in enumerate(pages) if "The company and the world" in p and i > 2)
        self.assertLess(piece, company)

    def test_coordinates_are_set_in_the_form_the_grammar_spells(self) -> None:
        """`intake.span` owns the shape; the page prints what it spells."""
        self.assertIn("(r0011-r0018)", pdf_text(self.render()))

    def test_the_invoice_reaches_the_page_per_wave_and_per_agent(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("wave 1", text)
        self.assertIn("dialogue_agent", text)
        # The cached share as a percentage, beside the tokens rather than
        # derived from two other columns — and split by the model, not read back
        # out of an English sentence here.
        self.assertIn("50.0%", text)

    def test_provenance_is_printed_even_where_it_would_read_as_a_score(self) -> None:
        self.assertIn("What the source did not supply", pdf_text(self.render()))

    def test_two_renders_of_one_model_are_byte_identical(self) -> None:
        """No clock in the body, no sampled document id, no set iteration."""
        self.assertEqual(self.render("one.pdf"), self.render("two.pdf"))

    def test_a_malformed_id_is_printed_as_written(self) -> None:
        """The renderer may arrange and rehydrate; it may not correct."""
        self.assertIn("dlg_9999", pdf_text(self.render()))

    def test_a_value_carrying_a_pipe_and_a_middle_dot_reaches_the_page_whole(self) -> None:
        """Both were syntax at the old boundary and neither is syntax now."""
        self.assertIn("rain | wind", pdf_text(self.render()))


class FindingsAreInBothPlaces(RenderCase):
    """Two placements, two questions, and neither substitutes for the other."""

    def test_the_tally_is_at_the_front(self) -> None:
        pages = pdf_pages(self.render())
        stands = next(i for i, p in enumerate(pages) if "Findings" in p)
        self.assertLess(stands, 6, "the verdict is not in the first few pages")

    def test_the_sentence_is_inside_the_card_it_names(self) -> None:
        """`Item.flags` is a field of the record, so it cannot be forgotten."""
        pages = pdf_pages(self.render())
        card = next(p for p in pages if "TITLE_IS_A_LINE" in p)
        self.assertIn("scene_0002", card)
        self.assertIn("Two · The piece", card)
        self.assertIn("dlg_0002", card)

    def test_the_tally_carries_the_page_the_container_landed_on(self) -> None:
        """A cross-reference settled by laying the document out more than once."""
        pages = pdf_pages(self.render())
        tally = next(p for p in pages if "title_is_a_line" in p)
        card = next(i for i, p in enumerate(pages, 1) if "TITLE_IS_A_LINE" in p)
        self.assertIn(str(card), tally)

    def test_an_unattached_unit_is_on_the_page_with_its_sentence(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("Not in this cut", text)
        self.assertIn("frame_scene_0009_0001", text)


class TheDialogueOnThePage(RenderCase):
    """Modes and attribution survive the last inch to the paper."""

    def test_a_reported_mode_is_named_beside_the_speaker(self) -> None:
        self.assertIn("indirect", pdf_text(self.render()))

    def test_an_uncertain_attribution_is_spelled_out(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("attribution inferred", text)
        self.assertIn("attribution unnamed", text)

    def test_the_speaker_gap_the_source_left_is_printed(self) -> None:
        self.assertIn("the source names nobody", pdf_text(self.render()))

    def test_an_audit_field_reaches_the_page(self) -> None:
        """Held out of every other agent's payload; the wiki is allowed to see it."""
        self.assertIn("grain_check", pdf_text(self.render()))


class AuthoredDialogue(RenderCase):
    """The one visual decision the document is judged on."""

    authored = True

    def test_the_authored_mark_is_on_the_page(self) -> None:
        self.assertIn(AUTHORED_LABEL, pdf_text(self.render()))

    def test_the_source_line_it_rewords_is_beside_it(self) -> None:
        text = pdf_text(self.render())
        self.assertIn(SOURCE_LABEL, text)
        self.assertIn("Close the ledger.", text)          # the source's own
        self.assertIn("Then close it yourself.", text)    # the one written for it

    def test_the_warrant_is_beside_the_line_it_justifies(self) -> None:
        self.assertIn("the exchange needs an answer", pdf_text(self.render()))

    def test_the_legend_explains_the_mark_it_uses(self) -> None:
        self.assertIn("How to read this section", pdf_text(self.render()))


class NothingAuthored(RenderCase):
    """A STRICT run. The absence of the mark is the whole report."""

    authored = False

    def test_the_authored_mark_is_nowhere_on_the_page(self) -> None:
        self.assertNotIn(AUTHORED_LABEL, pdf_text(self.render()))

    def test_no_legend_explains_a_mark_the_document_does_not_use(self) -> None:
        self.assertNotIn("How to read this section", pdf_text(self.render()))

    def test_the_source_dialogue_is_still_delivered(self) -> None:
        self.assertIn("Close the ledger.", pdf_text(self.render()))

    def test_provenance_says_the_emptiness_is_the_proof(self) -> None:
        self.assertIn("emptiness is the proof", pdf_text(self.render()))


class OneMediumPerFile(RenderCase):
    """Each file holds one cut plus the shared spine, and says which."""

    scope = "comic"

    def test_the_comic_file_holds_no_film_container(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("page_0009", text)
        self.assertNotIn("beat_scene_0001_0001", text)

    def test_the_comic_file_still_holds_the_shared_cast(self) -> None:
        self.assertIn("Ren", pdf_text(self.render()))

    def test_a_cut_band_names_every_medium(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("COMIC", text)
        self.assertIn("FILM", text)

    def test_the_comic_pdf_uses_page_form_labels(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("panels through wave 7", text)
        self.assertIn("story events in this page", text)
        self.assertNotIn("Shot list", text)
        self.assertNotIn("Panel / frame list", text)


class TrailerMediumFile(RenderCase):
    """Trailer scope PDF is its own branch — cuts and frames, not scenes."""

    scope = "trailer"

    def test_the_trailer_file_holds_the_cut_not_the_film_scene(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("cut_0001", text)
        self.assertNotIn("beat_scene_0001_0001", text)
        self.assertNotIn("page_0009", text)

    def test_the_trailer_pdf_uses_cut_form_labels(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("frames through wave 7", text)
        self.assertIn("story events in this trailer cut", text)
        self.assertIn("TRAILER", text)
        self.assertNotIn("Shot list", text)


@unittest.skipUnless(HAS_REPORTLAB, "reportlab is not installed")
class APartialRunStillRenders(unittest.TestCase):
    """A person runs this mid-pipeline. Nothing here may raise."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-partial-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def render(self, build: Any, name: str) -> bytes:
        store = Store.open(self.dir / name, "harbour")
        self.addCleanup(store.close)
        build(store)
        model = build_wiki_model(store)
        return render_wiki_pdf(model, self.dir / f"{name}.pdf").read_bytes()

    def test_an_empty_store_renders(self) -> None:
        data = self.render(lambda store: None, "empty")
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertIn("holds no cut yet", pdf_text(data))

    def test_one_node_renders(self) -> None:
        def build(store: Store) -> None:
            store.write_node(cid="cast_ren", type="cast", wave="2",
                             authored_by="cast_agent", run=RUN, fields={"name": "Ren"})

        self.assertIn("Ren", pdf_text(self.render(build, "one")))

    def test_scenes_with_no_frames_render(self) -> None:
        def build(store: Store) -> None:
            store.write_node(cid="scene_0001", type="scene", wave="4",
                             authored_by="scene_agent", run=RUN,
                             fields={"title": "the dock", "delivery_order": 1})

        text = pdf_text(self.render(build, "noframes"))
        self.assertIn("the dock", text)
        self.assertIn("no frame in this cut", text)

    def test_a_pointer_at_nothing_renders_as_written(self) -> None:
        def build(store: Store) -> None:
            store.write_node(cid="scene_0001", type="scene", wave="4",
                             authored_by="scene_agent", run=RUN,
                             fields={"title": "the dock", "delivery_order": 1,
                                     "location": "loc_nobody_declared"})

        self.assertIn("loc_nobody_declared", pdf_text(self.render(build, "dangling")))


@unittest.skipUnless(HAS_REPORTLAB, "reportlab is not installed")
class TheRendererNeverGuesses(unittest.TestCase):
    """It draws what the model typed, and prints what it does not recognise."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-blocks-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def render(self, model: dict[str, Any]) -> str:
        dest = render_wiki_pdf(model, self.dir / "blocks.pdf")
        return pdf_text(dest.read_bytes())

    def test_long_scene_legend_paginates_without_losing_any_event(self) -> None:
        rows = [[f'event_{i:03d}', 'An authored event with enough detail to wrap over several lines. ' * 3]
                for i in range(60)]
        model = {'title':'Long comic legend','project_id':'stress', 'sections':[{
            'id':'story','heading':'Story','kind':'list','items':[{
                'title':'Legend of all events','kind':'legend',
                'blocks':[{'type':'table','columns':['event','description'],'rows':rows}]}]}]}
        rendered = self.render(model)
        for event, _ in rows:
            self.assertIn(event, rendered)
        data = (self.dir/'blocks.pdf').read_bytes()
        self.assertGreater(page_count(data), 3)

    def test_a_block_type_it_has_never_met_still_prints(self) -> None:
        """A block added tomorrow must not vanish silently."""
        text = self.render(
            {
                "title": "Story Atom",
                "project_id": "harbour",
                "cover": {"piece": "harbour", "medium": "FILM", "rows": []},
                "sections": [
                    {
                        "id": "odd",
                        "heading": "An odd section",
                        "kind": "list",
                        "items": [
                            {
                                "title": "An odd item",
                                "kind": "a kind from the future",
                                "blocks": [
                                    {"type": "a block from the future",
                                     "label": "unknown label",
                                     "text": "unknown text"}
                                ],
                            }
                        ],
                    }
                ],
            }
        )
        self.assertIn("An odd item", text)
        self.assertIn("unknown label", text)
        self.assertIn("unknown text", text)

    def test_a_model_with_no_sections_renders_a_cover(self) -> None:
        """The narrowest possible model. It must produce a page, not a traceback."""
        text = self.render({"title": "Story Atom", "project_id": "harbour"})
        self.assertIn("harbour", text)


# --------------------------------------------------------------------------- #
# The store under all of it
# --------------------------------------------------------------------------- #

def _populate(store: Store, *, authored: bool) -> None:
    """One project holding two cuts over one shared spine.

    Small enough to reason about: a wrap with a slice deliberately missing, a
    frame with one view pointed at it, two orders on one chrono lane, four lines
    in three modes, a container titled with a line it delivers, a frame naming a
    container this medium does not declare, and — where the case wants one — an
    authored line that rewords a source line.
    """

    def write(cid: str, wave: str, agent: str, **kwargs: Any) -> None:
        kwargs.setdefault("fields", {})
        store.write_node(
            cid=cid, type=cid.split("_")[0], wave=wave, authored_by=agent, run=RUN, **kwargs
        )

    write("aes_main", "1", "aesthetic_agent", fields={"name": "Harbour", "register": "ink"})
    write("cast_ren", "2", "cast_agent",
          fields={"name": "Ren", "first_seen": "r0011-r0018", "pitch": "low"})
    write("cast_bo", "2", "cast_agent", fields={"name": "Bo"})
    write("prop_ledger", "2", "prop_agent", fields={"name": "the ledger"})
    write(
        "loc_dock", "2", "location_agent",
        fields={
            "name": "The dock",
            "facing": "the harbour mouth",
            "orbital": {
                "000": "the harbour mouth",
                "060": "the chandlery",
                "120": "the slipway",
                "180": "the town behind",
                "240": "the crane",
                # 300 is deliberately absent: an undeclared slice is a fact about
                # the location, and the page reports it as undeclared.
            },
        },
    )
    write("lane_1", "3", "chrono_agent", fields={"name": "The main thread"})
    write("chr_0001", "3", "chrono_agent",
          fields={"line": "Ren reaches the dock", "lane": "lane_1", "lane_seq": 1,
                  "extent": "r0011-r0018",
                  "grain_check": "8.0 rows per event so far against 8.0 since the last check"})
    write("chr_0002", "3", "chrono_agent",
          fields={"line": "Ren remembers the crossing", "lane": "lane_1", "lane_seq": 2,
                  "extent": "r0040-r0044"})

    write("dlg_0001", "2.5", "dialogue_agent",
          fields={"speaker": "cast_ren", "line": "Close the ledger.",
                  "mode": "quoted", "attribution": "tagged"})
    write("dlg_0002", "2.5", "dialogue_agent",
          fields={"speaker": "cast_bo", "line": "She told him the tide would not wait.",
                  "mode": "indirect", "attribution": "inferred"})
    write("dlg_0003", "2.5", "dialogue_agent",
          fields={"speaker": "", "line": "Somebody in the crowd called the count.",
                  "mode": "implied", "attribution": "unnamed",
                  "speaker_gap": "the source names nobody"})
    if authored:
        store.write_node(
            cid="dlgx_chr_0001_0001", type="dlgx", wave="3.2", authored_by="dlgx_agent",
            run=RUN, scope="film",
            fields={"speaker": "cast_ren", "text": "Then close it yourself.",
                    "chr_id": "chr_0001", "rewords": "dlg_0001", "mode": "quoted",
                    "warrant": "the exchange needs an answer the source withheld"},
            tags={"freedom": "balanced"},
        )

    write("scene_0001", "4", "scene_agent", scope="film",
          fields={"title": "the dock at dawn", "summary": "Ren takes the rope.",
                  "location": "loc_dock", "cast_present": ["cast_ren"],
                  "dialogue": ["dlg_0001"], "delivery_order": 1,
                  "atmosphere_intent": "rain | wind · and the wall"})
    write("scene_0002", "4", "scene_agent", scope="film",
          fields={"title": "the tide would not wait", "summary": "Bo answers.",
                  "dialogue": ["dlg_0002"], "delivery_order": 2})
    write("beat_scene_0001_0001", "5", "beat_agent", scope="film",
          fields={"scene_id": "scene_0001", "intent": "Ren takes the rope",
                  "events": ["evt_beat_scene_0001_0001_0001"], "delivery_order": 1})
    write("evt_beat_scene_0001_0001_0001", "5", "beat_agent", scope="film",
          fields={"description": "Ren sets a hand on prop_ledger.", "delivery_order": 1})
    write(
        "frame_scene_0001_0001", "6", "frame_agent", scope="film",
        fields={
            "evt_id": "evt_beat_scene_0001_0001_0001",
            "shot": "medium", "angle": "level", "view": "orb_060",
            "location": "loc_dock", "subjects": "cast_ren", "props": "prop_ledger",
            "composition": "Ren over the counter, the rope in both hands.",
            "position": {"positions": ["cast_ren frame-left at the bollard"],
                         "facing": "frame-right"},
            # A pointer at nothing, kept visible: it is the only report a reader
            # ever gets that a line was never declared.
            "dialogue": ["dlg_0001", "dlg_9999"],
            "delivery_order": 1,
        },
    )
    # A frame naming a container this medium does not declare.
    write("frame_scene_0009_0001", "6", "frame_agent", scope="film",
          fields={"view": "orb_000", "composition": "Nothing in this cut holds this.",
                  "delivery_order": 1})

    write("page_0009", "4", "page_agent", scope="comic",
          fields={"turn_hook": "Ren reaches for the ledger.", "number": 9,
                  "dialogue": ["dlg_0001"], "events": ["chr_0001"]})
    write("panel_page_0009_0001", "5", "panel_agent", scope="comic",
          fields={"page_id": "page_0009", "size": "the top third", "shape": "wide",
                  "source_events": ["chr_0001"], "delivery_order": 1})
    write("frame_page_0009_0001", "6", "frame_agent", scope="comic",
          fields={"evt_id": "panel_page_0009_0001", "view": "orb_000",
                  "location": "loc_dock", "shot": "wide", "angle": "level",
                  "composition": "Ren's hand on the ledger.", "delivery_order": 1})

    write("cut_0001", "4", "cuts_agent", scope="trailer",
          fields={"title": "the refusal", "events": ["chr_0001"],
                  "delivery_order": 1})
    write("frame_cut_0001_0001", "6", "frame_agent", scope="trailer",
          fields={"view": "orb_120", "location": "loc_dock", "shot": "close",
                  "angle": "low", "composition": "The ledger and the hand.",
                  "delivery_order": 1})


def _usage() -> dict[str, Any]:
    """The shape `usage.calculator.build_usage_report` writes, cut to two rows."""
    bucket = {
        "calls": 2,
        "input_tokens": 1000,
        "cached_input_share": 0.5,
        "output_tokens": 200,
        "total_cost_usd": 0.25,
    }
    return {
        "by_wave_agent": {
            "1": {"subtotal": dict(bucket), "agents": {"aesthetic_agent": dict(bucket)}},
            "2.5": {"subtotal": dict(bucket), "agents": {"dialogue_agent": dict(bucket)}},
        },
        "totals": {**bucket, "calls": 4, "total_cost_usd": 0.5},
        "invoice": {"line_count": 4, "grand_total_usd": 0.5, "currency": "USD"},
        "calls": [],
    }


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
