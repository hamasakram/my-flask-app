"""Rana Enterprises — printable list of purchases (one month, or every month with a
month-by-month limit summary first). Landscape A4, RN COLOUR letterhead style."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.rana_account import fmt_kg, limit_status, month_label

PKT = timezone(timedelta(hours=5))
PAGE_MARGIN = 0.45 * inch
FOOTER_Y = 0.28 * inch
BRAND = colors.HexColor("#1A1A1A")
BRAND_RED = colors.HexColor("#B21E22")
MUTED = colors.HexColor("#4B5563")
BORDER = colors.HexColor("#D1D5DB")
ALT_ROW = colors.HexColor("#F7F3F2")
TOTAL_BG = colors.HexColor("#EFE7E4")
OVER_BG = colors.HexColor("#FBE9EA")
GREEN = "#15803D"
RED = "#B91C1C"
AMBER = "#92400E"
LOGO_PATH = Path(__file__).resolve().parent.parent / "static" / "images" / "rn-colour-logo.png"


def _esc(value) -> str:
    text = str(value if value is not None else "").replace("µ", "μ")
    return escape(text).replace("\n", "<br/>")


def _money(value) -> str:
    return f"{float(value or 0):,.2f}"


def _footer_canvas(title: str, printed: str):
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
            self.drawString(left, FOOTER_Y, "RN COLOUR")
            self.drawCentredString(page_w / 2, FOOTER_Y, f"{title} · Printed {printed}")
            self.drawRightString(right, FOOTER_Y, f"Page {self._pageNumber} of {total}")
            self.restoreState()

    return FooterCanvas


def _header(account, subtitle: str, styles) -> Table:
    title = ParagraphStyle("RpTitle", parent=styles["Title"], fontSize=17, leading=21, alignment=TA_LEFT,
                           textColor=BRAND, spaceAfter=0)
    sub = ParagraphStyle("RpSub", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=MUTED)
    text = [
        Paragraph(f"{_esc(account.name)} — Purchases", title),
        Paragraph(_esc(subtitle), sub),
        Paragraph(
            f"Purchase price = base rate + {_esc(account.markup_label)} (base rate × {account.multiplier:g}) · "
            f"monthly limit {fmt_kg(account.monthly_limit_kg)} kg",
            sub,
        ),
    ]
    if LOGO_PATH.exists():
        logo = Image(str(LOGO_PATH), width=1.5 * inch, height=0.55 * inch, kind="proportional")
    else:
        logo = Paragraph('<font color="#B21E22"><b>RN COLOUR</b></font>', styles["Normal"])
    table = Table([[text, logo]], colWidths=[None, 1.7 * inch])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, BRAND_RED),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return table


def _limit_line(account, status, label: str, styles) -> Paragraph:
    if status["is_over"]:
        state = f'<font color="{RED}"><b>{fmt_kg(status["over"])} kg OVER the limit</b></font>'
    elif status["is_full"]:
        state = f'<font color="{AMBER}"><b>limit reached</b></font>'
    else:
        state = f'<font color="{GREEN}"><b>{fmt_kg(status["remaining"])} kg left</b></font>'
    style = ParagraphStyle("RpLimit", parent=styles["Normal"], fontSize=10.5, leading=14, textColor=BRAND)
    return Paragraph(
        f"<b>{_esc(label)}:</b> {fmt_kg(status['used'])} kg of {fmt_kg(status['limit'])} kg used "
        f"({status['percent']}%) · {state}",
        style,
    )


def _summary_table(account, summary: dict, styles) -> Table:
    head = ParagraphStyle("RpSH", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold",
                          textColor=colors.white)
    cell = ParagraphStyle("RpSC", parent=styles["Normal"], fontSize=8.5, leading=11)
    num = ParagraphStyle("RpSN", parent=cell, alignment=TA_RIGHT)
    head_r = ParagraphStyle("RpSHR", parent=head, alignment=TA_RIGHT)
    titles = ["Month", "Purchases", "KG used", "Limit", "Left / Over",
              "Base amount", f"{_esc(account.markup_label)} amount", "Total"]
    rows = [[Paragraph(t, head if i == 0 else head_r) for i, t in enumerate(titles)]]
    over_rows = []
    months = [m for m in summary["months"] if m["count"]]
    for index, m in enumerate(months, start=1):
        st = m["status"]
        if st["is_over"]:
            left = f'<font color="{RED}"><b>{fmt_kg(st["over"])} over</b></font>'
            over_rows.append(index)
        else:
            left = f'{fmt_kg(st["remaining"])} left'
        rows.append([
            Paragraph(_esc(m["label"]), cell),
            Paragraph(str(m["count"]), num),
            Paragraph(f"<b>{fmt_kg(m['kg'])}</b>", num),
            Paragraph(fmt_kg(st["limit"]), num),
            Paragraph(left, num),
            Paragraph(_money(m["base"]), num),
            Paragraph(_money(m["markup"]), num),
            Paragraph(f"<b>{_money(m['total'])}</b>", num),
        ])
    widths = [1.6, 0.8, 1.0, 0.9, 1.2, 1.35, 1.3, 1.45]
    table = Table(rows, colWidths=[w * inch for w in widths], repeatRows=1, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_RED),
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ALT_ROW]),
    ]
    for r in over_rows:
        style.append(("BACKGROUND", (0, r), (-1, r), OVER_BG))
    table.setStyle(TableStyle(style))
    return table


def _purchases_table(account, purchases, styles, show_month_breaks: bool) -> Table:
    head = ParagraphStyle("RpH", parent=styles["Normal"], fontSize=7.8, leading=9.5, fontName="Helvetica-Bold",
                          textColor=colors.white)
    head_r = ParagraphStyle("RpHR", parent=head, alignment=TA_RIGHT)
    cell = ParagraphStyle("RpC", parent=styles["Normal"], fontSize=8, leading=10)
    num = ParagraphStyle("RpN", parent=cell, alignment=TA_RIGHT)
    small = ParagraphStyle("RpSm", parent=cell, fontSize=7.2, leading=9, textColor=MUTED)
    markup = _esc(account.markup_label)
    columns = [
        ("Date", head, 0.82), ("Item", head, 1.48), ("Size", head, 0.72), ("Bill No.", head, 0.75),
        ("KG", head_r, 0.7), ("Base rate", head_r, 0.75), (f"Rate + {markup}", head_r, 0.8),
        ("Base amount", head_r, 1.0), (f"{markup} amount", head_r, 0.95), ("Total", head_r, 1.05),
        ("Notes", head, 1.5),
    ]
    rows = [[Paragraph(title, style) for title, style, _ in columns]]
    sum_kg = sum_base = sum_markup = sum_total = 0.0
    for p in purchases:
        rate = _money(p.rate_with_markup)
        if abs(float(p.markup_percent or 0) - float(account.markup_percent or 0)) > 1e-9:
            rate += f"<br/><font size='6.5' color='#6B7280'>at {_esc(p.markup_label)}</font>"
        rows.append([
            Paragraph(p.purchase_date.strftime("%d-%m-%Y"), cell),
            Paragraph(f"<b>{_esc(p.item_name)}</b>", cell),
            Paragraph(_esc(p.size or "—"), cell),
            Paragraph(_esc(p.bill_no or "—"), cell),
            Paragraph(fmt_kg(p.quantity_kg), num),
            Paragraph(_money(p.base_rate), num),
            Paragraph(rate, num),
            Paragraph(_money(p.base_amount), num),
            Paragraph(_money(p.markup_amount), num),
            Paragraph(f"<b>{_money(p.total_amount)}</b>", num),
            Paragraph(_esc(p.notes or "—"), small),
        ])
        sum_kg += float(p.quantity_kg or 0)
        sum_base += float(p.base_amount or 0)
        sum_markup += float(p.markup_amount or 0)
        sum_total += float(p.total_amount or 0)
    if not purchases:
        rows.append([Paragraph("No purchases.", cell)] + [Paragraph("", cell)] * (len(columns) - 1))
    else:
        bold_num = ParagraphStyle("RpBN", parent=num, fontName="Helvetica-Bold")
        rows.append([
            Paragraph(f"<b>Total · {len(purchases)} purchase{'' if len(purchases) == 1 else 's'}</b>", cell),
            "", "", "",
            Paragraph(fmt_kg(round(sum_kg, 3)), bold_num), "", "",
            Paragraph(_money(sum_base), bold_num),
            Paragraph(_money(sum_markup), bold_num),
            Paragraph(_money(sum_total), bold_num),
            "",
        ])
    table = Table(rows, colWidths=[w * inch for _, _, w in columns], repeatRows=1, hAlign="LEFT")
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_RED),
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ALT_ROW]),
    ]
    if purchases:
        style += [
            ("SPAN", (0, -1), (3, -1)),
            ("BACKGROUND", (0, -1), (-1, -1), TOTAL_BG),
            ("LINEABOVE", (0, -1), (-1, -1), 1, BRAND),
        ]
    table.setStyle(TableStyle(style))
    return table


def generate_purchases_pdf(account, purchases, selected: Optional[tuple[int, int]], summary: Optional[dict]) -> BytesIO:
    """selected = (year, month) for one month; None = every purchase (summary = monthly_summary)."""
    buffer = BytesIO()
    printed = datetime.now(PKT).strftime("%d-%m-%Y %I:%M %p")
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=PAGE_MARGIN, rightMargin=PAGE_MARGIN,
        topMargin=0.4 * inch, bottomMargin=0.55 * inch,
        title=f"{account.name} — Purchases",
        author="RN COLOUR",
    )
    styles = getSampleStyleSheet()
    section = ParagraphStyle("RpSec", parent=styles["Heading3"], fontSize=11, leading=14, textColor=BRAND_RED,
                             spaceBefore=6, spaceAfter=4)
    elements = []

    if selected:
        label = month_label(*selected)
        elements.append(_header(account, label, styles))
        elements.append(Spacer(1, 8))
        used = round(sum(float(p.quantity_kg or 0) for p in purchases), 3)
        elements.append(_limit_line(account, limit_status(account, used), label, styles))
        elements.append(Spacer(1, 8))
        elements.append(_purchases_table(account, purchases, styles, False))
        title = f"{account.name} purchases · {label}"
    else:
        first = purchases[0].purchase_date if purchases else None
        last = purchases[-1].purchase_date if purchases else None
        span = f"All months · {first:%d %b %Y} – {last:%d %b %Y}" if first else "All months"
        elements.append(_header(account, span, styles))
        elements.append(Spacer(1, 8))
        if summary and any(m["count"] for m in summary["months"]):
            elements.append(Paragraph("Month by month", section))
            elements.append(_summary_table(account, summary, styles))
            elements.append(Spacer(1, 10))
        elements.append(Paragraph("Purchases", section))
        elements.append(_purchases_table(account, purchases, styles, True))
        title = f"{account.name} purchases · all months"

    doc.build(elements, canvasmaker=_footer_canvas(title, printed))
    buffer.seek(0)
    return buffer
