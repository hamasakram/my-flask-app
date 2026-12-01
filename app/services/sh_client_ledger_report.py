"""Complete client ledger report — traditional debit/credit running balance."""

from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import ShClientCompany, ShClientLedgerEntry, ShSaleInvoice
from app.services.sh_bank import get_ledger_bank_id
from app.services.sh_ledger_sync import (
    ENTRY_PAYMENT,
    ENTRY_SALE,
    _client_sale_invoices,
    _entry_kind,
    balance_after_payment,
    balance_after_sale,
    client_account_balance_all_banks,
    client_account_balance_from,
    client_bank_has_invoices,
    client_banks_with_invoices,
    client_ledger_entries_in,
    client_sale_invoices_all_banks,
)


def _format_money(value: float, blank_if_zero: bool = True) -> str:
    amount = float(value or 0)
    if blank_if_zero and amount == 0:
        return ""
    if amount.is_integer():
        return f"{int(amount):,}"
    return f"{amount:,.2f}"


def _format_balance(amount: float, balance_type: str) -> str:
    if (balance_type or "DR") == "CR":
        return f"({_format_money(amount, blank_if_zero=False)})"
    return _format_money(amount, blank_if_zero=False)


def _fmt_qty(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}".rstrip("0").rstrip(".")


def _qty_size_text(lines) -> str:
    """Total rolls (or other unit) and size(s) from invoice / ledger lines,
    e.g. "Rolls(72) Size(199)" or "Rolls(72) Size(199: 40, 210: 32)"."""
    unit_totals: dict[str, float] = {}
    size_totals: dict[str, float] = {}
    for line in lines:
        qty = float(line.qty or 0)
        unit = (line.qty_unit or "Roll/Reel").strip() or "Roll/Reel"
        unit_totals[unit] = unit_totals.get(unit, 0.0) + qty
        size = (line.size or "").strip()
        if size:
            size_totals[size] = size_totals.get(size, 0.0) + qty

    parts = []
    for unit, total in unit_totals.items():
        if total <= 0:
            continue
        lowered = unit.lower()
        label = "Rolls" if ("roll" in lowered or "reel" in lowered) else unit
        parts.append(f"{label}({_fmt_qty(total)})")
    if len(size_totals) == 1:
        parts.append(f"Size({next(iter(size_totals))})")
    elif size_totals:
        breakdown = ", ".join(
            f"{size}: {_fmt_qty(qty)}" if qty else size for size, qty in size_totals.items()
        )
        parts.append(f"Size({breakdown})")
    return " ".join(parts)


def _invoice_narration(invoice: ShSaleInvoice) -> str:
    parts = []
    if invoice.factory_challan_no:
        parts.append(f"G.P #({invoice.factory_challan_no})")
    if invoice.lines:
        net_weight = sum(float(line.net_weight or 0) for line in invoice.lines)
        first = invoice.lines[0]
        rate = float(first.unit_price or 0)
        material = first.item_name or "Material"
        parts.append(f"Wt({net_weight:,.3f}-Kgs) Rate({rate:,.0f}) {material}")
        qty_size = _qty_size_text(invoice.lines)
        if qty_size:
            parts.append(qty_size)
        if len(invoice.lines) > 1:
            parts.append(f"({len(invoice.lines)} line items)")
    if invoice.notes:
        parts.append(invoice.notes)
    return " ".join(parts) if parts else f"Sale Invoice {invoice.invoice_number}"


def _ledger_sale_narration(entry: ShClientLedgerEntry) -> str:
    parts = []
    if entry.factory_challan_no:
        parts.append(f"Challan #{entry.factory_challan_no}")
    if entry.lines:
        net_weight = sum(float(line.net_weight or 0) for line in entry.lines)
        first = entry.lines[0]
        parts.append(
            f"Wt({net_weight:,.3f}-Kgs) Rate({float(first.unit_price or 0):,.0f}) "
            f"{first.item_name or 'Item'}"
        )
        qty_size = _qty_size_text(entry.lines)
        if qty_size:
            parts.append(qty_size)
    if entry.notes:
        parts.append(entry.notes)
    return " ".join(parts) if parts else entry.reference_number


def _payment_narration(entry: ShClientLedgerEntry) -> str:
    if entry.notes:
        return entry.notes
    if entry.source_bank_ledger_id:
        return "Bank payment received"
    return f"Payment received — {entry.reference_number}"


def build_client_ledger_timeline(
    client_id: int,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> dict:
    """Debit/credit ledger of one client for the bank accounts the page shows.

    All banks by default (``get_ledger_bank_id`` is None): every bank's rows in one timeline,
    ordered by date, then sales before payments (as always), then bank, then id; the running
    balance runs across banks and the opening balance is every bank's balance before the range
    added up. ``?bank=<id>``: exactly the rows and balances that bank's report always had.
    Each row carries ``bank_id`` so the screen can show which account it went through.
    """
    bank_id = get_ledger_bank_id()
    all_banks = bank_id is None
    client = ShClientCompany.query.get_or_404(client_id)
    if all_banks:
        invoices = client_sale_invoices_all_banks(client_id)
    else:
        invoices = _client_sale_invoices(client_id, bank_id)
    has_invoices = len(invoices) > 0
    banks_with_invoices = client_banks_with_invoices(invoices)
    raw_rows = []

    def sort_key(row_date, kind, row_bank_id, row_id):
        if all_banks:
            return (row_date, kind, row_bank_id or 0, row_id)
        return (row_date, kind, row_id)

    if has_invoices:
        for invoice in invoices:
            raw_rows.append(
                {
                    "sort_key": sort_key(invoice.invoice_date, 0, invoice.bank_id, invoice.id),
                    "date": invoice.invoice_date,
                    "type": "S10",
                    "number": invoice.invoice_number,
                    "extra": invoice.factory_challan_no or "",
                    "narration": _invoice_narration(invoice),
                    "debit": float(invoice.total_amount or 0),
                    "credit": 0.0,
                    "bank_id": invoice.bank_id,
                }
            )

    # Loaded once: the opening/closing balances below use these same rows (identical to the
    # queries get_client_account_balance would run again).
    entries = client_ledger_entries_in(client_id, bank_id)
    for entry in entries:
        if _entry_kind(entry) == ENTRY_PAYMENT:
            raw_rows.append(
                {
                    "sort_key": sort_key(entry.entry_date, 1, entry.bank_id, entry.id),
                    "date": entry.entry_date,
                    "type": "BR",
                    "number": entry.reference_number,
                    "extra": "",
                    "narration": _payment_narration(entry),
                    "notes": entry.notes or "",
                    "debit": 0.0,
                    "credit": float(entry.total_amount or 0),
                    "bank_id": entry.bank_id,
                    "entry_id": entry.id,
                    "source_bank_ledger_id": entry.source_bank_ledger_id,
                }
            )
        elif _entry_kind(entry) == ENTRY_SALE and not (
            client_bank_has_invoices(banks_with_invoices, entry.bank_id)
            if all_banks
            else has_invoices
        ):
            # A bank's client ledger sale rows are only billed when that bank has no sale
            # invoices for the client (unchanged rule, applied per bank in the combined view).
            raw_rows.append(
                {
                    "sort_key": sort_key(entry.entry_date, 0, entry.bank_id, entry.id),
                    "date": entry.entry_date,
                    "type": "S10",
                    "number": entry.reference_number,
                    "extra": entry.factory_challan_no or "",
                    "narration": _ledger_sale_narration(entry),
                    "debit": float(entry.total_amount or 0),
                    "credit": 0.0,
                    "bank_id": entry.bank_id,
                }
            )

    raw_rows.sort(key=lambda row: row["sort_key"])

    balance_from = client_account_balance_all_banks if all_banks else client_account_balance_from
    if date_from:
        opening_before = date_from - timedelta(days=1)
        opening_balance, opening_type = balance_from(
            invoices, entries, before_date=opening_before
        )
    else:
        opening_balance, opening_type = 0.0, "DR"

    filtered = []
    for row in raw_rows:
        if date_from and row["date"] < date_from:
            continue
        if date_to and row["date"] > date_to:
            continue
        filtered.append(row)

    running = opening_balance
    running_type = opening_type
    timeline = []
    total_debit = 0.0
    total_credit = 0.0

    if date_from or date_to:
        timeline.append(
            {
                "date": date_from or (filtered[0]["date"] if filtered else date.today()),
                "type": "",
                "number": "",
                "extra": "",
                "narration": "Opening Balance :====>",
                "debit": 0.0,
                "credit": 0.0,
                "balance": running,
                "balance_type": running_type,
                "is_opening": True,
                "bank_id": None,
            }
        )

    for row in filtered:
        if row["debit"]:
            running, running_type = balance_after_sale(running, running_type, row["debit"])
            total_debit += row["debit"]
        if row["credit"]:
            running, running_type = balance_after_payment(running, running_type, row["credit"])
            total_credit += row["credit"]
        timeline.append(
            {
                **row,
                "balance": running,
                "balance_type": running_type,
                "is_opening": False,
            }
        )

    closing_balance, closing_type = running, running_type
    if not filtered and not (date_from or date_to):
        closing_balance, closing_type = balance_from(invoices, entries)

    # Same-day payments the owner combined show as one row (totals and balances unchanged).
    from app.services.sh_client_combined import client_combined_days, merge_client_report_rows

    timeline = merge_client_report_rows(client_id, timeline, client_combined_days(client_id))

    return {
        "client": client,
        "date_from": date_from,
        "date_to": date_to,
        "opening_balance": opening_balance,
        "opening_type": opening_type,
        "closing_balance": closing_balance,
        "closing_type": closing_type,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "rows": timeline,
    }


def generate_complete_client_ledger_pdf(report: dict) -> BytesIO:
    client = report["client"]
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=0.35 * inch,
        bottomMargin=0.35 * inch,
        leftMargin=0.3 * inch,
        rightMargin=0.3 * inch,
    )
    styles = getSampleStyleSheet()
    elements = []

    brand_red = colors.HexColor("#B21E22")
    header_bg = colors.HexColor("#1A1A1A")
    alt_row = colors.HexColor("#F3F4F6")
    border = colors.HexColor("#9CA3AF")

    title_style = ParagraphStyle(
        "Title",
        parent=styles["Normal"],
        fontSize=14,
        fontName="Helvetica-Bold",
        alignment=TA_CENTER,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontSize=8,
        fontName="Helvetica",
        alignment=TA_RIGHT,
    )
    client_bar_style = ParagraphStyle(
        "ClientBar",
        parent=styles["Normal"],
        fontSize=10,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )
    cell_style = ParagraphStyle(
        "Cell",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        fontName="Helvetica",
    )
    narr_style = ParagraphStyle(
        "Narr",
        parent=styles["Normal"],
        fontSize=7,
        leading=9,
        fontName="Helvetica",
    )
    head_style = ParagraphStyle(
        "Head",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )

    date_from = report["date_from"]
    date_to = report["date_to"]
    if date_from and date_to:
        range_text = f"Dated: {date_from.strftime('%d-%b-%y')} TO {date_to.strftime('%d-%b-%y')}"
    elif date_from:
        range_text = f"From: {date_from.strftime('%d-%b-%y')}"
    elif date_to:
        range_text = f"Up to: {date_to.strftime('%d-%b-%y')}"
    else:
        range_text = "Complete ledger from start"

    elements.append(Paragraph("LEDGER REPORT", title_style))
    elements.append(
        Paragraph(
            f"Printed On: {datetime.now().strftime('%A %d/%m/%Y %H:%M')}<br/>{range_text}",
            meta_style,
        )
    )
    elements.append(Spacer(1, 6))

    client_bar = Table(
        [
            [
                Paragraph(f"{client.id:08d} :===> {client.name.upper()}", client_bar_style),
                Paragraph(
                    f"Balance: {_format_balance(report['closing_balance'], report['closing_type'])}",
                    ParagraphStyle(
                        "Bal",
                        parent=client_bar_style,
                        alignment=TA_RIGHT,
                    ),
                ),
            ]
        ],
        colWidths=[9.0 * inch, 2.0 * inch],
    )
    client_bar.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), header_bg),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(client_bar)
    elements.append(Spacer(1, 6))

    header = [
        Paragraph("Date", head_style),
        Paragraph("Type", head_style),
        Paragraph("No", head_style),
        Paragraph("E-#", head_style),
        Paragraph("Narration", head_style),
        Paragraph("DEBIT", head_style),
        Paragraph("CREDIT", head_style),
        Paragraph("BALANCE", head_style),
    ]
    data = [header]

    for row in report["rows"]:
        data.append(
            [
                Paragraph(row["date"].strftime("%d-%b-%y"), cell_style),
                Paragraph(row.get("pdf_type") or row["type"] or "—", cell_style),
                Paragraph(row.get("pdf_number") or row["number"] or "—", cell_style),
                Paragraph(row["extra"] or "—", cell_style),
                Paragraph(row.get("pdf_narration") or row["narration"], narr_style),
                Paragraph(_format_money(row["debit"]), cell_style),
                Paragraph(_format_money(row["credit"]), cell_style),
                Paragraph(
                    _format_balance(row["balance"], row["balance_type"]),
                    ParagraphStyle(
                        "BalCell",
                        parent=cell_style,
                        alignment=TA_RIGHT,
                        fontName="Helvetica-Bold",
                    ),
                ),
            ]
        )

    totals_row = [
        Paragraph("", cell_style),
        Paragraph("", cell_style),
        Paragraph("", cell_style),
        Paragraph("", cell_style),
        Paragraph("Totals", ParagraphStyle("Tot", parent=cell_style, fontName="Helvetica-Bold")),
        Paragraph(_format_money(report["total_debit"], blank_if_zero=False), cell_style),
        Paragraph(_format_money(report["total_credit"], blank_if_zero=False), cell_style),
        Paragraph(
            _format_balance(report["closing_balance"], report["closing_type"]),
            ParagraphStyle("TotBal", parent=cell_style, fontName="Helvetica-Bold", alignment=TA_RIGHT),
        ),
    ]
    data.append(totals_row)

    col_widths = [0.75 * inch, 0.45 * inch, 0.85 * inch, 0.55 * inch, 4.8 * inch, 0.95 * inch, 0.95 * inch, 1.0 * inch]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), brand_red),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BOX", (0, 0), (-1, -1), 1, border),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (5, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("BACKGROUND", (0, -1), (-1, -1), alt_row),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    elements.append(table)
    elements.append(Spacer(1, 8))
    elements.append(
        Paragraph(
            "Sami Hamas Traders · RN COLOUR Accounts",
            ParagraphStyle(
                "Foot",
                parent=styles["Normal"],
                fontSize=8,
                alignment=TA_CENTER,
                textColor=colors.HexColor("#6B7280"),
            ),
        )
    )

    doc.build(elements)
    buffer.seek(0)
    return buffer
