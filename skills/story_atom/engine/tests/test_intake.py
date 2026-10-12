"""Wave 0 — the coordinate substrate.

These tests are about one property: a coordinate written by an agent resolves to
the same characters every time, and nothing the reflow does to the source loses
any of it.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from storyatom.intake import (  # noqa: E402
    ROW_WIDTH,
    Grid,
    Span,
    find_spans,
    normalize,
    parse_span,
    parse_spans,
    reflow,
    render_spans,
)

PARAGRAPH = (
    "The harbour office kept its ledger in a drawer that had swollen shut every "
    "winter since the wall went up, and Ren opened it anyway, with the flat of a "
    "knife, the way her mother had shown her the year the boats stopped coming."
)


def unwrap(rows: list) -> str:
    """Put a wrapped paragraph back together the way the reflow took it apart."""
    return " ".join(row.text.rstrip()[row.indent :] for row in rows)


class ReflowTest(unittest.TestCase):
    def test_paragraph_round_trips(self):
        rows = reflow(PARAGRAPH, "story.txt")
        self.assertGreater(len(rows), 1, "the fixture must be wide enough to wrap")
        self.assertEqual(unwrap(rows), PARAGRAPH)

    def test_every_row_is_exactly_row_width(self):
        rows = reflow(PARAGRAPH + "\n\n    indented\nshort", "story.txt")
        for row in rows:
            self.assertEqual(len(row.text), ROW_WIDTH, f"row {row.r} is {len(row.text)} wide")

    def test_indent_survives_wrapping(self):
        indented = "        " + PARAGRAPH
        rows = reflow(indented, "story.txt")
        self.assertGreater(len(rows), 1)
        for row in rows:
            self.assertEqual(row.indent, 8)
            self.assertTrue(row.text.startswith(" " * 8))
            self.assertFalse(row.text[8:9].isspace(), "content should start at the indent")
        self.assertEqual(unwrap(rows), PARAGRAPH)

    def test_blank_lines_survive(self):
        rows = reflow("one\n\n\ntwo", "story.txt")
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0].text.rstrip(), "one")
        self.assertEqual(rows[1].text.strip(), "")
        self.assertEqual(rows[2].text.strip(), "")
        self.assertEqual(rows[3].text.rstrip(), "two")
        self.assertEqual(len(rows[1].text), ROW_WIDTH)

    def test_whitespace_only_line_keeps_its_indent(self):
        rows = reflow("a\n    \nb", "story.txt")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1].indent, 4)
        self.assertEqual(rows[1].text.strip(), "")

    def test_word_wider_than_the_row_is_split_not_dropped(self):
        word = "x" * (ROW_WIDTH * 2 + 5)
        rows = reflow(word, "story.txt")
        self.assertEqual(len(rows), 3)
        self.assertEqual("".join(row.text.rstrip() for row in rows), word)

    def test_trailing_newline_does_not_open_a_blank_row(self):
        self.assertEqual(len(reflow("one\n", "a.txt")), 1)
        self.assertEqual(len(reflow("one\n\n", "a.txt")), 2)

    def test_start_row_offsets_the_numbering(self):
        rows = reflow("one\ntwo", "b.txt", start_row=413)
        self.assertEqual([row.r for row in rows], [413, 414])

    def test_nothing_is_classified(self):
        # A scene break, a slug line and a speaker cue are all just rows.
        rows = reflow("INT. HARBOUR OFFICE - NIGHT\n\nREN\n  Open it.\n\n* * *", "s.txt")
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[5].text.rstrip(), "* * *")


class NormalizeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_coordinates_are_stable_when_a_second_file_is_appended(self):
        first = self.write("one.txt", PARAGRAPH + "\n\nsecond line\n")
        second = self.write("two.txt", "a wholly separate document\n")

        alone = normalize([first])
        together = normalize([first, second])

        self.assertEqual(together.rows[: len(alone.rows)], alone.rows)
        self.assertEqual(together.rows[len(alone.rows)].r, len(alone.rows) + 1)
        self.assertEqual(together.rows[len(alone.rows)].file, "two.txt")
        self.assertEqual([row.r for row in together.rows], list(range(1, len(together.rows) + 1)))

    def test_file_bounds_trace_a_coordinate_back(self):
        first = self.write("one.txt", "alpha\nbeta\n")
        second = self.write("two.txt", "gamma\n")
        grid = normalize([first, second])
        self.assertEqual(grid.file_bounds(), [("one.txt", 1, 2), ("two.txt", 3, 3)])
        self.assertEqual(grid.files, ["one.txt", "two.txt"])

    def test_repeated_file_name_is_not_deduped(self):
        a = self.write("dup.txt", "alpha\n")
        nested = self.tmp / "nested"
        nested.mkdir()
        b = nested / "dup.txt"
        b.write_text("beta\n", encoding="utf-8")
        grid = normalize([a, b])
        self.assertEqual(grid.files, ["dup.txt", "dup.txt"])
        self.assertEqual(len(grid.rows), 2)

    def test_an_image_becomes_an_asset_and_occupies_no_rows(self):
        self.write("one.txt", "alpha\n")
        picture = self.tmp / "ren.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n")
        grid = normalize([self.tmp / "one.txt", picture])
        self.assertEqual(len(grid.rows), 1)
        self.assertEqual(len(grid.assets), 1)
        self.assertEqual(grid.assets[0].id, "asset_001")
        self.assertEqual(grid.assets[0].mime, "image/png")
        self.assertNotIn("ren.png", grid.render(headers=False))

    def test_asset_root_records_a_relative_path(self):
        picture = self.tmp / "ren.png"
        picture.write_bytes(b"\x89PNG\r\n\x1a\n")
        grid = normalize([picture], asset_root=self.tmp)
        self.assertEqual(grid.assets[0].path, "ren.png")

    def test_unknown_suffix_is_read_as_text(self):
        path = self.write("script.fountain", "INT. OFFICE\n")
        grid = normalize([path])
        self.assertEqual(grid.rows[0].text.rstrip(), "INT. OFFICE")

    def test_md_and_txt_are_prose_rows(self):
        md = self.write("notes.md", "# Harbour\n\nRen opened the ledger.\n")
        txt = self.write("notes.txt", "plain follow-on\n")
        grid = normalize([md, txt])
        self.assertGreaterEqual(len(grid.rows), 3)
        self.assertEqual(grid.files, ["notes.md", "notes.txt"])
        self.assertIn("Harbour", " ".join(r.text for r in grid.rows))

    def test_jpeg_and_webp_are_image_assets(self):
        for name, mime in (
            ("ref.jpeg", "image/jpeg"),
            ("ref.jpg", "image/jpeg"),
            ("ref.webp", "image/webp"),
            ("ref.png", "image/png"),
        ):
            path = self.tmp / name
            path.write_bytes(b"not-a-real-image-but-enough-for-intake")
            grid = normalize([path])
            self.assertEqual(len(grid.rows), 0, name)
            self.assertEqual(len(grid.assets), 1, name)
            self.assertEqual(grid.assets[0].mime, mime, name)
            self.assertEqual(grid.assets[0].kind, "image", name)


class MultiFormatBoundaryTest(unittest.TestCase):
    """The sandbox intake boundary — what a run may accept."""

    def test_product_formats_are_supported(self) -> None:
        from storyatom.intake.multi import SUPPORTED_SUFFIXES

        required = {
            ".txt",
            ".md",
            ".pdf",
            ".docx",
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
        }
        self.assertTrue(
            required.issubset(SUPPORTED_SUFFIXES),
            f"missing: {sorted(required - SUPPORTED_SUFFIXES)}",
        )

    def test_intake_rejects_unknown_suffix(self) -> None:
        import tempfile

        from storyatom.config import Config
        from storyatom.intake.multi import intake_files
        from storyatom.sandbox.project import SandboxProject

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = SandboxProject.create(root / "sandboxes", "fmt")
            bad = root / "script.fountain"
            bad.write_text("INT. OFFICE\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                intake_files(project, [bad], max_bytes=10_000_000)
            self.assertIn("Unsupported source type", str(ctx.exception))
            self.assertIn(".docx", str(ctx.exception))

    def test_intake_accepts_md_txt_and_png_together(self) -> None:
        import tempfile

        from storyatom.intake.multi import intake_files
        from storyatom.sandbox.project import SandboxProject

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = SandboxProject.create(root / "sandboxes", "mix")
            md = root / "story.md"
            md.write_text("# Title\n\nBody line.\n", encoding="utf-8")
            txt = root / "notes.txt"
            txt.write_text("extra\n", encoding="utf-8")
            png = root / "ref.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
            result = intake_files(project, [md, txt, png], max_bytes=10_000_000)
            manifest = result["manifest"]
            self.assertEqual(manifest["file_count"], 3)
            self.assertGreater(manifest["row_count"], 0)
            suffixes = {f["suffix"] for f in manifest["files"]}
            self.assertEqual(suffixes, {".md", ".txt", ".png"})


class GridTest(unittest.TestCase):
    def setUp(self):
        self.grid = Grid(rows=reflow("the quick brown fox\njumped over\n", "a.txt"))
        self.grid.files.append("a.txt")

    def test_render_is_the_payload_form(self):
        rendered = self.grid.render(headers=False).splitlines()
        self.assertEqual(rendered[0], "r0001| the quick brown fox")
        self.assertEqual(rendered[1], "r0002| jumped over")

    def test_render_marks_the_file_boundary(self):
        self.assertEqual(self.grid.render().splitlines()[0], "# file: a.txt")

    def test_slice_is_inclusive_and_bounded(self):
        body = self.grid.slice(2, 2, headers=False)
        self.assertEqual(body, "r0002| jumped over")
        self.assertEqual(self.grid.slice(5, 9, headers=False), "")

    def test_text_at_returns_the_characters_of_a_column_span(self):
        # "the quick brown fox" -> c05..c09 is "quick"
        self.assertEqual(self.grid.text_at(Span(1, 5, 1, 9)), "quick")
        self.assertEqual(self.grid.text_at(Span(1, 11, 1, 15)), "brown")
        self.assertEqual(self.grid.text_at(Span(1, 1, 1, 3)), "the")

    def test_text_at_spans_rows_with_columns_at_each_end(self):
        self.assertEqual(self.grid.text_at(Span(1, 11, 2, 6)), "brown fox\njumped")

    def test_text_at_without_columns_returns_whole_rows(self):
        self.assertEqual(self.grid.text_at(Span(1, None, 2, None)), "the quick brown fox\njumped over")

    def test_text_at_can_keep_the_padding(self):
        padded = self.grid.text_at(Span(1, None, 1, None), pad=True)
        self.assertEqual(len(padded), ROW_WIDTH)

    def test_text_at_skips_rows_the_grid_does_not_have(self):
        self.assertEqual(self.grid.text_at(Span(2, None, 40, None)), "jumped over")
        self.assertEqual(self.grid.text_at(Span(9, None, 2, None)), "")

    def test_to_dict_from_dict_round_trips(self):
        grid = normalize_fixture()
        back = Grid.from_dict(grid.to_dict())
        self.assertEqual(back.rows, grid.rows)
        self.assertEqual(back.assets, grid.assets)
        self.assertEqual(back.files, grid.files)
        self.assertEqual(back.render(), grid.render())


def normalize_fixture() -> Grid:
    grid = Grid(rows=reflow(PARAGRAPH + "\n\n    indented tail\n", "story.txt"))
    grid.files.append("story.txt")
    return grid


class SpanTest(unittest.TestCase):
    def test_render_emits_the_documented_forms(self):
        self.assertEqual(Span(412, None, 428, None).render(), "(r0412-r0428)")
        self.assertEqual(Span(412, 4, 412, 37).render(), "(r0412c04-r0412c37)")
        self.assertEqual(Span(466, None, 466, None).render(), "(r0466)")
        self.assertEqual(render_spans([Span(412, None, 428, None), Span(466, None, 466, None)]),
                         "(r0412-r0428, r0466)")

    def test_parse_span_handles_all_four_documented_forms(self):
        self.assertEqual(parse_span("(r0412-r0428)"), Span(412, None, 428, None))
        self.assertEqual(parse_span("(r0412c04-r0412c37)"), Span(412, 4, 412, 37))
        self.assertEqual(parse_span("(r0412-r0428, r0466)"), Span(412, None, 428, None))
        self.assertEqual(parse_span("r0466"), Span(466, None, 466, None))

    def test_several_ranges_stay_several(self):
        spans = parse_spans("(r0412-r0428, r0466)")
        self.assertEqual(spans, [Span(412, None, 428, None), Span(466, None, 466, None)])
        # Never merged into r0412-r0466, which would claim rows nobody claimed.
        self.assertNotEqual(spans[0].r_to, 466)

    def test_the_design_notes_en_dash_is_read(self):
        self.assertEqual(parse_span("(r0412–r0428)"), Span(412, None, 428, None))
        self.assertEqual(parse_span("(r0412—r0428)"), Span(412, None, 428, None))

    def test_forms_agents_actually_write(self):
        self.assertEqual(parse_span("r0412-r0428"), Span(412, None, 428, None))
        self.assertEqual(parse_span("  ( r0412 - r0428 ) "), Span(412, None, 428, None))
        self.assertEqual(parse_span("R0412C04-R0412C37"), Span(412, 4, 412, 37))
        self.assertEqual(parse_span("r0412c04-c37"), Span(412, 4, 412, 37))
        self.assertEqual(parse_span("r0412c04"), Span(412, 4, 412, 4))

    def test_unreadable_tokens_report_rather_than_guess(self):
        for token in ("", "()", "r", "cast_ren", "(r0412-)", "(r0412-r0428, )", "(c04-c37)"):
            self.assertIsNone(parse_span(token), token)
            self.assertEqual(parse_spans(token), [], token)

    def test_a_partly_unreadable_claim_yields_nothing(self):
        self.assertEqual(parse_spans("(r0412-r0428, nonsense)"), [])

    def test_render_round_trips_through_parse(self):
        for span in (
            Span(412, None, 428, None),
            Span(412, 4, 412, 37),
            Span(466, None, 466, None),
            Span(412, 4, 428, 37),
            Span(12345, None, 12346, None),
        ):
            self.assertEqual(parse_span(span.render()), span)

    def test_find_spans_reads_coordinates_out_of_prose(self):
        prose = "cast_sett refuses to open prop_ledger (r0412-r0428) and again (r0466c04-r0466c12)"
        self.assertEqual(
            find_spans(prose),
            [Span(412, None, 428, None), Span(466, 4, 466, 12)],
        )

    def test_find_spans_does_not_mistake_an_id_for_a_coordinate(self):
        self.assertEqual(find_spans("chr_0117 frame_0913 lore_the_wall"), [])


class EndToEndTest(unittest.TestCase):
    """A coordinate written against the rendered payload resolves to the same text."""

    def test_a_claim_points_back_at_what_it_cited(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "story.txt"
            path.write_text("Ren opened the drawer.\nThe ledger was gone.\n", encoding="utf-8")
            grid = normalize([path])

            rendered = grid.render(headers=False)
            self.assertIn("r0002| The ledger was gone.", rendered)

            span = parse_span("(r0002c05-r0002c10)")
            self.assertIsNotNone(span)
            self.assertEqual(grid.text_at(span), "ledger")
            self.assertEqual(span.render(), "(r0002c05-r0002c10)")


if __name__ == "__main__":
    unittest.main()
