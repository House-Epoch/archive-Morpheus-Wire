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
from reportlab.platypus.flowables import HRFlowable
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

    style("cover_title", fontName="Helvetica-Bold", fontSize=26, leading=30, spaceAfter=6, textColor=ACCENT)
    style("cover_medium", fontName="Helvetica-Bold", fontSize=34, leading=38, spaceAfter=10, textColor=INK)
    style("cover_sub", fontSize=11, leading=15, textColor=QUIET, spaceAfter=2)
    style("cover_label", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=QUIET)
    style("cover_value", fontSize=10, leading=13)
    style("part", fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=ACCENT, spaceBefore=0, spaceAfter=8)
    style("h2", fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=ACCENT, spaceBefore=14, spaceAfter=4, keepWithNext=1)
    style("h3", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=10, spaceAfter=2, keepWithNext=1)
    style("container", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=ACCENT, spaceBefore=0, spaceAfter=2, keepWithNext=1)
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
    style("speaker", fontName="Helvetica-Bold", fontSize=8, leading=11, leftIndent=40, textColor=QUIET, spaceBefore=5, spaceAfter=0)
    style("line", fontSize=10, leading=13.4, leftIndent=40, rightIndent=24, spaceAfter=0)
    style("line_cid", fontName="Courier", fontSize=6.5, leading=9, leftIndent=40, textColor=QUIET, spaceAfter=0)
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
    """Page one, and it has one job: two runs — and two media — tellable apart.

    The medium is set large. One project now produces up to four of these files
    with near-identical front matter, and a reader holding two of them has to
    know which is which before reading a word of either.
    """
    out: list[Any] = [Spacer(1, 1.1 * inch)]
    out.append(Paragraph(_esc(str(cover.get("piece") or model.get("project_id") or "")), st["cover_title"]))
    medium = str(cover.get("medium") or "")
    if medium:
        out.append(Paragraph(_esc(medium), st["cover_medium"]))
    note = str(cover.get("medium_note") or "")
    if note:
        out.append(Paragraph(_esc(note), st["cover_sub"]))
    out.append(Spacer(1, 6))
    out.append(HRFlowable(width="100%", thickness=1, color=ACCENT, spaceAfter=14))

    rows = list(cover.get("rows") or [])
    if not rows:
        rows = [{"label": "Project", "value": model.get("project_id")}]
    cells = []
    for row in rows:
        label = str(row.get("label") or "")
        value = row.get("value")
        if value in (None, "", 0) and not isinstance(value, int):
            value = facts.get(label.lower())
        cells.append(
            [
                Paragraph(_esc(label.upper()), st["cover_label"]),
                Paragraph(
                    _coords(_esc(str(value))) if value not in (None, "") else "<i>not recorded</i>",
                    st["cover_value"],
                ),
            ]
        )
    table = Table(cells, colWidths=[1.5 * inch, CONTENT_WIDTH - 1.5 * inch], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("LINEBELOW", (0, 0), (-1, -2), 0.25, RULE),
            ]
        )
    )
    out.append(table)

    siblings = str(cover.get("siblings") or "")
    if siblings:
        out.append(Spacer(1, 18))
        out.append(Paragraph(_coords(_esc(siblings)), st["cover_sub"]))
    return out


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
    head = Paragraph(_esc(str(section.get("heading") or "")), st["part"])
    head._sa_level = 0
    head._sa_head = str(section.get("heading") or "")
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
    head = Paragraph(_esc(heading), st["h2"])
    head._sa_level = 1
    head._sa_head = heading
    out: list[Any] = [head, HRFlowable(width="100%", thickness=0.5, color=RULE, spaceAfter=5)]
    for line in section.get("body") or []:
        if str(line).strip():
            out.append(Paragraph(_coords(_esc(str(line))), st["lead"]))
    if legend:
        out.extend(_legend(st))
    for item in section.get("items") or []:
        out.extend(_item(item, st, folios))
    out.append(Spacer(1, 6))
    return out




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

    if kind == "indexed":
        return _indexed(item, st, folios)

    if kind == "dialogue":
        return _dialogue_entry(item, st, folios)

    if kind == "frame":
        return _frame(item, st, folios)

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


def _frame(item: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
    """A frame card, ruled off from the one above it.

    Ruled rather than boxed: a frame that carries a long composition note has to
    be able to break across a page, and a box cannot.
    """
    cid = str(item.get("cid") or "")
    head = Paragraph(_coords(_esc(str(item.get("title") or ""))), st["frame_title"])
    if cid:
        head._sa_cid = cid
    out: list[Any] = [
        HRFlowable(width="100%", thickness=0.4, color=RULE, spaceBefore=7, spaceAfter=3),
        head,
    ]
    out.extend(_flags(item, st))
    out.extend(_blocks(item, st, folios))
    if cid:
        out.append(Paragraph(_esc(f"[{cid}]"), st["handle"]))
    return out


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
        out.append(Paragraph(_coords(_esc(text)), st["prose"]))
    return out


def _runs(block: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    out: list[Any] = []
    if block.get("label"):
        out.append(Paragraph(_coords(_esc(str(block["label"]))), st["run_label"]))
    for line in block.get("items") or []:
        out.append(Paragraph(_coords(_esc(str(line))), st["block_in"]))
    return out


def _table(block: dict[str, Any], st: dict[str, ParagraphStyle], folios: dict[str, int]) -> list[Any]:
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

    scaled = _widths(widths[:span], span)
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
    """A run of lines as a script.

    A block that holds an authored line labels both sides of it, because that
    block exists precisely so the two can be read against each other. A block
    with nothing authored in it labels nothing: a column of SOURCE beside three
    hundred source lines is a column telling the reader what the absence of a
    tint already told them.
    """
    known = [row for row in rows if isinstance(row, dict)]
    mixed = any(row.get("authored") for row in known)
    out: list[Any] = []
    for row in known:
        out.extend(_dialogue_row(row, st, labelled=mixed))
    return out


def _dialogue_row(
    row: dict[str, Any], st: dict[str, ParagraphStyle], *, labelled: bool
) -> list[Any]:
    """Speaker, then line, blocked and indented — marked where it was authored.

    The mode and the attribution travel with the speaker rather than being
    dropped. A `dlg_` whose mode is `indirect` is the source's sentence about a
    saying and setting it as speech would put words in a mouth that never said
    them; an attribution the agent reached by inference is the agent's reading
    and says so, which is a label and never a doubt.
    """
    name = str(row.get("speaker_name") or row.get("speaker_id") or "UNKNOWN").upper()
    mode = str(row.get("direction") or row.get("mode") or "").strip()
    attribution = str(row.get("attribution") or "").strip()
    uncertain = bool(row.get("uncertain"))
    line = str(row.get("line") or "").strip()
    cid = str(row.get("cid") or "")
    authored = bool(row.get("authored"))
    rewords = str(row.get("rewords") or "")

    slug = _esc(name)
    if uncertain:
        slug += '<super><font color="#8A7A3D">?</font></super>'
    marks = [mode] if mode else []
    if attribution:
        marks.append(f"attribution {attribution}")
    if row.get("speaker_gap"):
        marks.append(str(row["speaker_gap"]))
    if marks:
        slug += f' <font name="Helvetica-Oblique">({_esc(" · ".join(marks))})</font>'

    if row.get("missing"):
        line = "no node declares this line"
    reported = bool(row.get("reported"))
    body: list[Any] = [
        Paragraph(slug, st["speaker"]),
        Paragraph(
            (f"<i>{_coords(_esc(line))}</i>" if reported else _coords(_esc(line)))
            or "<i>no line recorded</i>",
            st["line"],
        ),
    ]
    handle = cid
    if rewords:
        handle = f"{cid} rewords {rewords}"
    if handle:
        body.append(Paragraph(_esc(handle), st["line_cid"]))

    if not authored and not labelled:
        # Nothing to mark and nothing to mark it against: the plain setting is
        # the statement, and a table around it would only cost a page.
        return body

    mark = f"{AUTHORED_MARK} {AUTHORED_LABEL}" if authored else SOURCE_LABEL
    margin = Paragraph(
        _esc(mark) if authored else f'<font color="#5C6873">{_esc(mark)}</font>',
        st["margin"],
    )
    table = Table(
        [[margin, body]],
        colWidths=[62, CONTENT_WIDTH - 62],
        splitInRow=1,
    )
    style = [
        ("VALIGN", (0, 0), (0, 0), "TOP"),
        ("VALIGN", (1, 0), (1, 0), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 8),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if authored:
        style.extend(
            [
                ("BACKGROUND", (1, 0), (1, 0), AUTHORED_TINT),
                ("LINEBEFORE", (1, 0), (1, 0), 2.5, AUTHORED_RULE),
                ("LEFTPADDING", (1, 0), (1, 0), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    table.setStyle(TableStyle(style))
    return [table]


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
