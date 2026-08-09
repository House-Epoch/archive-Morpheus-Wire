"""The wiki as a page — US Letter, deterministic, no LLM anywhere near it.

This renders `wiki.model`'s section model and nothing else. It never opens the
store, never re-queries, never asks a second question of anything: the model is
the whole of its input, which is what makes the PDF diffable against
`wiki/wiki_model.json` when a page reads wrong.

**The renderer may arrange and it may rehydrate; it may not judge.** Nothing here
scores a node, ranks a section, hides a field it finds uninteresting or corrects
an id on the way to the page. Where the model hands over a malformed id, a view
this layer cannot parse, or an invoice line whose shape it does not recognise,
the text is set exactly as written. Arranging is the whole job — a field run
becomes a labelled list, an invoice becomes a table, a dialogue row becomes a
speaker and a line — and every arrangement is reversible by reading.

Four decisions are worth stating, because each is a design choice a later reader
might otherwise undo.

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

**The invoice is parsed back into columns, and a line that will not parse is
printed whole.** `usage.calculator` renders a cost as one sentence and the reader
of an invoice wants a column of right-aligned numbers, so this reads that
sentence back apart. Where the sentence does not match, the row spans the table
and carries the text verbatim — losing a billed line to a tidy table is exactly
the trade this pipeline does not make.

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
from reportlab.platypus.flowables import HRFlowable
from reportlab.platypus.tableofcontents import TableOfContents

from storyatom.intake.span import parse_spans, render_spans
from storyatom.package.rehydrate import AUTHORED_MARK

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

# `usage.calculator._cost_line`, read back apart. A row that does not match is
# printed whole rather than dropped — see the module docstring.
_COST = re.compile(
    r"^(?P<calls>[\d,]+) calls? · "
    r"in (?P<input>[\d,]+) tok \((?P<cached>[\d.]+)% cached\) · "
    r"out (?P<output>[\d,]+) tok · "
    r"(?P<cost>\$[\d.,]+)$"
)

# A field run as `wiki.model._node_text` joins it. A fragment that does not open
# with a key is a `|` inside somebody's prose, and it is glued back onto the
# value it was cut out of.
_FIELD = re.compile(r"^([A-Za-z0-9_.\-]+): ?(.*)$", re.DOTALL)

# The lane tag `wiki.model._chronology_section` appends to a chrono title.
_ON_LANE = " · on "
_STALE = " · stale"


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

    `meta` is the run's own record of itself — the piece's name, its scope and
    freedom tier, the run id, the date the run started, and the node count by
    namespace — and it is the caller's to supply because none of it is in the
    section model. Where a fact is missing the cover says so in words rather than
    leaving a blank: a cover that silently omitted the freedom tier reads exactly
    like a cover for a run that had none.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    facts = dict(meta or {})
    styles = _styles()
    title = str(wiki_model.get("title") or "Story Atom Wiki")
    piece = str(facts.get("piece") or wiki_model.get("project_id") or title)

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
        running_head=piece,
        # The whole reason two renders of one store are byte-identical: without
        # it reportlab stamps the clock into /CreationDate and hashes a document
        # id off it.
        invariant=1,
    )

    sections = list(wiki_model.get("sections") or [])
    authored = _has_authored(sections)

    story: list[Any] = []
    story.extend(_cover(wiki_model, facts, styles))
    story.append(NextPageTemplate("body"))
    story.append(PageBreak())
    story.extend(_contents(sections, styles))

    legend_owed = authored
    for section in sections:
        if section.get("id") in ("title", "dashboard"):
            continue
        kind = str(section.get("kind") or "list")
        if kind == "part":
            story.extend(_part(section, styles))
            continue
        lead_legend = legend_owed and kind == "dialogue"
        story.extend(_section(section, styles, legend=lead_legend))
        if lead_legend:
            legend_owed = False

    doc.multiBuild(story)
    return dest


# --------------------------------------------------------------------------- #
# The document
# --------------------------------------------------------------------------- #

class _Doc(BaseDocTemplate):
    """Two page templates, a running head, and the notifications the contents need.

    The head and the contents entry are both driven off marks this module hangs
    on the heading flowables themselves (`_sa_level`, `_sa_head`), so a heading
    is registered by being laid out rather than by a second list that could fall
    out of step with the first.
    """

    def __init__(self, filename: str, *, running_head: str = "", **kwargs: Any) -> None:
        super().__init__(filename, **kwargs)
        self.running_head = running_head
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
        pass would print the ninth part's name on the second page of this one.
        """
        self._head_part = ""
        self._head_section = ""

    def afterFlowable(self, flowable: Any) -> None:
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
    style("cover_sub", fontSize=11, leading=15, textColor=QUIET, spaceAfter=2)
    style("cover_label", fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=QUIET)
    style("cover_value", fontSize=10, leading=13)
    style("part", fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=ACCENT, spaceBefore=0, spaceAfter=8)
    style("h2", fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=ACCENT, spaceBefore=14, spaceAfter=4, keepWithNext=1)
    style("h3", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=10, spaceAfter=2, keepWithNext=1)
    style("lead", fontName="Helvetica-Oblique", fontSize=9, leading=12.4, textColor=QUIET, spaceAfter=6)
    style("entry", fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=7, spaceAfter=1, keepWithNext=1)
    style("frame_title", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=ACCENT, spaceBefore=2, spaceAfter=1, keepWithNext=1)
    style("field", fontSize=9, leading=12, leftIndent=11, firstLineIndent=-11, spaceAfter=1)
    style("block", fontSize=9, leading=12, leftIndent=11, spaceAfter=1)
    style("block_in", fontSize=9, leading=12, leftIndent=26, textColor=QUIET, spaceAfter=1)
    style("geometry", fontName="Helvetica-Bold", fontSize=9, leading=12, leftIndent=11, textColor=ACCENT, spaceBefore=2, spaceAfter=1)
    style("prose", fontSize=9.5, leading=13, leftIndent=11, spaceBefore=2, spaceAfter=2)
    style("handle", fontName="Courier", fontSize=7.5, leading=10, textColor=QUIET, leftIndent=11, spaceAfter=3)
    style("row", fontSize=9, leading=12, leftIndent=11, firstLineIndent=-11, spaceAfter=1)
    style("empty", fontName="Helvetica-Oblique", fontSize=9, leading=12, leftIndent=11, textColor=QUIET, spaceAfter=3)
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
    style("stat", fontName="Helvetica-Bold", fontSize=13, leading=15, alignment=TA_CENTER, textColor=ACCENT, spaceAfter=0)
    style("toc0", fontName="Helvetica-Bold", fontSize=10.5, leading=17, textColor=ACCENT)
    style("toc1", fontSize=9, leading=13, leftIndent=16, textColor=INK)
    return out


# --------------------------------------------------------------------------- #
# The cover
# --------------------------------------------------------------------------- #

def _cover(model: dict[str, Any], facts: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """Page one, and it has one job: two runs must be tellable apart from it."""
    piece = str(facts.get("piece") or model.get("project_id") or "")
    out: list[Any] = [Spacer(1, 1.4 * inch)]
    out.append(Paragraph(_esc(str(model.get("title") or "Story Atom Wiki")), st["cover_title"]))
    if piece:
        out.append(Paragraph(_esc(piece), st["cover_sub"]))
    out.append(Spacer(1, 6))
    out.append(HRFlowable(width="100%", thickness=1, color=ACCENT, spaceAfter=14))

    rows = [
        ("Project", facts.get("project_id") or model.get("project_id")),
        ("Scope", facts.get("scope")),
        ("Freedom tier", facts.get("freedom")),
        ("Run", facts.get("run")),
        ("Started", facts.get("date")),
    ]
    cells = [
        [
            Paragraph(_esc(label.upper()), st["cover_label"]),
            Paragraph(
                _coords(_esc(str(value))) if value else "<i>not recorded</i>",
                st["cover_value"],
            ),
        ]
        for label, value in rows
    ]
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
    out.append(Spacer(1, 18))

    census = _census(facts, model)
    if census:
        out.append(Paragraph("NODES BY NAMESPACE", st["cover_label"]))
        out.append(Spacer(1, 4))
        out.append(census)

    # The model's own opening section, printed where it was written to be read.
    opening = next(
        (s for s in model.get("sections") or [] if s.get("id") == "title"),
        None,
    )
    lines = [str(line) for line in (opening or {}).get("body") or [] if str(line).strip()]
    if lines:
        out.append(Spacer(1, 18))
        for line in lines:
            out.append(Paragraph(_coords(_esc(line)), st["cover_sub"]))
    return out


def _census(facts: dict[str, Any], model: dict[str, Any]) -> Any:
    """The node count by namespace, as the caller counted it.

    Falls back to the dashboard's per-part counts when no caller supplied a
    census, because a cover with no numbers on it is a cover two runs share.
    """
    counted = facts.get("namespaces")
    pairs: list[tuple[str, Any]] = []
    if isinstance(counted, (list, tuple)):
        for item in counted:
            if isinstance(item, dict):
                pairs.append((str(item.get("label") or item.get("prefix") or ""), item.get("count")))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((str(item[0]), item[1]))
    elif isinstance(counted, dict):
        pairs = [(str(key), value) for key, value in counted.items()]
    if not pairs:
        stats = next(
            (s for s in model.get("sections") or [] if s.get("kind") == "stats_grid"),
            None,
        )
        pairs = [
            (str(stat.get("label") or ""), stat.get("value"))
            for stat in (stats or {}).get("stats") or []
        ]
    if not pairs:
        return None

    columns = 4
    grid: list[list[str]] = []
    for index in range(0, len(pairs), columns):
        chunk = pairs[index:index + columns]
        row: list[str] = []
        for label, count in chunk:
            row.append(
                f'<font name="Courier" size="8">{_esc(label)}</font>'
                f'&nbsp;&nbsp;<b>{_esc(str(count))}</b>'
            )
        row.extend([""] * (columns - len(chunk)))
        grid.append(row)

    style = ParagraphStyle("sa_census", fontName="Helvetica", fontSize=8.5, leading=12, textColor=INK)
    cells = [[Paragraph(text, style) for text in row] for row in grid]
    table = Table(cells, colWidths=[CONTENT_WIDTH / columns] * columns, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


# --------------------------------------------------------------------------- #
# The contents
# --------------------------------------------------------------------------- #

def _contents(sections: list[dict[str, Any]], st: dict[str, ParagraphStyle]) -> list[Any]:
    toc = TableOfContents()
    toc.levelStyles = [st["toc0"], st["toc1"]]
    toc.dotsMinLevel = 0
    head = Paragraph("Contents", st["h2"])
    head._sa_head = "Contents"
    out: list[Any] = [head, Spacer(1, 6), toc]

    stats = next((s for s in sections if s.get("kind") == "stats_grid"), None)
    values = list((stats or {}).get("stats") or [])
    if values:
        out.append(Spacer(1, 18))
        out.append(Paragraph(_esc(str(stats.get("heading") or "Dashboard")).upper(), st["cover_label"]))
        out.append(Spacer(1, 4))
        cells = [
            Paragraph(
                f'{_esc(str(stat.get("value", 0)))}<br/>'
                f'<font size="6" color="#5C6873">{_esc(str(stat.get("label") or "").upper())}</font>',
                st["stat"],
            )
            for stat in values
        ]
        table = Table([cells], colWidths=[CONTENT_WIDTH / len(cells)] * len(cells))
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), FAINT),
                    ("BOX", (0, 0), (-1, -1), 0.4, RULE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.3, RULE),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        out.append(table)
    return out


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

    items = list(section.get("items") or [])
    kind = str(section.get("kind") or "list")
    if section.get("id") == "run":
        out.extend(_invoice(items, st))
    elif kind == "dialogue":
        for item in items:
            out.extend(_dialogue_entry(item, st))
    elif section.get("id") == "chr":
        out.extend(_chronology(items, st))
    else:
        for item in items:
            out.extend(_entry(item, st))
    out.append(Spacer(1, 6))
    return out


# --------------------------------------------------------------------------- #
# One entry
# --------------------------------------------------------------------------- #

def _entry(item: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    kind = str(item.get("kind") or "node")
    title = str(item.get("title") or "")
    text = str(item.get("text") or "")
    cid = str(item.get("cid") or "")

    if kind == "group":
        out: list[Any] = [Paragraph(_coords(_esc(title)), st["h3"])]
        out.extend(_body(text, st))
        return out

    if kind == "empty":
        out = []
        if title:
            out.append(Paragraph(_coords(_esc(title)), st["empty"]))
        if text:
            out.append(Paragraph(_coords(_esc(text)), st["empty"]))
        return out

    if kind == "row":
        head = f"<b>{_coords(_esc(title))}</b>"
        if text:
            head += f' &nbsp;<font color="#5C6873">{_coords(_esc(text))}</font>'
        return [Paragraph(head, st["row"])]

    if kind == "dialogue":
        return _dialogue_entry(item, st)

    if cid.startswith(("frame_", "panel_")):
        return _frame(title, text, st)

    out = [Paragraph(_coords(_esc(title)), st["entry"])]
    out.extend(_body(text, st))
    return out


def _frame(title: str, text: str, st: dict[str, ParagraphStyle]) -> list[Any]:
    """A frame as a compact block, ruled off from the one above it.

    Ruled rather than boxed: a frame that carries a long composition note has to
    be able to break across a page, and a box cannot.
    """
    out: list[Any] = [
        HRFlowable(width="100%", thickness=0.4, color=RULE, spaceBefore=7, spaceAfter=3),
        Paragraph(_coords(_esc(title)), st["frame_title"]),
    ]
    out.extend(_body(text, st))
    return out


def _body(text: str, st: dict[str, ParagraphStyle]) -> list[Any]:
    """A node's text as the model joined it, taken back apart into a page.

    Three shapes arrive in one string: the field run the agent wrote, joined with
    ` | `; the blocks a section expanded — a wrap, a frame's geometry, the lines
    it delivers — one per line with two-space indents for their children; and the
    prose body, with the `[cid]` handle last. Every one of them is printed, and
    nothing is reordered.
    """
    out: list[Any] = []
    for raw in text.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("[") and line.endswith("]"):
            out.append(Paragraph(_esc(line), st["handle"]))
            continue
        if line.startswith("  "):
            out.append(Paragraph(_coords(_esc(line.strip())), st["block_in"]))
            continue
        if line.startswith(("view ·", "wrap ·", "delivers ·", "story order", "gap ·")):
            out.append(Paragraph(_coords(_esc(line)), st["geometry"]))
            continue
        fields = _fields(line)
        if fields:
            out.extend(
                Paragraph(
                    f'<font name="Helvetica-Bold" color="#5C6873" size="8">{_esc(key)}</font>'
                    f'&nbsp;&nbsp;{_coords(_esc(value))}',
                    st["field"],
                )
                for key, value in fields
            )
            continue
        out.append(Paragraph(_coords(_esc(line)), st["prose"]))
    return out


def _fields(line: str) -> list[tuple[str, str]]:
    """`k: v | k: v` back apart, or `[]` where the line is not a field run.

    A fragment that does not open with a key is a `|` somebody wrote inside a
    value, and it is glued back onto the value it was cut out of rather than
    promoted to a field of its own.
    """
    parts = line.split(" | ")
    if not _FIELD.match(parts[0]):
        return []
    out: list[tuple[str, str]] = []
    for part in parts:
        match = _FIELD.match(part)
        if match is not None:
            out.append((match.group(1), match.group(2)))
        elif out:
            key, value = out[-1]
            out[-1] = (key, f"{value} | {part}")
    return out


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


def _dialogue_entry(item: dict[str, Any], st: dict[str, ParagraphStyle]) -> list[Any]:
    """One dialogue block: an optional heading, then the rows, set as a script."""
    title = str(item.get("title") or "")
    rows = item.get("dialogue_block")
    out: list[Any] = []
    # The authored section titles each block with the dagger and the reworded id;
    # the plain section titles the whole run once with the section's own name,
    # which the heading above it has already said.
    if title and title.strip().lower() not in ("dialogue", "authored dialogue"):
        out.append(Paragraph(_coords(_esc(title)), st["h3"]))
    if isinstance(rows, list) and rows:
        out.extend(_dialogue_rows(rows, st))
        return out
    text = str(item.get("text") or "")
    if text:
        out.extend(_body(text, st))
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
    """Speaker, then line, blocked and indented — and marked where it was authored."""
    name = str(row.get("speaker_name") or row.get("speaker_id") or "UNKNOWN").upper()
    direction = str(row.get("direction") or "").strip()
    line = str(row.get("line") or "").strip()
    cid = str(row.get("cid") or "")
    authored = bool(row.get("authored"))
    rewords = str(row.get("rewords") or "")

    slug = _esc(name)
    if direction:
        slug += f' <font name="Helvetica-Oblique">({_esc(direction)})</font>'
    body: list[Any] = [
        Paragraph(slug, st["speaker"]),
        Paragraph(_coords(_esc(line)) or "<i>no line recorded</i>", st["line"]),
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
            rows = item.get("dialogue_block")
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and row.get("authored"):
                    return True
    return False


# --------------------------------------------------------------------------- #
# The chrono index — two orders, one page
# --------------------------------------------------------------------------- #

def _chronology(items: list[dict[str, Any]], st: dict[str, ParagraphStyle]) -> list[Any]:
    """Source order numbered down the page, with the lane tag beside each row.

    The number is the reading order — the order the source tells it in — and the
    lane in the margin is the thread the event was declared on, which is where
    story order lives. Neither is computed here: the model already ordered the
    page and already named the lane, and this puts the two in one eyeline.
    """
    out: list[Any] = []
    count = 0
    for item in items:
        cid = str(item.get("cid") or "")
        if str(item.get("kind") or "") != "node" or not cid.startswith("chr_"):
            out.extend(_entry(item, st))
            continue
        count += 1
        title, lane = _split_lane(str(item.get("title") or ""))
        margin = [Paragraph(f"{count}", st["margin_num"])]
        if lane:
            margin.append(Paragraph(_esc(lane), st["margin_lane"]))
        body: list[Any] = [Paragraph(_coords(_esc(title)), st["entry"])]
        body.extend(_body(str(item.get("text") or ""), st))
        table = Table(
            [[margin, body]],
            colWidths=[74, CONTENT_WIDTH - 74],
            splitInRow=1,
        )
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
        out.append(table)
    return out


def _split_lane(title: str) -> tuple[str, str]:
    """The title, and the lane the model appended to it. `('', '')` when there is none.

    Read rather than assumed, and read defensively: a title with no lane suffix
    comes back whole, and the `· stale` flag the model appends after the suffix
    is put back on the title where a reader expects to see it.
    """
    stale = title.endswith(_STALE)
    if stale:
        title = title[: -len(_STALE)]
    head, sep, lane = title.partition(_ON_LANE)
    if not sep:
        return (title + (_STALE if stale else ""), "")
    return (head + (_STALE if stale else ""), lane)


# --------------------------------------------------------------------------- #
# The invoice
# --------------------------------------------------------------------------- #

_INVOICE_HEAD = ("Wave / agent", "Calls", "Input tok", "Cached", "Output tok", "Cost")
_INVOICE_WIDTHS = (174.0, 48.0, 76.0, 56.0, 76.0, 74.0)


def _invoice(items: list[dict[str, Any]], st: dict[str, ParagraphStyle]) -> list[Any]:
    """Per wave and per agent, as a table, with the cached share as a percentage.

    `usage.calculator` renders a bucket as one sentence and an invoice wants
    columns, so the sentence is read back apart. A row whose sentence this
    pattern does not match spans the table and carries its text verbatim: a
    billed line lost to a tidy table would be the page under-reporting what the
    run cost.
    """
    widths = [w * (CONTENT_WIDTH / sum(_INVOICE_WIDTHS)) for w in _INVOICE_WIDTHS]
    cells: list[list[Any]] = [
        [
            Paragraph(_esc(_INVOICE_HEAD[0]), st["cell_head"]),
            *(Paragraph(_esc(name), st["cell_head_r"]) for name in _INVOICE_HEAD[1:]),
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
    ]

    for item in items:
        index = len(cells)
        kind = str(item.get("kind") or "")
        title = str(item.get("title") or "")
        text = str(item.get("text") or "")
        match = _COST.match(text.strip())
        indent = "" if kind == "group" else "&nbsp;&nbsp;&nbsp;&nbsp;"
        label = f"{indent}<b>{_esc(title)}</b>" if kind == "group" else f"{indent}{_esc(title)}"
        if match is None:
            spanned = label
            if text:
                spanned += f' &nbsp;<font color="#5C6873">{_coords(_esc(text))}</font>'
            cells.append([Paragraph(spanned, st["cell"]), "", "", "", "", ""])
            style.append(("SPAN", (0, index), (-1, index)))
        else:
            cells.append(
                [
                    Paragraph(label, st["cell"]),
                    Paragraph(_esc(match.group("calls")), st["cell_r"]),
                    Paragraph(_esc(match.group("input")), st["cell_r"]),
                    Paragraph(_esc(match.group("cached") + "%"), st["cell_r"]),
                    Paragraph(_esc(match.group("output")), st["cell_r"]),
                    Paragraph(_esc(match.group("cost")), st["cell_r"]),
                ]
            )
        if kind == "group":
            style.append(("BACKGROUND", (0, index), (-1, index), FAINT))
            style.append(("LINEABOVE", (0, index), (-1, index), 0.4, RULE))

    if len(cells) == 1:
        return [Paragraph("<i>no usage rows to price</i>", st["empty"])]
    table = Table(cells, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    return [table]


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
    """Every coordinate in the text, set in the form `intake.span` spells it.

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
