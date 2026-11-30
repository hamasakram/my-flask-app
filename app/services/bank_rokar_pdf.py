from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape as _esc

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import CondPageBreak, Flowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import BankLedgerEntry
from app.services.bank_ledger import _format_money, get_rokar_day_data, get_rokar_month_data, rokar_sections

LOGO_PATH = Path(__file__).resolve().parent.parent / "static" / "images" / "rn-colour-logo.png"
BRAND_RED = colors.HexColor("#B21E22")
BRAND_BLACK = colors.HexColor("#1A1A1A")
HEADER_BG = BRAND_RED
BORDER_GREY = colors.HexColor("#D1D5DB")
ALT_ROW = colors.HexColor("#F9FAFB")
LINK_BLUE = "#1D4ED8"
INDEX_KEY = "rk_index"


def generate_rokar_pdf(entry_date: date) -> BytesIO:
    data = get_rokar_day_data(entry_date)
    return _build_rokar_pdf(
        data,
        title="DAILY ROKAR ROZNAMCHA",
        subtitle=f"Date: {entry_date.strftime('%d-%b-%Y').upper()}",
    )


def generate_rokar_monthly_pdf(year: int, month: int, section: str = "") -> BytesIO:
    """Monthly Rokar PDF. `section` prints one part only: "transactions", "general", "bilty",
    "extra_expenses", "loading_kharcha" or "balances"; empty = the full report as before."""
    data = get_rokar_month_data(year, month)
    subtitle = (
        f"Period: {data['start_date'].strftime('%d-%b-%Y')} – "
        f"{data['end_date'].strftime('%d-%b-%Y')}"
    )
    if section == "balances":
        return _build_rokar_pdf(data, "MONTHLY ROKAR ROZNAMCHA", subtitle + " · Bank Account Balances", only="balances")
    picked = next((s for s in rokar_sections(data) if s["key"] == section), None)
    if picked is None:
        return _build_rokar_pdf(data, title="MONTHLY ROKAR ROZNAMCHA", subtitle=subtitle, with_index=True)
    return _build_rokar_pdf(
        data, "MONTHLY ROKAR ROZNAMCHA", f"{subtitle} · {picked['label']}", only=picked["key"], section=picked
    )


def _build_rokar_pdf(
    data: dict, title: str, subtitle: str, only: str = "", section: dict | None = None, with_index: bool = False
) -> BytesIO:
    if not with_index:
        return _render_rokar_pdf(data, title, subtitle, only, section)
    # Full monthly PDF: a clickable "Sections" index on page 1 (same list as the Show drop-down on
    # the monthly page) + sidebar bookmarks. Built twice: the first pass finds each section's page.
    pages: dict[str, int] = {}
    _render_rokar_pdf(data, title, subtitle, index={"pages": None, "record": pages})
    return _render_rokar_pdf(data, title, subtitle, index={"pages": pages, "record": {}})


class _SectionHeading(Paragraph):
    """Section title that is also a jump target: index links and the PDF sidebar (bookmarks) point here."""

    def __init__(self, text, style, key: str, outline_title: str, record: dict):
        super().__init__(text, style)
        self._rk_key = key
        self._rk_outline = outline_title
        self._rk_record = record

    def draw(self):
        canv = self.canv
        canv.bookmarkHorizontal(self._rk_key, 0, self.height + 6)
        canv.addOutlineEntry(self._rk_outline, self._rk_key, level=0)
        self._rk_record[self._rk_key] = canv.getPageNumber()
        super().draw()


def _render_rokar_pdf(
    data: dict, title: str, subtitle: str, only: str = "", section: dict | None = None, index: dict | None = None
) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=0.4 * inch,
        bottomMargin=0.4 * inch,
        leftMargin=0.45 * inch,
        rightMargin=0.45 * inch,
    )
    styles = getSampleStyleSheet()
    elements = []

    title_style = ParagraphStyle(
        "RokarTitle",
        parent=styles["Normal"],
        fontSize=16,
        textColor=BRAND_RED,
        fontName="Helvetica-Bold",
        leading=18,
        alignment=TA_LEFT,
    )
    subtitle_style = ParagraphStyle(
        "RokarSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=BRAND_BLACK,
        fontName="Helvetica",
        leading=12,
        alignment=TA_LEFT,
    )
    meta_style = ParagraphStyle(
        "RokarMeta",
        parent=styles["Normal"],
        fontSize=9,
        textColor=BRAND_BLACK,
        fontName="Helvetica-Bold",
        leading=11,
        alignment=TA_RIGHT,
    )
    cell_style = ParagraphStyle(
        "RokarCell",
        parent=styles["Normal"],
        fontSize=8,
        leading=10,
        alignment=TA_LEFT,
    )
    bank_cell_style = ParagraphStyle(
        "RokarBankCell",
        parent=cell_style,
        fontSize=7,
        leading=9,
    )
    category_cell_style = ParagraphStyle(
        "RokarCategoryCell",
        parent=cell_style,
        fontSize=7,
        leading=9,
    )

    header_left = Table(
        [
            [Paragraph(title, title_style)],
            [Paragraph("RN COLOUR — Bank Ledger", subtitle_style)],
            [Paragraph(_esc(subtitle), subtitle_style)],
        ],
        colWidths=[5.5 * inch],
    )
    header_left.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )

    logo_cell = ""
    if LOGO_PATH.exists():
        logo_cell = Image(str(LOGO_PATH), width=1.8 * inch, height=0.72 * inch, kind="proportional")

    header_right = Table(
        [
            [logo_cell],
            [Paragraph(f"Transactions: {section['count'] if section else data['transaction_count']}", meta_style)],
            [Paragraph(f"Total Balance: Rs {_format_money(data['total_closing'])}", meta_style)]
            if not section
            else [Paragraph(
                f"In: Rs {_format_money(section['deposits'])} · Out: Rs {_format_money(section['withdrawals'])}",
                meta_style,
            )],
        ],
        colWidths=[2.2 * inch],
    )
    header_right.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    top_table = Table([[header_left, header_right]], colWidths=[5.8 * inch, 2.4 * inch])
    top_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    elements.append(top_table)
    elements.append(Spacer(1, 0.15 * inch))

    opening_label = "Opening (Start of Month)" if data.get("is_monthly") else "Opening (Start of Day)"
    closing_label = "Closing (End of Month)" if data.get("is_monthly") else "Closing (All Accounts)"

    summary_data = [
        [opening_label, f"Rs {_format_money(data['total_opening_today'])}"],
        ["Total Credited (Deposits)", f"Rs {_format_money(data['total_deposits'])}"],
        ["Total Debited (Withdrawals)", f"Rs {_format_money(data['total_withdrawals'])}"],
        [closing_label, f"Rs {_format_money(data['total_closing'])}"],
    ]
    summary_table = Table(summary_data, colWidths=[1.9 * inch, 1.35 * inch], hAlign="LEFT")
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    if not only:
        elements.append(summary_table)
        elements.append(Spacer(1, 0.15 * inch))

    if section is not None:
        # One section on its own (chosen from the drop-down on the monthly page).
        section_title = _section_title(section["label"], section["deposits"], section["withdrawals"], section)
        if section["rows"]:
            elements.extend(
                _build_transaction_table(
                    section["rows"], section_title, cell_style, bank_cell_style, category_cell_style, subtitle_style
                )
            )
        else:
            elements.append(Paragraph(_esc(section_title), subtitle_style))
            elements.append(Paragraph("No entries in this section for the period.", cell_style))
        doc.build(elements)
        buffer.seek(0)
        return buffer

    if index is not None:
        _append_index_and_sections(elements, data, index, subtitle_style, cell_style, bank_cell_style, category_cell_style)
        doc.title = f"Monthly Rokar Roznamcha — {data['start_date'].strftime('%B %Y')}"
        doc.build(elements, onFirstPage=lambda canv, _doc: canv.showOutline())
        buffer.seek(0)
        return buffer

    if not only:
        txn_title = "Monthly Transactions" if data.get("is_monthly") else "Daily Transactions"
        elements.extend(
            _build_transaction_table(data["transactions"], txn_title, cell_style, bank_cell_style, category_cell_style, subtitle_style)
        )

    category_sections = data.get("category_sections", {}) if not only else {}
    dasti_keys = [key for key, sec in category_sections.items() if sec.get("is_dasti")]
    for category_key in (
        BankLedgerEntry.CATEGORY_BILTY,
        BankLedgerEntry.CATEGORY_EXTRA_EXPENSES,
        BankLedgerEntry.CATEGORY_LOADING_KHARCHA,
        *dasti_keys,
    ):
        section = category_sections.get(category_key)
        if not section or not section["transactions"]:
            continue
        elements.append(Spacer(1, 0.12 * inch))
        section_title = _section_title(section["label"], section["total_deposits"], section["total_withdrawals"], section)
        elements.extend(
            _build_transaction_table(
                section["transactions"],
                section_title,
                cell_style,
                bank_cell_style,
                category_cell_style,
                subtitle_style,
            )
        )

    elements.append(Spacer(1, 0.18 * inch))

    balance_table = _build_balance_table(data, cell_style, bank_cell_style)
    balance_title = "Bank Account Balances (Monthly)" if data.get("is_monthly") else "Bank Account Balances"
    elements.append(Paragraph(balance_title, subtitle_style))
    elements.append(Spacer(1, 0.05 * inch))
    elements.append(balance_table)

    doc.build(elements)
    buffer.seek(0)
    return buffer


def _build_balance_table(data: dict, cell_style, bank_cell_style) -> Table:
    opening_col = "Opening" if data.get("is_monthly") else "Opening Today"
    period_col = "Period Deposits" if data.get("is_monthly") else "Deposits"
    balance_header = [
        "Bank Account",
        "Account Title",
        opening_col,
        period_col,
        "Withdrawals",
        "Closing Balance",
    ]
    balance_rows = [balance_header]
    for item in data["bank_balances"]:
        balance_rows.append(
            [
                Paragraph(_esc(item["bank"].display_name), bank_cell_style),
                Paragraph(_esc(item["bank"].account_title or "—"), cell_style),
                f"Rs {_format_money(item['opening_today'])}",
                f"Rs {_format_money(item['day_deposits'])}",
                f"Rs {_format_money(item['day_withdrawals'])}",
                f"Rs {_format_money(item['closing_balance'])}",
            ]
        )
    balance_rows.append(
        [
            "GRAND TOTAL",
            "",
            f"Rs {_format_money(data['total_opening_today'])}",
            f"Rs {_format_money(data['total_deposits'])}",
            f"Rs {_format_money(data['total_withdrawals'])}",
            f"Rs {_format_money(data['total_closing'])}",
        ]
    )

    balance_table = Table(
        balance_rows,
        colWidths=[1.85 * inch, 1.25 * inch, 1.1 * inch, 1.0 * inch, 1.0 * inch, 1.1 * inch],
        repeatRows=1,
    )
    balance_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -2), "Helvetica"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#FEE2E2")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), BRAND_BLACK),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return balance_table


def _append_index_and_sections(elements, data, index, subtitle_style, cell_style, bank_cell_style, category_cell_style):
    """Page-1 index of every section (tap a name to jump there) followed by the sections themselves."""
    pages = index["pages"]
    record = index["record"]
    sections = rokar_sections(data)
    heading_style = ParagraphStyle("RokarSectionHeading", parent=subtitle_style, fontName="Helvetica-Bold", fontSize=10.5, leading=13)
    link_style = ParagraphStyle("RokarIndexLink", parent=cell_style, fontSize=9, leading=11)
    muted_style = ParagraphStyle("RokarIndexMuted", parent=link_style, textColor=colors.HexColor("#6B7280"))
    page_style = ParagraphStyle("RokarIndexPage", parent=link_style, alignment=TA_CENTER)
    back = f'&nbsp;&nbsp;&nbsp;<font name="Helvetica" size="8"><a href="#{INDEX_KEY}" color="{LINK_BLUE}">« Back to sections</a></font>'

    def page_text(key):
        if pages is None:
            return "p. 00"  # first pass: same width as the real number, so the layout does not move
        return f"p. {pages.get(key, '—')}"

    def link(key, label):
        return Paragraph(f'<a href="#{key}" color="{LINK_BLUE}"><u>{_esc(label)}</u></a>', link_style)

    rows = [["Section", "Entries", "Deposits", "Withdrawals", "Page"]]
    for sec in sections:
        if sec["count"]:
            rows.append([
                link(sec["key"], sec["label"]),
                str(sec["count"]),
                f"Rs {_format_money(sec['deposits'])}",
                f"Rs {_format_money(sec['withdrawals'])}",
                Paragraph(f'<a href="#{sec["key"]}" color="{LINK_BLUE}">{page_text(sec["key"])}</a>', page_style),
            ])
        else:
            rows.append([Paragraph(f"{_esc(sec['label'])} (no entries)", muted_style), "0", "—", "—", Paragraph("—", page_style)])
    rows.append([
        link("balances", "Bank account balances"),
        f"{len(data['bank_balances'])} accounts",
        "—",
        "—",
        Paragraph(f'<a href="#balances" color="{LINK_BLUE}">{page_text("balances")}</a>', page_style),
    ])
    index_table = Table(rows, colWidths=[2.9 * inch, 0.9 * inch, 1.35 * inch, 1.35 * inch, 0.7 * inch], hAlign="LEFT")
    index_style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), BRAND_BLACK),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (-1, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for row_index in range(2, len(rows), 2):
        index_style.append(("BACKGROUND", (0, row_index), (-1, row_index), ALT_ROW))
    index_table.setStyle(TableStyle(index_style))
    elements.append(_SectionHeading(
        'Sections in this report <font name="Helvetica" size="8.5" color="#6B7280">— tap a name to jump to it; '
        "the sidebar bookmarks list them too</font>",
        heading_style, INDEX_KEY, "Sections (index)", record,
    ))
    elements.append(Spacer(1, 0.05 * inch))
    elements.append(index_table)

    for sec in sections:
        if not sec["count"]:
            continue
        elements.append(Spacer(1, 0.16 * inch))
        elements.append(CondPageBreak(1.1 * inch))
        heading = _SectionHeading(
            _esc(_section_title(sec["label"], sec["deposits"], sec["withdrawals"], sec)) + back,
            heading_style, sec["key"], f"{sec['label']} ({sec['count']})", record,
        )
        elements.extend(
            _build_transaction_table(sec["rows"], heading, cell_style, bank_cell_style, category_cell_style, subtitle_style)
        )

    elements.append(Spacer(1, 0.18 * inch))
    elements.append(CondPageBreak(1.1 * inch))
    elements.append(_SectionHeading(
        f"Bank Account Balances (Monthly){back}", heading_style, "balances", "Bank account balances", record
    ))
    elements.append(Spacer(1, 0.05 * inch))
    elements.append(_build_balance_table(data, cell_style, bank_cell_style))


def _section_title(label: str, deposits: float, withdrawals: float, section: dict) -> str:
    """Heading of a section table. A person's Dasti section shows taken / returned / still with."""
    if not section.get("is_dasti"):
        return f"{label} — Deposits: Rs {_format_money(deposits)} · Withdrawals: Rs {_format_money(withdrawals)}"
    name = section.get("dasti_by") or "this person"
    still_with = float(section.get("still_with") or 0)
    if still_with >= 0:
        tail = f"Still with {name}: Rs {_format_money(still_with)}"
    else:
        tail = f"Returned Rs {_format_money(-still_with)} more than taken"
    return f"{label} — Taken: Rs {_format_money(withdrawals)} · Returned: Rs {_format_money(deposits)} · {tail}"


def _format_bank_account_label(display_name: str) -> str:
    """Break long bank account labels so PDF cells wrap cleanly."""
    if " — " in display_name:
        bank_name, account_ref = display_name.split(" — ", 1)
        return f"{_esc(bank_name)}<br/>{_esc(account_ref)}"
    return _esc(display_name)


def _build_transaction_table(
    transactions,
    title,
    cell_style,
    bank_cell_style,
    category_cell_style,
    subtitle_style,
):
    elements = []
    txn_header = [
        "#",
        "Date",
        "Bank Account",
        "Category",
        "Type",
        "Sent To / Particulars",
        "Deposit",
        "Withdrawal",
    ]
    txn_rows = [txn_header]
    for index, row in enumerate(transactions, start=1):
        txn_rows.append(
            [
                str(index),
                row["entry"].entry_date.strftime("%d-%b-%Y"),
                Paragraph(_format_bank_account_label(row["bank"].display_name), bank_cell_style),
                Paragraph(_esc(row["category_label"]), category_cell_style),
                row["type_label"],
                Paragraph(_esc(row["particulars"]), cell_style),
                f"Rs {_format_money(row['deposit'])}" if row["deposit"] else "—",
                f"Rs {_format_money(row['withdrawal'])}" if row["withdrawal"] else "—",
            ]
        )
    if len(txn_rows) == 1:
        txn_rows.append(["—", "—", "No transactions in this period", "", "", "", "—", "—"])

    txn_table = Table(
        txn_rows,
        colWidths=[
            0.25 * inch,
            0.68 * inch,
            1.55 * inch,
            0.95 * inch,
            0.68 * inch,
            2.35 * inch,
            0.82 * inch,
            0.82 * inch,
        ],
        repeatRows=1,
    )
    txn_style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TEXTCOLOR", (0, 1), (-1, -1), BRAND_BLACK),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ALIGN", (6, 0), (-1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for row_index in range(1, len(txn_rows)):
        if row_index % 2 == 0:
            txn_style.append(("BACKGROUND", (0, row_index), (-1, row_index), ALT_ROW))
    txn_table.setStyle(TableStyle(txn_style))
    elements.append(title if isinstance(title, Flowable) else Paragraph(_esc(title), subtitle_style))
    elements.append(Spacer(1, 0.05 * inch))
    elements.append(txn_table)
    return elements
