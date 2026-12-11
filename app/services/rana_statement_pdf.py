"""Rana Enterprises — account statement PDF (purchases, payments, running balance)."""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import PurchaseAccount
from app.services.rana_account import fmt_kg
from app.services.rana_ledger import ledger as build_ledger
from app.services.rana_ledger import pkt_today

RN_LOGO_PATH = Path(__file__).resolve().parent.parent / "static" / "images" / "rn-colour-logo.png"
GREY_TEXT = colors.HexColor("#6B7280")
BRAND_RED = colors.HexColor("#B21E22")
BRAND_BLACK = colors.HexColor("#1A1A1A")
HEADER_BG = colors.HexColor("#FEF2F2")
HEADER_TEXT = colors.HexColor("#991B1B")
BORDER_GREY = colors.HexColor("#D1D5DB")
PAY_GREEN = colors.HexColor("#15803D")
DUE_RED = colors.HexColor("#B91C1C")
ALT_ROW = colors.HexColor("#FAFAFA")
OPENING_BG = colors.HexColor("#EEF2F8")


def _money(value: float) -> str:
    return f"{float(value or 0):,.2f}"


def _balance(value: float) -> str:
    """Payable plain, advance in brackets (account-book style)."""
    value = round(float(value or 0), 2)
    if value < 0:
        return f"({_money(-value)})"
    return _money(value)


def _balance_words(value: float) -> str:
    if value > 0.004:
        return "Payable"
    if value < -0.004:
        return "Advance paid"
    return "Settled"


def _esc(text) -> str:
    return (
        str(text if text is not None else "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def _logo_block():
    if RN_LOGO_PATH.exists():
        return Image(str(RN_LOGO_PATH), width=1.55 * inch, height=0.55 * inch, kind="proportional")
    return Paragraph(
        '<font color="#B21E22"><b>RN COLOUR</b></font>',
        ParagraphStyle("LogoText", fontSize=16, fontName="Helvetica-Bold"),
    )


class _NumberedCanvas(pdf_canvas.Canvas):
    """Adds "Page N of M" and the generated time to the foot of every page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int):
        width, _ = self._pagesize
        self.setFont("Helvetica", 7.5)
        self.setFillColor(GREY_TEXT)
        self.drawString(0.6 * inch, 0.35 * inch, f"Generated {datetime.now().strftime('%d-%m-%Y %H:%M')}")
        self.drawRightString(width - 0.6 * inch, 0.35 * inch, f"Page {self._pageNumber} of {total}")


def period_text(date_from: Optional[date], date_to: Optional[date]) -> str:
    if date_from and date_to:
        return f"{date_from.strftime('%d %b %Y')} – {date_to.strftime('%d %b %Y')}"
    if date_from:
        return f"From {date_from.strftime('%d %b %Y')} to {pkt_today().strftime('%d %b %Y')}"
    if date_to:
        return f"Up to {date_to.strftime('%d %b %Y')}"
    return f"All records up to {pkt_today().strftime('%d %b %Y')}"


def generate_statement_pdf(
    account: PurchaseAccount, date_from: Optional[date] = None, date_to: Optional[date] = None
) -> BytesIO:
    data = build_ledger(account, date_from, date_to)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        topMargin=0.5 * inch,
        bottomMargin=0.65 * inch,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        title=f"{account.name} — Account Statement",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "StTitle", parent=styles["Normal"], fontSize=16, leading=20, textColor=BRAND_RED, fontName="Helvetica-Bold"
    )
    sub_style = ParagraphStyle("StSub", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=GREY_TEXT)
    cell = ParagraphStyle("StCell", parent=styles["Normal"], fontSize=8, leading=10.2, textColor=BRAND_BLACK)
    cell_small = ParagraphStyle("StSmall", parent=cell, fontSize=7, leading=9, textColor=GREY_TEXT)
    cell_num = ParagraphStyle("StNum", parent=cell, alignment=TA_RIGHT)
    head = ParagraphStyle("StHead", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    head_num = ParagraphStyle("StHeadNum", parent=head, alignment=TA_RIGHT)
    box_label = ParagraphStyle("BoxLabel", parent=cell, fontSize=7.5, textColor=GREY_TEXT)
    box_value = ParagraphStyle("BoxValue", parent=cell, fontSize=11.5, leading=14, fontName="Helvetica-Bold")

    elements = [_logo_block(), Spacer(1, 8)]
    elements.append(Paragraph(f"{_esc(account.name)} — Account Statement", title_style))
    elements.append(
        Paragraph(
            f"{period_text(date_from, date_to)} · purchases at base rate + {_esc(account.markup_label)} · "
            f"monthly limit {fmt_kg(account.monthly_limit_kg)} kg",
            sub_style,
        )
    )
    elements.append(Spacer(1, 10))

    # ---- summary box
    start_label = data["start"]["label"] if data["start"] else "Opening balance"
    closing = data["closing"]
    closing_color = "#B91C1C" if closing > 0.004 else ("#15803D" if closing < -0.004 else "#1A1A1A")
    summary = Table(
        [
            [
                Paragraph(_esc(start_label), box_label),
                Paragraph(
                    f"Purchases incl. {_esc(account.markup_label)} ({data['purchase_count']}, {fmt_kg(data['total_kg'])} kg)",
                    box_label,
                ),
                Paragraph(f"Payments ({data['payment_count']})", box_label),
                Paragraph(f"Closing balance — {_balance_words(closing)}", box_label),
            ],
            [
                Paragraph(f"Rs {_balance(data['opening'])}", box_value),
                Paragraph(f"Rs {_money(data['total_debit'])}", box_value),
                Paragraph(f"Rs {_money(data['total_credit'])}", box_value),
                Paragraph(f'<font color="{closing_color}">Rs {_balance(closing)}</font>', box_value),
            ],
        ],
        colWidths=[1.6 * inch, 2.15 * inch, 1.45 * inch, 1.87 * inch],
    )
    summary.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1, BORDER_GREY),
                ("LINEAFTER", (0, 0), (-2, -1), 0.5, BORDER_GREY),
                ("BACKGROUND", (0, 0), (-1, -1), HEADER_BG),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(summary)
    elements.append(Spacer(1, 12))

    # ---- ledger table
    rows = [
        [
            Paragraph("Date", head),
            Paragraph("Type", head),
            Paragraph("Details", head),
            Paragraph("Purchase (Dr)", head_num),
            Paragraph("Payment (Cr)", head_num),
            Paragraph("Balance", head_num),
        ]
    ]
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_RED),
        ("BOX", (0, 0), (-1, -1), 1, BORDER_GREY),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, BORDER_GREY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if data["start"]:
        start = data["start"]
        rows.append(
            [
                Paragraph(start["date"].strftime("%d-%m-%Y") if start["date"] else "—", cell),
                Paragraph(f"<i>{_esc(start['label'])}</i>", cell),
                Paragraph(_esc(start["note"]), cell_small),
                Paragraph("", cell_num),
                Paragraph("", cell_num),
                Paragraph(f"<b>{_balance(start['balance'])}</b>", cell_num),
            ]
        )
        style_cmds.append(("BACKGROUND", (0, 1), (-1, 1), OPENING_BG))

    for row in data["rows"]:
        details = row["details"]
        text = f"<b>{_esc(details['title'])}</b>"
        if details["line"]:
            text += f"<br/>{_esc(details['line'])}"
        if details["extra"]:
            text += f"<br/><font color='#6B7280'>{_esc(details['extra'])}</font>"
        kind = "Purchase" if row["kind"] == "purchase" else "Payment"
        kind_color = "#991B1B" if row["kind"] == "purchase" else "#15803D"
        rows.append(
            [
                Paragraph(row["date"].strftime("%d-%m-%Y"), cell),
                Paragraph(f'<font color="{kind_color}"><b>{kind}</b></font>', cell),
                Paragraph(text, cell),
                Paragraph(_money(row["debit"]) if row["debit"] else "—", cell_num),
                Paragraph(_money(row["credit"]) if row["credit"] else "—", cell_num),
                Paragraph(_balance(row["balance"]), cell_num),
            ]
        )

    if not data["rows"]:
        rows.append(
            [Paragraph("No purchases or payments in this period.", cell_small)] + [Paragraph("", cell)] * 5
        )
        style_cmds.append(("SPAN", (0, len(rows) - 1), (-1, len(rows) - 1)))

    rows.append(
        [
            Paragraph("", cell),
            Paragraph("<b>Total</b>", cell),
            Paragraph(
                f"{data['purchase_count']} purchase(s), {fmt_kg(data['total_kg'])} kg · "
                f"{data['payment_count']} payment(s)",
                cell_small,
            ),
            Paragraph(f"<b>{_money(data['total_debit'])}</b>", cell_num),
            Paragraph(f"<b>{_money(data['total_credit'])}</b>", cell_num),
            Paragraph(f"<b>{_balance(closing)}</b>", cell_num),
        ]
    )
    style_cmds += [
        ("BACKGROUND", (0, -1), (-1, -1), HEADER_BG),
        ("LINEABOVE", (0, -1), (-1, -1), 1, BRAND_BLACK),
    ]
    first_body = 2 if data["start"] else 1
    if len(rows) - 1 > first_body:
        style_cmds.append(("ROWBACKGROUNDS", (0, first_body), (-1, -2), [colors.white, ALT_ROW]))

    table = Table(
        rows,
        colWidths=[0.75 * inch, 0.7 * inch, 2.72 * inch, 0.98 * inch, 0.95 * inch, 0.97 * inch],
        repeatRows=1,
    )
    table.setStyle(TableStyle(style_cmds))
    elements.append(table)
    elements.append(Spacer(1, 6))
    elements.append(
        Paragraph(
            "Balance = what is still owed to the account (opening balance + purchases incl. "
            f"{_esc(account.markup_label)} − payments). Figures in brackets are paid in advance.",
            cell_small,
        )
    )

    doc.build(elements, canvasmaker=_NumberedCanvas)
    buffer.seek(0)
    return buffer
