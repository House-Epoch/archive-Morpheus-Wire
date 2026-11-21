"""The wiki as a page — US Letter, deterministic, no LLM anywhere near it.

This renders `wiki.model`'s document and nothing else. It never opens the store,
never re-queries, never asks a second question of anything: the model is the whole
of its input, which is what makes the PDF diffable against `wiki/wiki_model.json`
when a page reads wrong.

**The renderer may arrange and it may spell; it may not judge and it may not
parse.** The second half of that is the change. The old split had the model join
fields with `" | "` and this module split them back apart, had the model compose
`"{title} · on {lane}"` and this module unpick it with string surgery, had
`usage.calculator` render a cost as an English sentence and this module read it
back into six columns behind a regex with a documented repair for the sentence
that would not match. Four regexes and a prefix sniff, every one of them a place
where a value holding a pipe or a middle dot silently broke a page.

The model now emits typed blocks — `fields`, `prose`, `runs`, `table`, `lines`,
`band`, `note` — and this module dispatches on the type. There is nothing left to
guess at, and a value can no longer be mistaken for a structure.

Four decisions are kept from the document this replaces, because each one was
right.

**The authored mark is the most important thing on the page.** `dlgx_` exists so
an invented line can be told from a real one, and a document that prints both as
plain dialogue has thrown that away. So an authored line is set in a tinted block
behind a heavy left rule with the dagger and the word AUTHORED standing in the
margin beside it, and the first dialogue page carries a legend that says so. The
legend is drawn only when the document actually contains an authored line: under
STRICT there are none, no mark is used, and a legend for an unused mark would be
the page implying a distinction the run never made.

**Coordinates are set in the form `intake.span` spells them.** A token that
`parse_spans` reads as a coordinate is printed as `(r0412-r0428)` in a monospace
face; a token it cannot read is left exactly as written. The row numbers are
never changed — only the padding and the parentheses, which is spelling — and
`intake.span` stays the one module that owns the grammar.

**A finding is drawn inside the card of the thing it names.** The model hands it
over in `Item.flags`; this draws it as a flagged block at the top of the card.
Omitting it would mean dropping a field that was handed over rather than merely
forgetting to add one.

**Same model in, same bytes out.** The canvas is built `invariant=1`, so the
creation date and the document id are fixed rather than sampled from the clock,
and no timestamp is read anywhere in this module. The only date on the page is
the one the run itself recorded, handed in by the caller.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import IndexingFlowable
from reportlab.platypus.flowables import Flowable, HRFlowable
from reportlab.platypus.tableofcontents import TableOfContents

from storyatom.intake.span import parse_spans, render_spans
from storyatom.package.rehydrate import AUTHORED_MARK
# The one thing this module imports from the model, and it is a protocol
# constant rather than a helper: the alignment code that says a cell holds a cid
# whose page number this column prints. Two copies of it is how the two ends of
# a protocol end up disagreeing.
from storyatom.wiki.model import PAGE_REF

__all__ = ["AUTHORED_LABEL", "SOURCE_LABEL", "render_wiki_pdf"]

# The words that stand in the margin beside a line, and the two the legend
# explains. ASCII on purpose: they are the only marks in the document that say
# which side of the source a line came from, and a reader — or a test — has to be
# able to find them without a font table.
AUTHORED_LABEL = "AUTHORED"
SOURCE_LABEL = "SOURCE"

# --------------------------------------------------------------------------- #
# The palette
# --------------------------------------------------------------------------- #

INK = colors.HexColor("#16181A")
ACCENT = colors.HexColor("#17324D")
QUIET = colors.HexColor("#5C6873")
RULE = colors.HexColor("#C2CBD3")
FAINT = colors.HexColor("#EDF1F5")
# Warm rather than another blue: the tint has to read as "added" at a glance
# across an open spread, and it is the only warm colour in the document.
AUTHORED_TINT = colors.HexColor("#FBF0D2")
AUTHORED_RULE = colors.HexColor("#B07908")
# The one other warm mark, and it means something different: a finding sits in a
# tinted band inside the card of the thing it names. Cooler than the authored
# tint so the two never read as the same statement.
FLAG_TINT = colors.HexColor("#F3F0E4")
FLAG_RULE = colors.HexColor("#8A7A3D")

# Media package leaf palette — distinct at a glance in Part Seven.
MEDIA_HUB_TINT = colors.HexColor("#EEF2F7")
MEDIA_HUB_RULE = colors.HexColor("#17324D")
IMAGE_TINT = colors.HexColor("#E8F3EC")
IMAGE_RULE = colors.HexColor("#2F6B45")
IMAGE_HEAD = colors.HexColor("#1F4D32")
SOUND_TINT = colors.HexColor("#F3ECF8")
SOUND_RULE = colors.HexColor("#5B3D7A")
SOUND_HEAD = colors.HexColor("#3F2A56")
VIDEO_TINT = colors.HexColor("#EAF0F9")
VIDEO_RULE = colors.HexColor("#2A4F7A")
VIDEO_HEAD = colors.HexColor("#1C3555")
GLOSSARY_TINT = colors.HexColor("#F7F4EC")
GLOSSARY_RULE = colors.HexColor("#8A7040")
LINK = colors.HexColor("#0B4F8A")

PAGE = letter
MARGIN = 0.75 * inch
CONTENT_WIDTH = PAGE[0] - 2 * MARGIN

# A coordinate as it is *found*. The grammar lives in `intake.span` and
# `parse_spans` is what decides — this only locates candidates, so a token this
# pattern is too narrow to catch is printed as written rather than mangled.
_COORD = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"\(?"
    r"[rR]\d+(?:[cC]\d+)?"
    r"(?:\s*[-–—]\s*(?:[rR]\d+(?:[cC]\d+)?|[cC]\d+))?"
    r"\)?"
)


# --------------------------------------------------------------------------- #
# The entry point
# --------------------------------------------------------------------------- #

def render_wiki_pdf(
    wiki_model: dict[str, Any],
    dest: Path,
    *,
    meta: dict[str, Any] | None = None,
) -> Path:
    """Render one wiki model to `dest`. Returns the path it wrote.

    `meta` is the run's own record of itself and it is the caller's to supply,
    because none of it is in the store. It is merged *under* the model's own
    cover block: the model read the medium and the sibling cuts off the store and
    those are facts about what was rendered, where the tier, the run id and the
    date are facts about the job. Where a fact is missing the cover says so in
    words rather than leaving a blank — a cover that silently omitted the freedom
    tier reads exactly like a cover for a run that had none.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    styles = _styles()
    title = str(wiki_model.get("title") or "Story Atom Wiki")
    cover = dict(wiki_model.get("cover") or {})
    facts = dict(meta or {})
    piece = str(cover.get("piece") or facts.get("piece") or wiki_model.get("project_id") or title)
    medium = str(cover.get("medium") or facts.get("scope") or "")
    head = f"{piece} · {medium}" if medium else piece

    #: `cid -> page`, filled in as the document lays itself out and read by the
    #: cross-references printed before the thing they point at. Settled the way
    #: the contents is settled: `multiBuild` lays the whole document out again
    #: until nothing moves.
    folios: dict[str, int] = {}

    doc = _Doc(
        str(dest),
        pagesize=PAGE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=title,
        author="Story Atom",
        subject="Story Atom wiki",
        creator="storyatom.wiki.pdf_render",
        running_head=head,
        folios=folios,
        # The whole reason two renders of one store are byte-identical: without
        # it reportlab stamps the clock into /CreationDate and hashes a document
        # id off it.
        invariant=1,
    )

    sections = list(wiki_model.get("sections") or [])
    authored = _has_authored(sections)

    story: list[Any] = [_Folios(folios)]
    story.extend(_cover(wiki_model, cover, facts, styles))
    story.append(NextPageTemplate("body"))
    story.append(PageBreak())
    story.extend(_contents(styles))

    legend_owed = authored
    for section in sections:
        kind = str(section.get("kind") or "list")
        if kind == "part":
            story.extend(_part(section, styles))
            continue
        lead_legend = legend_owed and kind == "dialogue"
        story.extend(_section(section, styles, folios, legend=lead_legend))
        if lead_legend:
            legend_owed = False

    doc.multiBuild(story, maxPasses=6)
    return dest


# --------------------------------------------------------------------------- #
# The document
# --------------------------------------------------------------------------- #

class _Doc(BaseDocTemplate):
    """Two page templates, a running head, and the notifications the page needs.

    The head, the contents entry and the folio a cross-reference reads are all
    driven off marks this module hangs on the heading flowables themselves
    (`_sa_level`, `_sa_head`, `_sa_cid`), so a heading is registered by being
    laid out rather than by a second list that could fall out of step with the
    first.
    """

    def __init__(
        self,
        filename: str,
        *,
        running_head: str = "",
        folios: dict[str, int] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(filename, **kwargs)
        self.running_head = running_head
        self.folios: dict[str, int] = folios if folios is not None else {}
        self._head_part = ""
        self._head_section = ""
        frame = Frame(
            MARGIN,
            MARGIN,
            CONTENT_WIDTH,
            PAGE[1] - 2 * MARGIN,
            id="body",
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        )
        cover = Frame(
            MARGIN,
            MARGIN,
            CONTENT_WIDTH,
            PAGE[1] - 2 * MARGIN,
            id="cover",
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        )
        self.addPageTemplates(
            [
                PageTemplate(id="cover", frames=[cover]),
                PageTemplate(id="body", frames=[frame], onPageEnd=self._decorate),
            ]
        )

    # -- the running head ------------------------------------------------- #

    def _decorate(self, canvas: Any, _doc: Any) -> None:
        """Head and folio, drawn at page end so they name what is on this page.

        Drawn at the end rather than the beginning because a page that opens a
        new part has not met its heading yet when the page begins, and a running
        head naming the previous part on the first page of the next one is the
        one thing a running head must never do.
        """
        canvas.saveState()
        top = PAGE[1] - MARGIN + 14
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.4)
        canvas.line(MARGIN, top - 4, PAGE[0] - MARGIN, top - 4)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(QUIET)
        canvas.drawString(MARGIN, top, self.running_head[:70])
        right = " · ".join(p for p in (self._head_part, self._head_section) if p)
        canvas.drawRightString(PAGE[0] - MARGIN, top, right[:90])
        canvas.setFont("Helvetica", 8.5)
        canvas.setFillColor(QUIET)
        canvas.drawCentredString(PAGE[0] / 2.0, MARGIN - 20, str(canvas.getPageNumber()))
        canvas.restoreState()

    # -- headings register themselves ------------------------------------- #

    def beforeDocument(self) -> None:
        """Clear the head between passes.

        `multiBuild` lays the whole document out more than once to settle the
        contents' page numbers, and a head left over from the end of the last
        pass would print the last part's name on the second page of this one.
        """
        self._head_part = ""
        self._head_section = ""

    def afterFlowable(self, flowable: Any) -> None:
        cid = getattr(flowable, "_sa_cid", None)
        if cid:
            self.folios[str(cid)] = self.page
        # PDF destinations + outline (sidebar click-through).
        bookmark = getattr(flowable, "_sa_bookmark", None)
        if bookmark:
            try:
                self.canv.bookmarkPage(str(bookmark), fit="FitH")
            except Exception:
                self.canv.bookmarkPage(str(bookmark))
            outline = getattr(flowable, "_sa_outline", None)
            if outline:
                level = int(getattr(flowable, "_sa_outline_level", 0) or 0)
                try:
                    self.canv.addOutlineEntry(str(outline)[:90], str(bookmark), level, 0)
                except Exception:
                    pass
        text = getattr(flowable, "_sa_head", None)
        if text is None:
            return
        text = str(text)
        level = getattr(flowable, "_sa_level", None)
        if level == 0:
            self._head_part = text
            self._head_section = ""
        elif level == 1:
            self._head_section = text
        else:
            # A front-matter heading: it names the page it is on and nothing
            # else, so it takes the head without claiming a line in the contents
            # it is itself printing.
            self._head_part = text
            self._head_section = ""
            return
        self.notify("TOCEntry", (level, text, self.page))


class _Folios(IndexingFlowable):
    """Nothing on the page. It only says whether the folio map has settled.

    A cross-reference printed on page two naming a scene on page ninety cannot
    know that number until the document has been laid out once. This is the same
    mechanism the contents uses: draw nothing, hold the map, and tell
    `multiBuild` whether the last pass changed it.
    """

    def __init__(self, folios: dict[str, int]) -> None:
        super().__init__()
        self._folios = folios
        self._before: dict[str, int] = {}

    def isIndexing(self) -> int:
        return 1

    def beforeBuild(self) -> None:
        self._before = dict(self._folios)

    def isSatisfied(self) -> int:
        return 1 if self._before == self._folios else 0

    def wrap(self, _availWidth: float, _availHeight: float) -> tuple[float, float]:
        return (0, 0)

    def draw(self) -> None:
        return None


class _Ref(Paragraph):
    """A page number for a cid, resolved on whichever pass knows it.

    Re-parsed in `wrap` rather than at construction, because `multiBuild` reuses
    the same flowable objects across passes and the number is not known on the
    first one. A cid the document never laid out prints an em dash — it is a
    reference to something that is not in this document, and inventing a page for
    it would be worse than saying so.
    """

    def __init__(self, cid: str, folios: dict[str, int], style: ParagraphStyle) -> None:
        self._sa_ref = str(cid)
        self._sa_folios = folios
        self._sa_style = style
        super().__init__(self._current(), style)

    def _current(self) -> str:
        page = self._sa_folios.get(self._sa_ref)
        return str(page) if page else "—"

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        want = self._current()
        if want != getattr(self, "text", None):
            Paragraph.__init__(self, want, self._sa_style)
        return Paragraph.wrap(self, availWidth, availHeight)


class _BookmarkAnchor(Flowable):
    """Zero-size marker so destinations register even when the title sits in a Table.

    Nested Paragraphs inside tables never hit `afterFlowable` with their own
    attributes, so package/glossary destinations would never exist and internal
    `<link href="#…">` would fail at save. This flowable sits *above* the box.
    """

    def __init__(
        self,
        name: str,
        *,
        outline: str | None = None,
        level: int = 2,
        cid: str | None = None,
    ) -> None:
        Flowable.__init__(self)
        self._sa_bookmark = str(name)
        self._sa_outline = outline
        self._sa_outline_level = level
        if cid:
            self._sa_cid = str(cid)
        self.width = 0
        self.height = 0

    def wrap(self, _availWidth: float, _availHeight: float) -> tuple[float, float]:
        return (0, 0)

    def draw(self) -> None:
        return None


# --------------------------------------------------------------------------- #
# Type
# --------------------------------------------------------------------------- #

def _styles() -> dict[str, ParagraphStyle]:
    """One hierarchy, built once, so nothing in the document sets its own size."""
    base = ParagraphStyle(
        "sa_base",
        fontName="Helvetica",
        fontSize=9.5,
        leading=12.6,
        textColor=INK,
        spaceAfter=3,
        allowWidows=0,
        allowOrphans=0,
    )
    out: dict[str, ParagraphStyle] = {"body": base}

    def style(name: str, **kwargs: Any) -> None:
        out[name] = ParagraphStyle(f"sa_{name}", parent=base, **kwargs)

    style("cover_title", fontName="Helvetica-Bold", fontSize=22, leading=26, spaceAfter=4, textColor=ACCENT)
    style("cover_medium", fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=6, textColor=INK)
    style("cover_sub", fontSize=9, leading=12, textColor=QUIET, spaceAfter=2)
    style("cover_label", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=QUIET)
    style("cover_value", fontSize=9.5, leading=12)
    style("cover_section", fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=2, spaceAfter=4, textColor=ACCENT)
    style("cover_tiny", fontSize=8, leading=10)
    style("part", fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=ACCENT, spaceBefore=0, spaceAfter=8)
    style("h2", fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=ACCENT, spaceBefore=14, spaceAfter=4, keepWithNext=1)
    style("h3", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=10, spaceAfter=2, keepWithNext=1)
    style("container", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=ACCENT, spaceBefore=0, spaceAfter=2, keepWithNext=1)
    style("story_event", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=ACCENT, spaceBefore=8, spaceAfter=2, keepWithNext=1)
    style("legend_title", fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=ACCENT, spaceBefore=6, spaceAfter=2, keepWithNext=1)
    style("block_label", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=QUIET, spaceBefore=4, spaceAfter=2)
    style("lead", fontName="Helvetica-Oblique", fontSize=9, leading=12.4, textColor=QUIET, spaceAfter=6)
    style("entry", fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=7, spaceAfter=1, keepWithNext=1)
    style("frame_title", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=ACCENT, spaceBefore=2, spaceAfter=1, keepWithNext=1)
    style("field", fontSize=9, leading=12, leftIndent=11, firstLineIndent=-11, spaceAfter=1)
    style("field_audit", fontSize=9, leading=12, leftIndent=11, firstLineIndent=-11, spaceAfter=1, textColor=FLAG_RULE)
    style("block", fontSize=9, leading=12, leftIndent=11, spaceAfter=1)
    style("block_in", fontSize=9, leading=12, leftIndent=26, textColor=QUIET, spaceAfter=1)
    style("run_label", fontName="Helvetica-Bold", fontSize=9, leading=12, leftIndent=11, textColor=ACCENT, spaceBefore=3, spaceAfter=1)
    style("prose", fontSize=9.5, leading=13, leftIndent=11, spaceBefore=2, spaceAfter=2)
    style("handle", fontName="Courier", fontSize=7.5, leading=10, textColor=QUIET, leftIndent=11, spaceAfter=3)
    style("row", fontSize=9, leading=12, leftIndent=11, firstLineIndent=-11, spaceAfter=1)
    style("empty", fontName="Helvetica-Oblique", fontSize=9, leading=12, leftIndent=11, textColor=QUIET, spaceAfter=3)
    style("note", fontName="Helvetica-Oblique", fontSize=9, leading=12.4, leftIndent=11, textColor=QUIET, spaceBefore=2, spaceAfter=3)
    style("flag_kind", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=FLAG_RULE, spaceAfter=0)
    style("flag", fontSize=8.5, leading=11.4, textColor=INK, spaceAfter=0)
    style("speaker", fontName="Helvetica-Bold", fontSize=8, leading=11, leftIndent=8, textColor=QUIET, spaceBefore=2, spaceAfter=0)
    style("line", fontName="Helvetica-Oblique", fontSize=10, leading=13.4, leftIndent=8, rightIndent=12, spaceAfter=2)
    style("line_cid", fontName="Courier", fontSize=6.5, leading=9, leftIndent=8, textColor=QUIET, spaceAfter=0)
    style("extract_tag", fontName="Courier", fontSize=7, leading=9.5, textColor=ACCENT, spaceBefore=0, spaceAfter=2)
    style("extract_meta", fontName="Helvetica-Oblique", fontSize=7, leading=9, textColor=QUIET, spaceAfter=1)
    style("margin", fontName="Helvetica-Bold", fontSize=6.5, leading=8.5, alignment=TA_RIGHT, textColor=AUTHORED_RULE, spaceAfter=0)
    style("margin_num", fontName="Helvetica-Bold", fontSize=9, leading=12, alignment=TA_RIGHT, textColor=ACCENT, spaceAfter=0)
    style("margin_lane", fontSize=6.5, leading=8.5, alignment=TA_RIGHT, textColor=QUIET, spaceAfter=0)
    style("legend", fontSize=8.5, leading=11.5, textColor=INK, spaceAfter=2)
    style("cell", fontSize=8.5, leading=11, spaceAfter=0)
    style("cell_r", fontSize=8.5, leading=11, alignment=TA_RIGHT, spaceAfter=0)
    style("cell_head", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=QUIET, spaceAfter=0)
    style("cell_head_r", fontName="Helvetica-Bold", fontSize=7.5, leading=10, alignment=TA_RIGHT, textColor=QUIET, spaceAfter=0)
    style("band_value", fontName="Helvetica-Bold", fontSize=11, leading=13, alignment=TA_CENTER, textColor=ACCENT, spaceAfter=0)
    style("toc0", fontName="Helvetica-Bold", fontSize=10.5, leading=17, textColor=ACCENT)
    style("toc1", fontSize=9, leading=13, leftIndent=16, textColor=INK)
    style("pkg_title", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=MEDIA_HUB_RULE, spaceBefore=0, spaceAfter=2, keepWithNext=1)
    style("pkg_sub", fontSize=8, leading=10.5, textColor=QUIET, spaceAfter=3)
    style("pkg_leaf_image", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=IMAGE_HEAD, spaceBefore=0, spaceAfter=2)
    style("pkg_leaf_sound", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=SOUND_HEAD, spaceBefore=0, spaceAfter=2)
    style("pkg_leaf_video", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=VIDEO_HEAD, spaceBefore=0, spaceAfter=2)
    style("pkg_gloss_head", fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=GLOSSARY_RULE, spaceBefore=0, spaceAfter=3, keepWithNext=1)
    style("pkg_link", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=LINK, spaceAfter=0)
    style("pkg_link_meta", fontSize=8, leading=10.5, textColor=QUIET, spaceAfter=0)
    style("pkg_page", fontName="Helvetica-Bold", fontSize=8.5, leading=11, alignment=TA_RIGHT, textColor=ACCENT, spaceAfter=0)
    return out


# --------------------------------------------------------------------------- #
# The cover
# --------------------------------------------------------------------------- #

def _cover(
    model: dict[str, Any],
    cover: dict[str, Any],
    facts: dict[str, Any],
    st: dict[str, ParagraphStyle],
) -> list[Any]:
    """Page one — dash brief: title, options, tree of counts, model bill."""
    out: list[Any] = [Spacer(1, 0.2 * inch)]
    out.append(Paragraph("DASH BRIEF", st["cover_label"]))
    out.append(Spacer(1, 2))
    piece = str(cover.get("piece") or model.get("project_id") or "")
    out.append(Paragraph(_esc(piece), st["cover_title"]))
    medium = str(cover.get("medium") or "")
    if medium:
        out.append(Paragraph(_esc(medium), st["cover_medium"]))
    note = str(cover.get("medium_note") or "")
    if note:
        out.append(Paragraph(_esc(note), st["cover_sub"]))
    out.append(Spacer(1, 2))
    out.append(HRFlowable(width="100%", thickness=1.25, color=ACCENT, spaceAfter=8))

    # --- options selected -------------------------------------------------
    out.append(Paragraph("Options selected", st["cover_section"]))
    options = list(cover.get("options") or cover.get("rows") or [])
    if not options:
        options = [{"label": "Project", "value": model.get("project_id")}]
    opt_cells = []
    for row in options:
        label = str(row.get("label") or "")
        value = row.get("value")
        if value in (None, "") and not isinstance(value, (int, float)):
            value = facts.get(label.lower().replace(" ", "_"))
        shown = (
            "<i>not recorded</i>"
            if value in (None, "")
            else _coords(_esc(str(value)))
        )
        opt_cells.append(
            [
                Paragraph(_esc(label), st["cover_label"]),
                Paragraph(shown, st["cover_value"]),
            ]
        )
    opt = Table(opt_cells, colWidths=[1.7 * inch, CONTENT_WIDTH - 1.7 * inch], hAlign="LEFT")
    opt.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("LINEBELOW", (0, 0), (-1, -2), 0.25, RULE),
            ]
        )
    )
    out.append(opt)

    # --- tree skeleton: node type amounts ---------------------------------
    tree = list(cover.get("tree") or [])
    if tree:
        out.append(Spacer(1, 8))
        out.append(Paragraph("Node types (tree skeleton)", st["cover_section"]))
        out.append(
            Paragraph(
                "Node-type amounts this run produced — cut spine first, then world.",
                st["cover_sub"],
            )
        )
        tree_cells = [
            [
                Paragraph("Node type", st["cover_label"]),
                Paragraph("Unit", st["cover_label"]),
                Paragraph("Count", st["cover_label"]),
            ]
        ]
        # Split cut spine vs world so world rows stay flat while the cut indents.
        cut_rows = [r for r in tree if r.get("group") != "world"]
        world_rows = [r for r in tree if r.get("group") == "world"]
        for index, row in enumerate(cut_rows):
            depth = int(row.get("depth") or 0)
            is_last = index == len(cut_rows) - 1
            branch = _tree_branch(depth, is_last)
            prefix = str(row.get("prefix") or "")
            label = str(row.get("label") or "")
            tree_cells.append(
                [
                    Paragraph(_esc(prefix), st["cover_value"]),
                    Paragraph(_esc(f"{branch}{label}"), st["cover_value"]),
                    Paragraph(_esc(str(row.get("count", 0))), st["cover_value"]),
                ]
            )
        if world_rows:
            tree_cells.append(
                [
                    Paragraph("", st["cover_tiny"]),
                    Paragraph(_esc("— world / registers —"), st["cover_label"]),
                    Paragraph("", st["cover_tiny"]),
                ]
            )
            for row in world_rows:
                tree_cells.append(
                    [
                        Paragraph(_esc(str(row.get("prefix") or "")), st["cover_value"]),
                        Paragraph(_esc(str(row.get("label") or "")), st["cover_value"]),
                        Paragraph(_esc(str(row.get("count", 0))), st["cover_value"]),
                    ]
                )
        tree_t = Table(
            tree_cells,
            colWidths=[0.95 * inch, CONTENT_WIDTH - 0.95 * inch - 0.85 * inch, 0.85 * inch],
            hAlign="LEFT",
        )
        tree_t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("BACKGROUND", (0, 0), (-1, 0), FAINT),
                    ("LINEBELOW", (0, 0), (-1, -2), 0.25, RULE),
                    ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                ]
            )
        )
        out.append(tree_t)

    # --- cost / tokens / model prices -------------------------------------
    cost = dict(cover.get("cost") or {})
    out.append(Spacer(1, 8))
    out.append(Paragraph("Estimated provider cost · tokens · model price", st["cover_section"]))
    if not cost.get("available"):
        out.append(
            Paragraph(
                _esc(str(cost.get("note") or "No usage report — bill not shown.")),
                st["cover_sub"],
            )
        )
    else:
        total = cost.get("total_cost_usd")
        currency = str(cost.get("currency") or "USD")
        out.append(
            Paragraph(
                _esc(
                    f"Estimated: {_money(total)} {currency}  ·  "
                    f"{int(cost.get('calls') or 0)} calls  ·  "
                    f"tokens in {int(cost.get('input_tokens') or 0):,}  ·  "
                    f"tokens out {int(cost.get('output_tokens') or 0):,}"
                ),
                st["cover_value"],
            )
        )
        models = list(cost.get("models") or [])
        if models:
            out.append(Spacer(1, 6))
            m_cells = [
                [
                    Paragraph("Model", st["cover_label"]),
                    Paragraph("Calls", st["cover_label"]),
                    Paragraph("In tok", st["cover_label"]),
                    Paragraph("Out tok", st["cover_label"]),
                    Paragraph("In $/1M", st["cover_label"]),
                    Paragraph("Out $/1M", st["cover_label"]),
                    Paragraph("Cost", st["cover_label"]),
                ]
            ]
            for m in models:
                m_cells.append(
                    [
                        Paragraph(_esc(str(m.get("model") or "")), st["cover_tiny"]),
                        Paragraph(_esc(str(m.get("calls") or 0)), st["cover_tiny"]),
                        Paragraph(_esc(f"{int(m.get('input_tokens') or 0):,}"), st["cover_tiny"]),
                        Paragraph(_esc(f"{int(m.get('output_tokens') or 0):,}"), st["cover_tiny"]),
                        Paragraph(_esc(_rate(m.get("price_input_per_1m"))), st["cover_tiny"]),
                        Paragraph(_esc(_rate(m.get("price_output_per_1m"))), st["cover_tiny"]),
                        Paragraph(_esc(_money(m.get("total_cost_usd"))), st["cover_tiny"]),
                    ]
                )
            widths = [1.35 * inch, 0.5 * inch, 0.7 * inch, 0.7 * inch, 0.7 * inch, 0.75 * inch, 0.7 * inch]
            m_t = Table(m_cells, colWidths=widths, hAlign="LEFT")
            m_t.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 2),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                        ("LEFTPADDING", (0, 0), (-1, -1), 1),
                        ("BACKGROUND", (0, 0), (-1, 0), FAINT),
                        ("LINEBELOW", (0, 0), (-1, -2), 0.25, RULE),
                        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                        ("ALIGN", (0, 0), (0, -1), "LEFT"),
                    ]
                )
            )
            out.append(m_t)
            # price note under table
            notes = sorted({
                str(m.get("price_note") or "")
                for m in models
                if m.get("price_note")
            })
            if notes:
                out.append(Spacer(1, 4))
                out.append(Paragraph(_esc(" · ".join(notes)), st["cover_sub"]))

    siblings = str(cover.get("siblings") or "")
    if siblings:
        out.append(Spacer(1, 10))
        out.append(Paragraph(_coords(_esc(siblings)), st["cover_sub"]))
    return out


def _tree_branch(depth: int, is_last: bool) -> str:
    """ASCII skeleton indent — Helvetica has no box-drawing glyphs."""
    if depth <= 0:
        return ""
    pad = "  " * (depth - 1)
    tip = "`- " if is_last else "|- "
    return f"{pad}{tip}"


def _money(value: Any) -> str:
    try:
        return f"${float(value):.4f}"
    except (TypeError, ValueError):
        return "—"


def _rate(value: Any) -> str:
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return "—"


# --------------------------------------------------------------------------- #
# The contents
# --------------------------------------------------------------------------- #

def _contents(st: dict[str, ParagraphStyle]) -> list[Any]:
    toc = TableOfContents()
    toc.levelStyles = [st["toc0"], st["toc1"]]
    toc.dotsMinLevel = 0
    head = Paragraph("Contents", st["h2"])
    head._sa_head = "Contents"
    return [head, Spacer(1, 6), toc]


# --------------------------------------------------------------------------- #
# Parts and sections
# --------------------------------------------------------------------------- #

def _part(section: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """A part divider. Each opens a page, so its contents entry means something."""
    title = str(section.get("heading") or "")
    head = Paragraph(_esc(title), st["part"])
    head._sa_level = 0
    head._sa_head = title
    head._sa_bookmark = _bookmark_name(f"part_{title}")
    head._sa_outline = title
    head._sa_outline_level = 0
    return [
        PageBreak(),
        head,
        HRFlowable(width="100%", thickness=1.2, color=ACCENT, spaceAfter=10),
    ]


def _section(
    section: dict[str, Any],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
    *,
    legend: bool = False,
) -> list[Any]:
    heading = str(section.get("heading") or "Section")
    section_id = str(section.get("id") or "")
    head = Paragraph(_esc(heading), st["h2"])
    head._sa_level = 1
    head._sa_head = heading
    head._sa_bookmark = _bookmark_name(f"sec_{section_id or heading}")
    head._sa_outline = heading
    head._sa_outline_level = 1
    out: list[Any] = [head, HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=5)]
    for line in section.get("body") or []:
        if str(line).strip():
            out.append(Paragraph(_coords(_esc(str(line))), st["lead"]))
    if legend:
        out.extend(_legend(st))

    items = list(section.get("items") or [])
    # Package part: glossary with page links, then color-coded frame containers.
    if section_id == "packages" or any(
        str(i.get("kind") or "") in ("package", "package_index") for i in items
    ):
        out.extend(_packages_section_body(items, st, folios))
    else:
        for item in items:
            out.extend(_item(item, st, folios))
    out.append(Spacer(1, 6))
    return out


def _bookmark_name(raw: str) -> str:
    """Safe PDF destination name (ASCII, no spaces)."""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", str(raw).strip())
    return f"sa_{cleaned[:100]}" if cleaned else "sa_dest"


def _packages_section_body(
    items: list[dict[str, Any]],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
) -> list[Any]:
    """Glossary, pass banners, then leaf containers in document order.

    Model emits three passes (IMAGE → VIDEO → DIALOGUE); items already arrive
    in that order within each section.
    """
    packages = [i for i in items if str(i.get("kind") or "") == "package"]
    indexes = [i for i in items if str(i.get("kind") or "") == "package_index"]
    passes = [i for i in items if str(i.get("kind") or "") == "package_pass"]
    others = [
        i
        for i in items
        if str(i.get("kind") or "")
        not in ("package", "package_index", "package_pass")
    ]
    out: list[Any] = []
    # Glossary jumps to IMAGE leaves (first pass) by picture id.
    image_pkgs = [
        i for i in packages if _package_leaf_kind(i) == "image"
    ]
    for index in indexes:
        out.extend(_package_index(index, image_pkgs or packages, st, folios))
    if not indexes and packages and not passes:
        out.extend(
            _package_index(
                {
                    "title": f"Package glossary ({len(packages)})",
                    "text": "Jump to IMAGE pass by picture",
                    "kind": "package_index",
                    "cid": "packages_glossary",
                    "blocks": [],
                },
                packages,
                st,
                folios,
            )
        )
    # Preserve model order: pass banner then its leaves (items already ordered).
    for item in items:
        kind = str(item.get("kind") or "")
        if kind == "package_index":
            continue  # already drawn
        if kind == "package_pass":
            out.extend(_package_pass(item, st, folios))
        elif kind == "package":
            out.extend(_package(item, st, folios))
        else:
            out.extend(_item(item, st, folios))
    return out


def _package_leaf_kind(item: dict[str, Any]) -> str:
    margin = item.get("margin") or []
    if len(margin) > 1 and margin[1]:
        return str(margin[1]).lower()
    title = str(item.get("title") or "").lower()
    if "· video" in title:
        return "video"
    if "· dialogue" in title or "· sound" in title:
        return "sound"
    return "image"




# --------------------------------------------------------------------------- #
# One item
# --------------------------------------------------------------------------- #

def _item(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """One record from the model, drawn as whatever `kind` says it is.

    Every branch below ends in the same place — the typed blocks — because the
    kind decides the heading and the page break and nothing else. A kind this
    module has never met still draws its heading and its blocks, which is what
    stops a record type added tomorrow from vanishing.
    """
    kind = str(item.get("kind") or "card")
    title = str(item.get("title") or "")
    cid = str(item.get("cid") or "")

    if kind == "group":
        out: list[Any] = [Paragraph(_coords(_esc(title)), st["h3"])]
        out.extend(_blocks(item, st, folios))
        return out

    if kind == "empty":
        out = []
        if title:
            out.append(Paragraph(_coords(_esc(title)), st["empty"]))
        out.extend(_blocks(item, st, folios))
        return out

    if kind == "gap":
        return [Paragraph(_coords(_esc(title)), st["empty"])]

    if kind == "container":
        return _container(item, st, folios)

    if kind == "story_event":
        return _story_event(item, st, folios)

    if kind == "legend":
        return _legend_block(item, st, folios)

    if kind == "indexed":
        return _indexed(item, st, folios)

    if kind == "dialogue":
        return _dialogue_entry(item, st, folios)

    if kind == "frame":
        return _frame(item, st, folios)

    if kind == "package":
        return _package(item, st, folios)

    if kind == "package_pass":
        return _package_pass(item, st, folios)

    if kind == "package_index":
        return _package_index(item, [], st, folios)

    if kind in ("unit", "event"):
        head = Paragraph(_coords(_esc(title)), st["entry"])
        if cid:
            head._sa_cid = cid
        out = [head]
        out.extend(_flags(item, st))
        out.extend(_blocks(item, st, folios))
        if cid:
            out.append(Paragraph(_esc(f"[{cid}]"), st["handle"]))
        return out

    head = Paragraph(_coords(_esc(title)), st["entry"])
    if cid:
        head._sa_cid = cid
    out = [head]
    out.extend(_flags(item, st))
    out.extend(_blocks(item, st, folios))
    if cid:
        out.append(Paragraph(_esc(f"[{cid}]"), st["handle"]))
    return out


def _container(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """A container card. Each opens a document page, because each is a scene."""
    cid = str(item.get("cid") or "")
    head = Paragraph(_coords(_esc(str(item.get("title") or ""))), st["container"])
    if cid:
        head._sa_cid = cid
    out: list[Any] = [
        PageBreak(),
        head,
        Paragraph(_esc(cid), st["handle"]),
        HRFlowable(width="100%", thickness=0.8, color=ACCENT, spaceAfter=6),
    ]
    out.extend(_flags(item, st))
    out.extend(_blocks(item, st, folios))
    return out


def _story_event(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """A `chr_` as its own inline container — full card, no forced page break."""
    cid = str(item.get("cid") or "")
    head = Paragraph(_coords(_esc(str(item.get("title") or ""))), st["story_event"])
    if cid:
        head._sa_cid = cid
    out: list[Any] = [
        HRFlowable(width="100%", thickness=0.7, color=ACCENT, spaceBefore=6, spaceAfter=4),
        head,
    ]
    if cid:
        out.append(Paragraph(_esc(cid), st["handle"]))
    # Lane / order in the margin style when present
    margin = [str(m) for m in item.get("margin") or [] if str(m).strip()]
    if margin or item.get("number"):
        bits = []
        if item.get("number"):
            bits.append(f"#{item.get('number')}")
        bits.extend(margin)
        out.append(Paragraph(_esc(" · ".join(bits)), st["block_label"]))
    out.extend(_flags(item, st))
    out.extend(_blocks(item, st, folios))
    return out


def _legend_block(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """Scene-level legend of `chr_` details — tinted so it separates from table/graphic."""
    title = str(item.get("title") or "Legend")
    head = Paragraph(_coords(_esc(title)), st["legend_title"])
    body: list[Any] = [head]
    for block in item.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "table":
            body.extend(_table(block, st, folios, available_width=CONTENT_WIDTH - 16))
        else:
            body.extend(_block(block, st, folios))
    # Wrap in a single-cell table for the tint band
    # A scene/page may cite more events than fit on one physical PDF page.
    # Let the inner event table paginate rather than making the tint wrapper
    # an indivisible row. Never trim authored events to satisfy page height.
    cell = Table([[body]], colWidths=[CONTENT_WIDTH], splitInRow=1)
    cell.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), FAINT),
                ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return [Spacer(1, 6), cell, Spacer(1, 4)]


def _frame(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """A frame card, ruled off from the one above it.

    Ruled rather than boxed: a frame that carries a long composition note has to
    be able to break across a page, and a box cannot.
    """
    cid = str(item.get("cid") or "")
    head = Paragraph(_coords(_esc(str(item.get("title") or ""))), st["frame_title"])
    if cid:
        head._sa_cid = cid
        head._sa_bookmark = _bookmark_name(cid)
        head._sa_outline = str(item.get("title") or cid)[:80]
        head._sa_outline_level = 2
    out: list[Any] = [
        HRFlowable(width="100%", thickness=0.4, color=RULE, spaceBefore=7, spaceAfter=3),
        head,
    ]
    out.extend(_flags(item, st))
    out.extend(_blocks(item, st, folios))
    if cid:
        out.append(Paragraph(_esc(f"[{cid}]"), st["handle"]))
    return out


# --------------------------------------------------------------------------- #
# Package bundles — color containers + glossary click-through
# --------------------------------------------------------------------------- #

_LEAF_MARKERS: tuple[tuple[str, str, Any, Any, str], ...] = (
    # marker in note text, display title, fill, rule, style key
    ("§IMAGE§", "IMAGE · still / vision", IMAGE_TINT, IMAGE_RULE, "pkg_leaf_image"),
    ("§SOUND§", "SOUND · audio / speakers", SOUND_TINT, SOUND_RULE, "pkg_leaf_sound"),
    ("§VIDEO§", "VIDEO · motion / chain", VIDEO_TINT, VIDEO_RULE, "pkg_leaf_video"),
)


def _package_index(
    item: dict[str, Any],
    packages: list[dict[str, Any]],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
) -> list[Any]:
    """Clickable glossary: picture → package page. Settles across multiBuild passes."""
    title = str(item.get("title") or "Package glossary")
    gloss_cid = str(item.get("cid") or "packages_glossary")
    gloss_bm = _bookmark_name("packages_glossary")
    head = Paragraph(_esc(title), st["pkg_gloss_head"])
    head._sa_head = title
    head._sa_level = 1

    # Header band only (must fit one page) — jump table flows freely below.
    header_bits: list[Any] = [head]
    summary = str(item.get("text") or "")
    if summary:
        header_bits.append(Paragraph(_esc(summary), st["pkg_sub"]))
    for block in item.get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "note":
            header_bits.append(
                Paragraph(_coords(_esc(str(block.get("text") or ""))), st["note"])
            )
    header_bits.append(Paragraph("Jump to IMAGE pass (by picture)", st["block_label"]))
    header = Table([[header_bits]], colWidths=[CONTENT_WIDTH])
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), GLOSSARY_TINT),
                ("BOX", (0, 0), (-1, -1), 1.2, GLOSSARY_RULE),
                ("LINEBEFORE", (0, 0), (0, 0), 4, GLOSSARY_RULE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )

    out: list[Any] = [
        Spacer(1, 8),
        _BookmarkAnchor(gloss_bm, outline="Package glossary", level=2, cid=gloss_cid),
        header,
        Spacer(1, 4),
    ]

    # Clickable jump list — splits across pages (repeat header row).
    if packages:
        rows: list[list[Any]] = [
            [
                Paragraph("Picture / media hub", st["cell_head"]),
                Paragraph("Kind", st["cell_head"]),
                Paragraph("Summary", st["cell_head"]),
                Paragraph("Page", st["cell_head_r"]),
            ]
        ]
        for pack in packages:
            pic = ""
            margin = pack.get("margin") or []
            if margin:
                pic = str(margin[0])
            leaf_cid = str(pack.get("cid") or "")
            if not pic and leaf_cid.startswith(("image_", "video_", "sound_", "media_")):
                for prefix in ("image_", "video_", "sound_", "media_"):
                    if leaf_cid.startswith(prefix):
                        pic = leaf_cid[len(prefix) :]
                        break
            # Glossary destinations land on the IMAGE pass card for that picture.
            dest = _bookmark_name(pic or leaf_cid or pack.get("title") or "pkg")
            label = _esc(pic or leaf_cid or str(pack.get("title") or "package"))
            link = f'<link href="#{dest}" color="#0B4F8A"><u>{label}</u></link>'
            meta = _esc(str(pack.get("text") or "")[:70])
            kind = "panel" if pic.startswith("panel_") else "frame"
            folio_key = pic or leaf_cid
            rows.append(
                [
                    Paragraph(link, st["pkg_link"]),
                    Paragraph(_esc(kind), st["pkg_link_meta"]),
                    Paragraph(meta, st["pkg_link_meta"]),
                    _Ref(folio_key, folios, st["pkg_page"])
                    if folio_key
                    else Paragraph("—", st["pkg_page"]),
                ]
            )
        jump = Table(
            rows,
            colWidths=[
                CONTENT_WIDTH * 0.34,
                CONTENT_WIDTH * 0.10,
                CONTENT_WIDTH * 0.44,
                CONTENT_WIDTH * 0.12,
            ],
            repeatRows=1,
            hAlign="LEFT",
        )
        jump.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), GLOSSARY_TINT),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, FAINT]),
                    ("BOX", (0, 0), (-1, -1), 0.6, GLOSSARY_RULE),
                    ("LINEBELOW", (0, 0), (-1, -2), 0.25, RULE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        out.append(jump)
        out.append(Spacer(1, 6))

    # Dense audit table (also free-flowing so it can split).
    for block in item.get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "table":
            out.append(Paragraph("Audit table", st["block_label"]))
            out.extend(_table(block, st, folios))
            out.append(Spacer(1, 6))

    return out


def _package_pass(
    item: dict[str, Any],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
) -> list[Any]:
    """Full-width pass banner (IMAGE / VIDEO / DIALOGUE) before its leaf row."""
    title = str(item.get("title") or "Pass")
    margin = item.get("margin") or []
    leaf = str(margin[0]) if margin else "image"
    tint, rule, style_key = _leaf_chrome(leaf)
    cid = str(item.get("cid") or "")
    summary = str(item.get("text") or "")

    head = Paragraph(_esc(title), st[style_key])
    body: list[Any] = [head]
    if summary:
        body.append(Paragraph(_esc(summary), st["pkg_sub"]))
    for block in item.get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "note":
            text = str(block.get("text") or "")
            for tag, *_ in _LEAF_MARKERS:
                text = text.replace(tag, "").strip()
            if text:
                body.append(Paragraph(_coords(_esc(text)), st["note"]))

    band = Table([[body]], colWidths=[CONTENT_WIDTH])
    band.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tint),
                ("BOX", (0, 0), (-1, -1), 1.4, rule),
                ("LINEBEFORE", (0, 0), (0, 0), 6, rule),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    out: list[Any] = [
        Spacer(1, 12),
        _BookmarkAnchor(
            _bookmark_name(cid or f"pass_{leaf}"),
            outline=title[:80],
            level=2,
            cid=cid or None,
        ),
        band,
        Spacer(1, 6),
    ]
    return out


def _leaf_chrome(leaf: str) -> tuple[Any, Any, str]:
    """Fill, rule, and style key for a leaf kind (image | video | sound)."""
    key = (leaf or "image").lower()
    if key in ("sound", "dialogue", "audio"):
        return SOUND_TINT, SOUND_RULE, "pkg_leaf_sound"
    if key == "video":
        return VIDEO_TINT, VIDEO_RULE, "pkg_leaf_video"
    return IMAGE_TINT, IMAGE_RULE, "pkg_leaf_image"


def _package(
    item: dict[str, Any],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
) -> list[Any]:
    """One picture's single leaf in a color container (pass-ordered, not interleaved)."""
    title = str(item.get("title") or "package")
    leaf_cid = str(item.get("cid") or "")
    margin = item.get("margin") or []
    picture_id = str(margin[0]) if margin else ""
    leaf = str(margin[1]) if len(margin) > 1 else ""
    if not leaf:
        # Infer from title suffix · image|video|dialogue
        low = title.lower()
        if "· video" in low or low.endswith("video"):
            leaf = "video"
        elif "· dialogue" in low or "· sound" in low or low.endswith("dialogue"):
            leaf = "sound"
        else:
            leaf = "image"
    tint, rule, style_key = _leaf_chrome(leaf)

    head = Paragraph(_coords(_esc(title)), st[style_key])
    dest = _bookmark_name(leaf_cid or f"{picture_id}_{leaf}" or title)

    sub_bits = []
    if picture_id:
        sub_bits.append(picture_id)
    if leaf_cid:
        sub_bits.append(leaf_cid)
    if leaf:
        sub_bits.append(leaf if leaf != "sound" else "dialogue")
    summary = str(item.get("text") or "")
    if summary:
        sub_bits.append(summary)

    body: list[Any] = [head]
    if sub_bits:
        body.append(Paragraph(_esc(" · ".join(sub_bits)), st["pkg_sub"]))
    # Nav: glossary + sibling passes
    gloss = _bookmark_name("packages_glossary")
    pass_links = (
        f'<link href="#{gloss}" color="#0B4F8A"><u>↑ glossary</u></link>'
        f' · <link href="#{_bookmark_name("packages_pass_image")}" color="#0B4F8A"><u>IMAGE</u></link>'
        f' · <link href="#{_bookmark_name("packages_pass_video")}" color="#0B4F8A"><u>VIDEO</u></link>'
        f' · <link href="#{_bookmark_name("packages_pass_dialogue")}" color="#0B4F8A"><u>DIALOGUE</u></link>'
    )
    body.append(Paragraph(pass_links, st["pkg_link_meta"]))
    body.extend(_flags(item, st))
    body.extend(_package_blocks(item, st, folios))
    if leaf_cid:
        body.append(Paragraph(_esc(f"[{leaf_cid}]"), st["handle"]))

    shell = Table([[body]], colWidths=[CONTENT_WIDTH], splitInRow=1)
    shell.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tint),
                ("BOX", (0, 0), (-1, -1), 1.0, rule),
                ("LINEBEFORE", (0, 0), (0, 0), 5, rule),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    anchors: list[Any] = [
        Spacer(1, 6),
        _BookmarkAnchor(dest, outline=title[:80], level=3, cid=leaf_cid or None),
    ]
    # Glossary jumps to IMAGE leaf by picture id — only stamp picture dest on image pass.
    if picture_id and leaf == "image":
        anchors.append(
            _BookmarkAnchor(
                _bookmark_name(picture_id),
                outline=None,
                level=3,
                cid=picture_id,
            )
        )
        # Also media hub for older links
        anchors.append(
            _BookmarkAnchor(
                _bookmark_name(f"media_{picture_id}"),
                outline=None,
                level=3,
                cid=f"media_{picture_id}",
            )
        )
    anchors.append(shell)
    return anchors


def _package_blocks(
    item: dict[str, Any],
    st: dict[str, ParagraphStyle],
    folios: dict[str, int],
) -> list[Any]:
    """Walk package blocks; wrap each IMAGE/SOUND/VIDEO run in a color band."""
    blocks = [b for b in (item.get("blocks") or []) if isinstance(b, dict)]
    if not blocks:
        return []

    out: list[Any] = []
    # Split into prologue + leaf groups by §IMAGE§ / §SOUND§ / §VIDEO§ markers.
    groups: list[tuple[str | None, list[dict[str, Any]]]] = [(None, [])]
    for block in blocks:
        leaf = _leaf_of_block(block)
        if leaf is not None:
            groups.append((leaf, [block]))
        else:
            groups[-1][1].append(block)

    for leaf, group in groups:
        if not group:
            continue
        if leaf is None:
            for block in group:
                out.extend(_block(block, st, folios))
            continue
        marker, title, tint, rule, style_key = next(
            m for m in _LEAF_MARKERS if m[0] == leaf
        )
        leaf_body: list[Any] = []
        # First block is the marker note — render as header strip.
        first = group[0]
        header_text = title
        raw = str(first.get("text") or "")
        if "—" in raw or "·" in raw:
            # Use rest of note after marker tag as subtitle
            rest = raw
            for tag, *_ in _LEAF_MARKERS:
                rest = rest.replace(tag, "").strip()
            if rest:
                header_text = rest[:120]
        head_para = Paragraph(_esc(header_text), st[style_key])
        leaf_body.append(head_para)
        for block in group[1:]:
            leaf_body.extend(_block(block, st, folios))
        band = Table([[leaf_body]], colWidths=[CONTENT_WIDTH - 20], splitInRow=1)
        band.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), tint),
                    ("BOX", (0, 0), (-1, -1), 0.7, rule),
                    ("LINEBEFORE", (0, 0), (0, 0), 3.5, rule),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        out.append(Spacer(1, 5))
        out.append(band)
    return out


def _leaf_of_block(block: dict[str, Any]) -> str | None:
    if str(block.get("type") or "") != "note":
        return None
    text = str(block.get("text") or "")
    for marker, *_ in _LEAF_MARKERS:
        if marker in text:
            return marker
    return None


def _indexed(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """One index event, numbered down the page with its lane in the margin.

    The number is the reading order — the order the source tells it in — and the
    lane beside it is the thread the event was declared on, which is where story
    order lives. Neither is computed here: the model already ordered the page and
    already named the lane, and this puts the two in one eyeline.
    """
    cid = str(item.get("cid") or "")
    margin: list[Any] = [Paragraph(_esc(str(item.get("number") or "")), st["margin_num"])]
    for lane in item.get("margin") or []:
        margin.append(Paragraph(_esc(str(lane)), st["margin_lane"]))
    head = Paragraph(_coords(_esc(str(item.get("title") or ""))), st["entry"])
    if cid:
        head._sa_cid = cid
    body: list[Any] = [head]
    body.extend(_flags(item, st))
    body.extend(_blocks(item, st, folios))
    table = Table([[margin, body]], colWidths=[74, CONTENT_WIDTH - 74], splitInRow=1)
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 8),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LINEABOVE", (0, 0), (-1, 0), 0.25, RULE),
            ]
        )
    )
    return [table]


def _flags(item: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """The findings this card carries, drawn inside it.

    `flags` is a field of the record the model emits, so omitting them would mean
    dropping a field that was handed over rather than merely forgetting to add
    one. Nothing here is scored and no finding is called an error: the kind is
    the label and the sentence is the model's.
    """
    found = [f for f in item.get("flags") or [] if isinstance(f, dict)]
    if not found:
        return []
    body: list[Any] = []
    for flag in found:
        body.append(Paragraph(_esc(str(flag.get("kind") or "")).upper(), st["flag_kind"]))
        body.append(Paragraph(_coords(_esc(str(flag.get("detail") or ""))), st["flag"]))
        evidence = [str(e) for e in flag.get("evidence") or []]
        if evidence:
            body.append(
                Paragraph(
                    '<font name="Courier" size="7">' + _esc(", ".join(evidence)) + "</font>",
                    st["flag"],
                )
            )
        body.append(Spacer(1, 3))
    box = Table([[body]], colWidths=[CONTENT_WIDTH])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), FLAG_TINT),
                ("LINEBEFORE", (0, 0), (0, 0), 2.5, FLAG_RULE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return [box, Spacer(1, 5)]


# --------------------------------------------------------------------------- #
# The blocks — one function per type, and no parsing in any of them
# --------------------------------------------------------------------------- #

def _blocks(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    out: list[Any] = []
    for block in item.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        out.extend(_block(block, st, folios))
    return out


def _block(block: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    kind = str(block.get("type") or "")
    if kind == "fields":
        return _fields(block, st)
    if kind == "prose":
        return _prose(block, st)
    if kind == "runs":
        return _runs(block, st)
    if kind == "table":
        return _table(block, st, folios)
    if kind == "lines":
        return _lines(block, st, folios)
    if kind == "band":
        return _band(block, st)
    if kind == "note":
        return [Paragraph(_coords(_esc(str(block.get("text") or ""))), st["note"])]
    # A block type this module has never met. Its label and its text are printed
    # rather than dropped: a block added tomorrow must not vanish silently.
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_esc(str(block["label"])), st["run_label"]))
    if block.get("text"):
        out.append(Paragraph(_coords(_esc(str(block["text"]))), st["prose"]))
    return out


def _fields(block: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """Labelled key/value rows. An audit field is tinted rather than hidden.

    `canon.is_audit_field` names the arithmetic an agent did about its own sweep.
    It is held out of every other agent's payload and the wiki is the one surface
    allowed to see it, so it is drawn — marked, so a reader can tell an agent's
    self-check from the story.
    """
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_esc(str(block["label"])), st["run_label"]))
    for row in block.get("rows") or []:
        if not isinstance(row, dict):
            continue
        label = str(row.get("label") or "")
        value = str(row.get("value") or "")
        style = st["field_audit"] if row.get("audit") else st["field"]
        head = (
            f'<font name="Helvetica-Bold" color="#5C6873" size="8">{_esc(label)}</font>&nbsp;&nbsp;'
            if label
            else ""
        )
        out.append(Paragraph(head + _coords(_esc(value)), style))
    return out


def _prose(block: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_esc(str(block["label"])), st["run_label"]))
    text = str(block.get("text") or "")
    if text:
        # Preserve newlines in gen prompts (reportlab collapses bare \\n).
        body = _coords(_esc(text)).replace("\n", "<br/>")
        out.append(Paragraph(body, st["prose"]))
    return out


def _runs(block: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_coords(_esc(str(block["label"]))), st["run_label"]))
    for line in block.get("items") or []:
        out.append(Paragraph(_coords(_esc(str(line))), st["block_in"]))
    return out


def _table(block: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int],
           *, available_width: float = CONTENT_WIDTH) -> list[Any]:
    """Columns the model already split. Nothing here is read back out of a string.

    A row whose last cell is the word `group` is a subtotal and is banded; that
    is the one presentational convention the table carries, and it is a value in
    a column rather than a shape this module infers.
    """
    columns = [str(c) for c in block.get("columns") or []]
    rows = [list(r) for r in block.get("rows") or [] if isinstance(r, (list, tuple))]
    if not columns and not rows:
        return []
    align = [str(a) for a in block.get("align") or []]
    align += ["l"] * (len(columns) - len(align))
    widths = [float(w) for w in block.get("widths") or []]

    # A trailing zero-width column is a marker the model wrote for this module
    # and not a column anybody reads. It is dropped from the drawing and its
    # value is read as the row's banding.
    marker = len(widths) == len(columns) and widths and widths[-1] == 0
    span = len(columns) - 1 if marker else len(columns)

    cells: list[list[Any]] = [
        [
            Paragraph(
                _esc(name),
                st["cell_head_r"] if align[i] in ("r", PAGE_REF) else st["cell_head"],
            )
            for i, name in enumerate(columns[:span])
        ]
    ]
    style: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, ACCENT),
        ("BACKGROUND", (0, 0), (-1, 0), FAINT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.white]),
    ]
    for row in rows:
        index = len(cells)
        banded = marker and len(row) > span and str(row[span]).strip() == "group"
        drawn: list[Any] = []
        for i in range(span):
            value = str(row[i]) if i < len(row) else ""
            if align[i] == PAGE_REF:
                # The cell holds a cid; the column prints the page it landed on.
                drawn.append(_Ref(value, folios, st["cell_r"]) if value else Paragraph("—", st["cell_r"]))
                continue
            drawn.append(
                Paragraph(
                    _coords(_esc(value)),
                    st["cell_r"] if align[i] == "r" else st["cell"],
                )
            )
        cells.append(drawn)
        if banded:
            style.append(("BACKGROUND", (0, index), (-1, index), FAINT))
            style.append(("LINEABOVE", (0, index), (-1, index), 0.4, RULE))

    scaled = [width * available_width / CONTENT_WIDTH for width in _widths(widths[:span], span)]
    table = Table(cells, colWidths=scaled, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle(style))
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_esc(str(block["label"])), st["run_label"]))
    out.append(table)
    out.append(Spacer(1, 4))
    return out


def _widths(widths: list[float], count: int) -> list[float]:
    """The model's proportions, scaled to the content width.

    The model writes widths in points against a nominal 450-point measure so it
    can say *this column is twice that one* without knowing the page size. A
    table whose widths do not add up is scaled rather than refused: a column
    slightly too narrow is legible and a refused table is not.
    """
    if not widths or len(widths) != count:
        return [CONTENT_WIDTH / max(1, count)] * max(1, count)
    total = sum(widths)
    if total <= 0:
        return [CONTENT_WIDTH / max(1, count)] * max(1, count)
    return [w * (CONTENT_WIDTH / total) for w in widths]


def _band(block: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """The cut band: one cell per medium, holding how many containers hold this.

    It is what makes *the comic's cast is not a comic cast* true on the page
    rather than asserted in a lead paragraph.
    """
    cells = [c for c in block.get("rows") or [] if isinstance(c, dict)]
    if not cells:
        return []
    drawn = [
        Paragraph(
            f'{_esc(str(cell.get("value", 0)))}<br/>'
            f'<font size="6" color="#5C6873">{_esc(str(cell.get("label") or "").upper())}</font>',
            st["band_value"],
        )
        for cell in cells
    ]
    width = min(CONTENT_WIDTH, 92.0 * len(drawn))
    table = Table([drawn], colWidths=[width / len(drawn)] * len(drawn), hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), FAINT),
                ("BOX", (0, 0), (-1, -1), 0.4, RULE),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, RULE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [Spacer(1, 3), table, Spacer(1, 5)]


# --------------------------------------------------------------------------- #
# Dialogue — the one visual decision that matters
# --------------------------------------------------------------------------- #

def _legend(st: dict[str, ParagraphStyle]) -> list[Any]:
    """What the tint means, on the first dialogue page, once.

    Drawn only where the document contains an authored line at all. A legend for
    a mark nothing carries would have the page imply a distinction this run never
    made, and under STRICT the absence of both is the proof.
    """
    sample = _dialogue_rows(
        [
            {
                "speaker_name": "SPEAKER",
                "line": "A line the source carries, reproduced verbatim.",
                "cid": "dlg_0000",
                "authored": False,
            },
            {
                "speaker_name": "SPEAKER",
                "line": f"{AUTHORED_MARK}A line the pipeline wrote, reproduced verbatim.",
                "cid": "dlgx_0000",
                "authored": True,
            },
        ],
        st,
    )
    body = [
        Paragraph("<b>How to read this section</b>", st["legend"]),
        Paragraph(
            f"A line set plain, with <b>{SOURCE_LABEL}</b> in the margin, is carried by the "
            f"source. A line set on a tint behind a heavy rule, with "
            f"<b>{AUTHORED_MARK} {AUTHORED_LABEL}</b> in the margin, was written by the "
            f"pipeline under a freedom tier and is not in the source. The dagger travels "
            f"with the words wherever they are quoted. Where an authored line rewords a "
            f"source line, the source line is printed immediately above it, and both are "
            f"verbatim.",
            st["legend"],
        ),
        Paragraph(
            "A line whose mode is <b>indirect</b>, <b>implied</b> or <b>narration</b> "
            "carries its mode beside the speaker and is never set as speech: its words "
            "are the source's own sentence <i>about</i> a saying, not the saying. A "
            "speaker reached by inference or never named carries a raised question mark "
            "and the attribution spelled out. That is a label and never a doubt.",
            st["legend"],
        ),
        Spacer(1, 4),
        *sample,
        Spacer(1, 6),
    ]
    box = Table([[body]], colWidths=[CONTENT_WIDTH])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return [box, Spacer(1, 10)]


def _dialogue_entry(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """One dialogue block: a heading, the rows set as a script, then its blocks."""
    title = str(item.get("title") or "")
    cid = str(item.get("cid") or "")
    out: list[Any] = []
    if title:
        head = Paragraph(_coords(_esc(title)), st["h3"])
        if cid:
            head._sa_cid = cid
        out.append(head)
    rows = item.get("dialogue_block")
    if isinstance(rows, list) and rows:
        out.extend(_dialogue_rows(rows, st))
    out.extend(_blocks(item, st, folios))
    return out


def _lines(block: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_esc(str(block["label"])), st["run_label"]))
    rows = [r for r in block.get("rows") or [] if isinstance(r, dict)]
    out.extend(_dialogue_rows(rows, st))
    return out


def _dialogue_rows(rows: list[dict[str, Any]], st: dict[str, ParagraphStyle]) -> list[Any]:
    """A run of extracted lines as italic blocks, each tagged by kind · id · tags."""
    known = [row for row in rows if isinstance(row, dict)]
    out: list[Any] = []
    for row in known:
        out.extend(_dialogue_row(row, st))
        out.append(Spacer(1, 4))
    return out


def _dialogue_row(row: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """One extract: tag chip (kind · id · origin · tags) + italic delivered text.

    Dialogue and other coordinate-pulled materials share this shape so a reader
    always sees *what was pulled* and *where it came from*, not a bare rehydrate.
    """
    name = str(row.get("speaker_name") or row.get("speaker_id") or "").strip()
    mode = str(row.get("direction") or row.get("mode") or "").strip()
    attribution = str(row.get("attribution") or "").strip()
    uncertain = bool(row.get("uncertain"))
    line = str(row.get("line") or "").strip()
    cid = str(row.get("cid") or "")
    authored = bool(row.get("authored"))
    origin = str(row.get("origin") or ("authored" if authored else "source")).upper()
    kind = str(row.get("kind") or _kind_tag_from_cid(cid)).upper()
    rewords = str(row.get("rewords") or "")
    tags = [str(t) for t in (row.get("tags") or []) if str(t).strip()]
    coords = str(row.get("coords") or "").strip()

    # --- tag line: kind · id · SOURCE|AUTHORED · tags · coords ------------
    tag_bits = [kind]
    if cid:
        tag_bits.append(cid)
    if authored:
        tag_bits.append(f"{AUTHORED_MARK} {AUTHORED_LABEL}")
    else:
        tag_bits.append(SOURCE_LABEL if origin != "MISSING" else "MISSING")
    if tags:
        tag_bits.append(" · ".join(tags))
    if coords:
        tag_bits.append(coords)
    if rewords:
        tag_bits.append(f"rewords {rewords}")
    tag_line = " · ".join(tag_bits)

    # --- speaker meta (optional) -----------------------------------------
    meta_parts: list[str] = []
    if name:
        meta = name.upper()
        if uncertain:
            meta += "?"
        meta_parts.append(meta)
    if mode:
        meta_parts.append(mode)
    if attribution:
        meta_parts.append(f"attribution {attribution}")
    if row.get("speaker_gap"):
        meta_parts.append(str(row["speaker_gap"]))

    if row.get("missing"):
        line = "no node declares this extract"

    body: list[Any] = [
        Paragraph(_esc(tag_line), st["extract_tag"]),
    ]
    if meta_parts:
        body.append(Paragraph(_esc(" · ".join(meta_parts)), st["extract_meta"]))
    # Always italic — this is pulled material, not card prose.
    body.append(
        Paragraph(
            f"<i>{_coords(_esc(line))}</i>" if line else "<i>no line recorded</i>",
            st["line"],
        )
    )

    tint = AUTHORED_TINT if authored else FAINT
    rule = AUTHORED_RULE if authored else RULE
    box = Table([[body]], colWidths=[CONTENT_WIDTH - 12])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tint),
                ("BOX", (0, 0), (-1, -1), 0.4, rule),
                ("LINEBEFORE", (0, 0), (0, 0), 2.5 if authored else 1.25, rule),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return [box]


def _kind_tag_from_cid(cid: str) -> str:
    if not cid:
        return "extract"
    head, _, _ = cid.partition("_")
    return head or "extract"


def _has_authored(sections: list[dict[str, Any]]) -> bool:
    for section in sections:
        for item in section.get("items") or []:
            if _rows_carry_authored(item.get("dialogue_block")):
                return True
            for block in item.get("blocks") or []:
                if isinstance(block, dict) and _rows_carry_authored(block.get("rows")):
                    return True
    return False


def _rows_carry_authored(rows: Any) -> bool:
    if not isinstance(rows, list):
        return False
    return any(isinstance(row, dict) and row.get("authored") for row in rows)


# --------------------------------------------------------------------------- #
# Text
# --------------------------------------------------------------------------- #

def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def _coords(escaped: str) -> str:
    """Every coordinate in the text, set in the form `intake.span` spells them.

    Runs over already-escaped markup, which is safe because a coordinate carries
    none of the three characters escaping touches. A token `parse_spans` cannot
    read is left exactly as written — this re-spells a coordinate, it never
    decides that something is one.
    """

    def swap(match: re.Match[str]) -> str:
        token = match.group(0)
        spans = parse_spans(token)
        if not spans:
            return token
        return f'<font name="Courier" size="8">{render_spans(spans)}</font>'

    return _COORD.sub(swap, escaped)
