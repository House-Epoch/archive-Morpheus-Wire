"""Wave 8's page — what has to be on it, and what has to stay off it.

The wiki model is checked in `test_wiki_model.py`; this checks the rendering of
it. Three of the assertions here are about the same fact from two sides: `dlgx_`
is a separate namespace so that an invented line can be told from a real one, so
the mark that says so must be **on** the page when the store holds an authored
line and **off** it when the store does not. A mark that appears either way says
nothing, and under STRICT its absence is the only proof a reader gets.

The fourth is determinism. Same model in, same bytes out — no clock in the body,
no set iteration, no sampled document id — because a PDF that differs between two
renders of one store cannot be diffed, and a view nobody can diff quietly becomes
a view nobody checks.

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


def pdf_text(data: bytes) -> str:
    """Every literal string drawn in the document, in the order it was drawn."""
    out: list[str] = []
    for chunk in pdf_streams(data):
        if b"Tj" not in chunk and b"TJ" not in chunk:
            continue
        for literal in _LITERAL.finditer(chunk):
            out.append(_unescape(literal.group(0)[1:-1]).decode("cp1252", "replace"))
        out.append("\n")
    return "".join(out)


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

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-wiki-pdf-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        _populate(self.store, authored=self.authored)
        self.model = build_wiki_model(self.store, usage=_usage(), total_rows=120)

    def render(self, name: str = "wiki.pdf", **kwargs: Any) -> bytes:
        dest = render_wiki_pdf(self.model, self.dir / name, **kwargs)
        return dest.read_bytes()


class TheDocument(RenderCase):

    def test_a_pdf_is_produced(self) -> None:
        data = self.render()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 2000)

    def test_it_runs_to_more_than_one_page(self) -> None:
        """A cover, a contents and the nine parts cannot share a sheet."""
        self.assertGreater(page_count(self.render()), 1)

    def test_the_cover_names_the_run_it_rendered(self) -> None:
        """Two runs have to be tellable apart from page one."""
        data = self.render(
            meta={
                "piece": "Harbour",
                "project_id": "harbour",
                "scope": "full-feature",
                "freedom": "balanced",
                "run": RUN,
                "date": "2026-08-08T22:33:40+00:00",
                "namespaces": [{"prefix": "dlg_", "count": 2}],
            }
        )
        text = pdf_text(data)
        for fact in ("Harbour", "full-feature", "balanced", RUN, "2026-08-08"):
            self.assertIn(fact, text, f"the cover never names {fact!r}")

    def test_a_fact_the_caller_did_not_supply_is_said_out_loud(self) -> None:
        """A blank where the freedom tier goes reads like a run that had none."""
        self.assertIn("not recorded", pdf_text(self.render()))

    def test_the_contents_lists_the_parts(self) -> None:
        text = pdf_text(self.render())
        for part in ("1 · The Piece", "5 · The Dialogue", "9 · The Run"):
            self.assertIn(part, text)

    def test_coordinates_are_set_in_the_form_the_grammar_spells(self) -> None:
        """`intake.span` owns the shape; the page prints what it spells."""
        self.assertIn("(r0011-r0018)", pdf_text(self.render()))

    def test_the_invoice_reaches_the_page_per_wave_and_per_agent(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("wave 1", text)
        self.assertIn("dialogue_agent", text)
        # The cached share as a percentage, beside the tokens rather than
        # derived from two other columns.
        self.assertIn("50.0%", text)

    def test_provenance_is_printed_even_where_it_would_read_as_a_score(self) -> None:
        self.assertIn("What the source did not supply", pdf_text(self.render()))

    def test_the_gaps_are_in_the_document_not_only_in_the_report(self) -> None:
        text = pdf_text(self.render())
        self.assertIn("What is not there", text)
        self.assertIn("no lens claimed", text)

    def test_two_renders_of_one_model_are_byte_identical(self) -> None:
        """No clock in the body, no sampled document id, no set iteration."""
        self.assertEqual(self.render("one.pdf"), self.render("two.pdf"))

    def test_a_malformed_id_is_printed_as_written(self) -> None:
        """The renderer may arrange and rehydrate; it may not correct."""
        self.assertIn("dlg_9999", pdf_text(self.render()))


class AuthoredDialogue(RenderCase):
    """The one visual decision the document is judged on."""

    authored = True

    def test_the_authored_mark_is_on_the_page(self) -> None:
        text = pdf_text(self.render())
        self.assertIn(AUTHORED_LABEL, text)

    def test_the_source_line_it_rewords_is_beside_it(self) -> None:
        text = pdf_text(self.render())
        self.assertIn(SOURCE_LABEL, text)
        self.assertIn("Hold the line.", text)          # the source's own
        self.assertIn("Hold this line, Ren.", text)    # the one written for it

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
        self.assertIn("Hold the line.", pdf_text(self.render()))


# --------------------------------------------------------------------------- #
# The store under all of it
# --------------------------------------------------------------------------- #

def _populate(store: Store, *, authored: bool) -> None:
    """One node in each namespace the page treats specially, and nothing else.

    Small enough to reason about: a wrap with its six slices, a frame with one
    view pointed at it, two orders on one chrono lane, two source lines, and —
    where the case wants one — an authored line that rewords one of them.
    """

    def write(cid: str, wave: str, agent: str, **kwargs: Any) -> None:
        store.write_node(
            cid=cid, type=cid.split("_")[0], wave=wave, authored_by=agent, run=RUN, **kwargs
        )

    write("aes_main", "1", "aesthetic_agent", fields={"name": "Harbour", "register": "ink"})
    write("cast_ren", "2", "cast_agent", fields={"name": "Ren", "first_seen": "r0011-r0018"})
    write("cast_bo", "2", "cast_agent", fields={"name": "Bo"})
    write(
        "loc_dock",
        "2",
        "location_agent",
        fields={
            "name": "The dock",
            "facing": "the harbour mouth",
            "orbital": {
                "000": "the harbour mouth",
                "060": "the chandlery",
                "120": "the slipway",
                "180": "the town behind",
                "240": "the crane",
                # 300 is deliberately absent: an undeclared slice is a fact
                # about the location, and the page reports it as undeclared.
            },
        },
    )
    write("lane_1", "3", "chrono_agent", fields={"name": "The main thread"})
    write(
        "chr_0001",
        "3",
        "chrono_agent",
        fields={"body": "Ren reaches the dock", "lane": "lane_1", "lane_seq": 1,
                "extent": "r0011-r0018"},
    )
    write(
        "chr_0002",
        "3",
        "chrono_agent",
        fields={"body": "Ren remembers the crossing", "lane": "lane_1", "lane_seq": 2,
                "extent": "r0040-r0044"},
    )
    write("dlg_0001", "2.5", "dialogue_agent",
          fields={"speaker": "cast_ren", "line": "Hold the line.", "mode": "spoken"})
    write("dlg_0002", "2.5", "dialogue_agent",
          fields={"speaker": "cast_bo", "line": "It will not hold.", "mode": "shouted"})
    if authored:
        store.write_node(
            cid="dlgx_0001",
            type="dlgx",
            wave="3.2",
            authored_by="dlgx_agent",
            run=RUN,
            fields={"speaker": "cast_ren", "text": "Hold this line, Ren.",
                    "rewords": "dlg_0001"},
            tags={"freedom": "balanced"},
        )

    write("scene_0001", "4", "scene_agent",
          fields={"name": "The dock at dawn", "number": 1})
    write("beat_scene_0001_0001", "5", "beat_agent",
          fields={"summary": "Ren takes the rope", "scene_id": "scene_0001"})
    write(
        "frame_scene_0001_0001",
        "7",
        "frame_agent",
        fields={
            "shot": "medium",
            "angle": "level",
            "view": "orb_060",
            "location": "loc_dock",
            "subjects": "cast_ren",
            "props": "prop_rope",
            # A pointer at nothing, kept visible: it is the only report a reader
            # ever gets that a line was never declared.
            "dialogue": "dlg_0001 dlg_9999",
        },
    )
    store.write_edge(from_cid="frame_scene_0001_0001", to_cid="dlg_0002",
                     type="delivers", authored_by="frame_agent", run=RUN)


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
