"""Ready Material — printable list of the material ready at each stage (Print, 2 Layer,
Ready Maal, After Slitting …), laid out like the owner's note: one section per stage, in
stage order, with its items and KG. A4 portrait, RN COLOUR letterhead style (same look as
the Rana Enterprises PDFs)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.ready_material import fmt_kg

PKT = timezone(timedelta(hours=5))
PAGE_MARGIN = 0.55 * inch
FOOTER_Y = 0.3 * inch
# Usable width inside the page frame (SimpleDocTemplate's frame keeps 6 pt padding each side).
CONTENT_WIDTH = A4[0] - 2 * PAGE_MARGIN - 12
BRAND = colors.HexColor("#1A1A1A")
BRAND_RED = colors.HexColor("#B21E22")
MUTED = colors.HexColor("#4B5563")
BORDER = colors.HexColor("#D1D5DB")
ALT_ROW = colors.HexColor("#F7F3F2")
TOTAL_BG = colors.HexColor("#EFE7E4")
STAGE_BG = colors.HexColor("#F6EEEC")
LOGO_PATH = Path(__file__).resolve().parent.parent / "static" / "images" / "rn-colour-logo.png"

# A stage with more items than this may break across pages (its header row repeats);
# shorter stages are kept on one page with their heading.
KEEP_TOGETHER_MAX = 28


def _esc(value) -> str:
    text = str(value if value is not None else "").replace("µ", "μ")
    return escape(text).replace("\n", "<br/>")


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _footer_canvas(left_text: str, printed: str):
    class FooterCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._chrome(total)
                super().showPage()
            super().save()

        def _chrome(self, total: int):
            page_w, _ = self._pagesize
            left, right = PAGE_MARGIN, page_w - PAGE_MARGIN
            self.saveState()
            self.setStrokeColor(BORDER)
            self.setLineWidth(0.5)
            self.line(left, FOOTER_Y + 10, right, FOOTER_Y + 10)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(MUTED)
            self.drawString(left, FOOTER_Y, left_text)
            self.drawCentredString(page_w / 2, FOOTER_Y, f"RN COLOUR · Printed {printed}")
            self.drawRightString(right, FOOTER_Y, f"Page {self._pageNumber} of {total}")
            self.restoreState()

    return FooterCanvas


def _header(title_text: str, lines: list[str], styles) -> Table:
    title = ParagraphStyle("RmTitle", parent=styles["Title"], fontSize=18, leading=22, alignment=TA_LEFT,
                           textColor=BRAND, spaceAfter=2)
    sub = ParagraphStyle("RmSub", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=MUTED)
    text = [Paragraph(_esc(title_text), title)] + [Paragraph(line, sub) for line in lines]
    if LOGO_PATH.exists():
        logo = Image(str(LOGO_PATH), width=1.5 * inch, height=0.55 * inch, kind="proportional")
    else:
        logo = Paragraph('<font color="#B21E22"><b>RN COLOUR</b></font>', styles["Normal"])
    table = Table([[text, logo]], colWidths=[CONTENT_WIDTH - 1.7 * inch, 1.7 * inch])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, BRAND_RED),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return table


def _summary_table(groups: list[dict], totals: dict, styles) -> Table:
    head = ParagraphStyle("RmSH", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold",
                          textColor=colors.white)
    head_r = ParagraphStyle("RmSHR", parent=head, alignment=TA_RIGHT)
    cell = ParagraphStyle("RmSC", parent=styles["Normal"], fontSize=9, leading=11.5)
    num = ParagraphStyle("RmSN", parent=cell, alignment=TA_RIGHT)
    bold_num = ParagraphStyle("RmSBN", parent=num, fontName="Helvetica-Bold")
    rows = [[Paragraph("Stage", head), Paragraph("Items", head_r), Paragraph("Total KG", head_r)]]
    for group in groups:
        rows.append([
            Paragraph(f"<b>{_esc(group['stage'].name)}</b>", cell),
            Paragraph(str(group["count"]), num),
            Paragraph(fmt_kg(group["kg"]), num),
        ])
    rows.append([
        Paragraph("<b>All stages</b>", cell),
        Paragraph(str(totals.get("count", 0)), bold_num),
        Paragraph(fmt_kg(totals.get("kg", 0)), bold_num),
    ])
    table = Table(rows, colWidths=[2.7 * inch, 0.9 * inch, 1.3 * inch], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_RED),
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, ALT_ROW]),
        ("BACKGROUND", (0, -1), (-1, -1), TOTAL_BG),
        ("LINEABOVE", (0, -1), (-1, -1), 1, BRAND),
    ]))
    return table


def _stage_table(group: dict, styles) -> Table:
    """One stage: a heading row (stage name · N items · X kg), the column titles, the items,
    and a total row. The first two rows repeat if the stage runs onto another page."""
    stage_name = ParagraphStyle("RmStage", parent=styles["Normal"], fontSize=12, leading=15,
                                fontName="Helvetica-Bold", textColor=BRAND)
    stage_meta = ParagraphStyle("RmStageMeta", parent=styles["Normal"], fontSize=9, leading=15,
                                textColor=MUTED, alignment=TA_RIGHT)
    head = ParagraphStyle("RmH", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold",
                          textColor=colors.white)
    head_r = ParagraphStyle("RmHR", parent=head, alignment=TA_RIGHT)
    cell = ParagraphStyle("RmC", parent=styles["Normal"], fontSize=9.5, leading=12)
    num = ParagraphStyle("RmN", parent=cell, alignment=TA_RIGHT)
    muted = ParagraphStyle("RmM", parent=cell, textColor=MUTED)
    bold_num = ParagraphStyle("RmBN", parent=num, fontName="Helvetica-Bold")

    widths = [0.45 * inch, None, 1.2 * inch, 1.45 * inch]
    widths[1] = CONTENT_WIDTH - sum(w for w in widths if w)
    rows = [
        [
            Paragraph(_esc(group["stage"].name), stage_name),
            "",
            Paragraph(f"{_plural(group['count'], 'item')} · <b>{fmt_kg(group['kg'])} kg</b>", stage_meta),
            "",
        ],
        [
            Paragraph("#", head),
            Paragraph("Item", head),
            Paragraph("KG", head_r),
            Paragraph("Date added", head),
        ],
    ]
    for index, item in enumerate(group["items"], start=1):
        name = (getattr(item, "name", "") or "").strip()
        text = _esc(name) if name else '<font color="#6B7280">—</font>'
        notes = (getattr(item, "notes", None) or "").strip()
        if notes:
            text += f"<br/><font size='7.5' color='#6B7280'>{_esc(notes)}</font>"
        entry = getattr(item, "entry_date", None)
        rows.append([
            Paragraph(str(index), muted),
            Paragraph(text, cell),
            Paragraph(fmt_kg(item.kg), num),
            Paragraph(entry.strftime("%d-%m-%Y") if entry else "—", muted),
        ])
    rows.append([
        Paragraph(f"<b>Total · {_esc(group['stage'].name)}</b>", cell),
        "",
        Paragraph(f"{fmt_kg(group['kg'])} kg", bold_num),
        "",
    ])
    table = Table(rows, colWidths=widths, repeatRows=2, hAlign="LEFT")
    table.setStyle(TableStyle([
        # stage heading row
        ("SPAN", (0, 0), (1, 0)),
        ("SPAN", (2, 0), (3, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), STAGE_BG),
        ("LINEBEFORE", (0, 0), (0, 0), 3, BRAND_RED),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("LEFTPADDING", (0, 0), (0, 0), 9),
        # column titles + items
        ("BACKGROUND", (0, 1), (-1, 1), BRAND_RED),
        ("BOX", (0, 1), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 1), (-1, -1), 0.25, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 1), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3.5),
        ("ROWBACKGROUNDS", (0, 2), (-1, -2), [colors.white, ALT_ROW]),
        ("SPAN", (0, -1), (1, -1)),
        ("BACKGROUND", (0, -1), (-1, -1), TOTAL_BG),
        ("LINEABOVE", (0, -1), (-1, -1), 1, BRAND),
    ]))
    return table


def build_ready_material_pdf(
    groups: list[dict],
    totals: dict,
    as_of: date,
    stage_name: Optional[str] = None,
) -> BytesIO:
    """groups = ready_material.stage_groups(..., include_empty=False); totals = grand_totals(groups).

    stage_name set = the PDF is for that one stage only (no summary table).
    """
    buffer = BytesIO()
    as_of_text = as_of.strftime("%d-%m-%Y")
    printed = datetime.now(PKT).strftime("%d-%m-%Y %I:%M %p")
    title_text = f"Ready Material — {stage_name}" if stage_name else "Ready Material"
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=PAGE_MARGIN, rightMargin=PAGE_MARGIN,
        topMargin=0.45 * inch, bottomMargin=0.6 * inch,
        title=title_text,
        author="RN COLOUR",
    )
    styles = getSampleStyleSheet()
    section = ParagraphStyle("RmSec", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=11,
                             leading=14, textColor=BRAND_RED, spaceBefore=2, spaceAfter=5)
    empty = ParagraphStyle("RmEmpty", parent=styles["Normal"], fontSize=10.5, leading=14, textColor=MUTED)

    count = int(totals.get("count", 0) or 0)
    kg = totals.get("kg", 0) or 0
    lines = [f"As on <b>{as_of_text}</b>"]
    if groups:
        if stage_name:
            lines.append(f"{_plural(count, 'item')} · {fmt_kg(kg)} kg")
        else:
            stages = int(totals.get("stages", len(groups)) or 0)
            lines.append(f"{_plural(count, 'item')} · {fmt_kg(kg)} kg in all · {_plural(stages, 'stage')}")

    elements = [_header(title_text, lines, styles), Spacer(1, 10)]

    if not groups:
        elements.append(Paragraph("No ready material recorded.", empty))
    else:
        if not stage_name and len(groups) > 1:
            elements.append(Paragraph("Summary", section))
            elements.append(_summary_table(groups, totals, styles))
            elements.append(Spacer(1, 14))
        for group in groups:
            table = _stage_table(group, styles)
            # Short stages stay on one page; long ones flow on (heading + titles repeat).
            elements.append(KeepTogether([table]) if group["count"] <= KEEP_TOGETHER_MAX else table)
            elements.append(Spacer(1, 14))

    footer_left = f"{title_text} · As on {as_of_text}"
    doc.build(elements, canvasmaker=_footer_canvas(footer_left, printed))
    buffer.seek(0)
    return buffer
