"""Complete supplier ledger report — same layout as the client "Ledger Report Complete".

Accounting view of the supplier's account in our books:
  * Purchase from the supplier  -> CREDIT (we owe them more)
  * Payment made to the supplier -> DEBIT  (we owe them less)
  * Balance = purchases - payments. A normal (payable) balance is shown as a plain number;
    an advance (we paid more than we bought) is shown in brackets, like CR on the client report.

Every payment row carries its details: which bank it was paid from, the bank ledger
reference and note, and whether a payment screenshot (proof) is on file.

Bank accounts: the report covers ALL bank accounts by default and one bank with ?bank=<id>
(``sh_bank.get_ledger_bank_id``). Rows run in (date, purchases before payments, bank, id)
order with the balance worked out across the rows shown; for one bank that is exactly the
report that bank showed before. The screen shows which bank each entry went through; the PDF
never names a bank (``pdf_narration`` / ``method_plain``).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import db
from app.models import (
    ShLedgerEntry,
    ShPaymentScreenshot,
    ShSupplierCompany,
    ShSupplierLedgerEntry,
)
from app.services.sh_bank import filter_by_ledger_bank, get_all_banks, get_ledger_bank_id
from app.services.sh_client_ledger_report import _format_money, _qty_size_text
from app.services.sh_combined_payments import KIND_SUPPLIER, combined_days, payment_runs
from app.services.sh_ledger_sync import (
    ENTRY_PAYMENT,
    _entry_kind,
    supplier_account_balance_from,
    supplier_combined_sort_key,
    supplier_view_entries,
)

PKT = timezone(timedelta(hours=5))

TYPE_PURCHASE = "P10"
TYPE_BANK_PAYMENT = "BP"
TYPE_PAYMENT = "PY"

# Internal balance type: "DR" = we still owe the supplier (payable), "CR" = advance paid.
PAYABLE = "DR"
ADVANCE = "CR"


def format_supplier_balance(amount: float, balance_type: str) -> str:
    """Payable as a plain number, advance in brackets (mirrors the client report)."""
    text = _format_money(amount, blank_if_zero=False)
    return f"({text})" if (balance_type or PAYABLE) == ADVANCE else text


def balance_label(balance_type: str) -> str:
    return "Advance paid" if balance_type == ADVANCE else "Payable"


def _signed(amount: float, balance_type: str) -> float:
    return -float(amount or 0) if balance_type == ADVANCE else float(amount or 0)


def _unsigned(signed: float) -> tuple[float, str]:
    return (signed, PAYABLE) if signed >= 0 else (abs(signed), ADVANCE)


def _purchase_narration(entry: ShSupplierLedgerEntry) -> str:
    parts = []
    if entry.factory_challan_no:
        parts.append(f"G.P #({entry.factory_challan_no})")
    if entry.lines:
        net_weight = sum(float(line.net_weight or 0) for line in entry.lines)
        first = entry.lines[0]
        parts.append(
            f"Wt({net_weight:,.3f}-Kgs) Rate({float(first.unit_price or 0):,.0f}) "
            f"{first.item_name or 'Material'}"
        )
        qty_size = _qty_size_text(entry.lines)
        if qty_size:
            parts.append(qty_size)
        if len(entry.lines) > 1:
            parts.append(f"({len(entry.lines)} line items)")
    if entry.notes:
        parts.append(entry.notes)
    return " ".join(parts) if parts else f"Purchase {entry.reference_number}"


def _clean_bank_note(note: str | None) -> str:
    text = (note or "").strip()
    for prefix in ("Payment sent (bank ledger):", "Payment sent (bank ledger)"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    return text


def _payment_screenshots(supplier_id: int) -> list[ShPaymentScreenshot]:
    """The supplier's payment screenshots in the report's scope (all banks, or ?bank=<id>)."""
    query = ShPaymentScreenshot.query.filter(
        ShPaymentScreenshot.supplier_company_id == supplier_id
    )
    query = filter_by_ledger_bank(query, ShPaymentScreenshot)
    return query.order_by(ShPaymentScreenshot.payment_date.asc(), ShPaymentScreenshot.id.asc()).all()


def _match_proofs(payment_entries: list, proofs: list) -> dict:
    """{payment entry id: proof} — each screenshot proves at most one payment.

    Payments are taken in report order. A screenshot uploaded under the same bank as the
    payment is preferred; only payments still without proof then look at the other banks'
    screenshots. For one bank every screenshot is that bank's, so this is the same matching
    as before.
    """
    proofs_by_bank: dict = {}
    for proof in proofs:
        proofs_by_bank.setdefault(proof.bank_id, []).append(proof)
    used: set[int] = set()
    matched = {}
    for entry in payment_entries:
        proof = _match_proof(
            entry.entry_date, float(entry.total_amount or 0), proofs_by_bank.get(entry.bank_id, []), used
        )
        if proof:
            matched[entry.id] = proof
    for entry in payment_entries:
        if entry.id not in matched:
            proof = _match_proof(entry.entry_date, float(entry.total_amount or 0), proofs, used)
            if proof:
                matched[entry.id] = proof
    return matched


def _match_proof(entry_date: date, amount: float, proofs: list, used: set) -> Optional[ShPaymentScreenshot]:
    """Payment screenshot for the same supplier, date and amount (each proof used once)."""
    for proof in proofs:
        if proof.id in used or proof.payment_date != entry_date:
            continue
        if proof.amount_paid is not None and abs(float(proof.amount_paid) - amount) > 0.5:
            continue
        used.add(proof.id)
        return proof
    return None


def _load_bank_entries(entries) -> dict:
    """The bank ledger rows the payment entries came from, in one query (by primary key)."""
    ids = sorted({entry.source_bank_ledger_id for entry in entries if entry.source_bank_ledger_id})
    found = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        for bank_entry in ShLedgerEntry.query.filter(ShLedgerEntry.id.in_(chunk)).all():
            found[bank_entry.id] = bank_entry
    return found


def _payment_details(
    entry: ShSupplierLedgerEntry, proof, banks: dict, bank_entries: dict | None = None
) -> dict:
    if not entry.source_bank_ledger_id:
        bank_entry = None
    elif bank_entries is not None and entry.source_bank_ledger_id in bank_entries:
        bank_entry = bank_entries[entry.source_bank_ledger_id]
    else:
        bank_entry = db.session.get(ShLedgerEntry, entry.source_bank_ledger_id)
    bank = banks.get(bank_entry.bank_id if bank_entry else entry.bank_id)
    bank_name = bank.name if bank else ""
    if bank_entry is not None:
        method_plain = "Bank payment"
        method = f"Bank payment from {bank_name}" if bank_name else method_plain
        note = _clean_bank_note(bank_entry.notes) or _clean_bank_note(entry.notes)
        reference = f"Bank ledger #{bank_entry.id}"
    else:
        method = method_plain = "Manual payment entry"
        bank_name = ""
        note = (entry.notes or "").strip()
        reference = ""

    tail = ([reference] if reference else []) + ([note] if note else [])
    tail.append("Proof: screenshot on file" if proof else "Proof: not uploaded")
    return {
        "method": method,            # screen: names the bank
        "method_plain": method_plain,  # PDF: never names a bank
        "bank_name": bank_name,
        "reference": reference,
        "note": note,
        "proof": proof,
        "narration": " — ".join([method] + tail),
        "narration_plain": " — ".join([method_plain] + tail),
    }


def _has_proof(details: dict) -> bool:
    """A payment has proof when its screenshot is on file; a combined payment when every part's is."""
    if "part_count" in details:
        return details["proof_count"] == details["part_count"]
    return bool(details["proof"])


def _unique(values) -> list:
    return list(dict.fromkeys(value for value in values if value))


def _combined_payment_row(run: list) -> dict:
    """One row for same-day payments the owner combined: amount = sum, balance = last part's.

    No bank names (the PDF never names a bank; the screen lists the parts with their banks)."""
    first, last = run[0], run[-1]
    details = [row["payment"] for row in run]
    proof_count = sum(1 for item in details if item["proof"])
    if proof_count == len(run):
        proof_text = "Screenshots on file"
    elif proof_count:
        proof_text = f"{proof_count} of {len(run)} uploaded"
    else:
        proof_text = "Not uploaded"
    bank_refs = [item["reference"] for item in details if item["reference"]]
    reference = (
        "Bank ledger " + ", ".join(ref.replace("Bank ledger ", "", 1) for ref in bank_refs)
        if bank_refs else ""
    )
    notes = _unique(item["note"] for item in details)
    parts_text = " + ".join(
        f"{item['reference'] or 'Manual payment ' + (row['number'] or '')}: "
        f"{_format_money(row['debit'], blank_if_zero=False)}"
        for row, item in zip(run, details)
    )
    narration = " — ".join(
        [f"Combined payment ({len(run)} parts)", parts_text]
        + (["; ".join(notes)] if notes else [])
        + [f"Proof: {proof_text[0].lower() + proof_text[1:]}"]
    )
    # The PDF shows the combined payment as ONE ordinary payment (owner's choice): the first
    # part's type / number / method / bank-ledger reference, the notes, the total amount — and no
    # "combined" or parts. The screen keeps the parts.
    if proof_count == len(run):
        pdf_proof = "Screenshot on file"
    elif proof_count:
        pdf_proof = "Partly on file"
    else:
        pdf_proof = "Not uploaded"
    first_details = details[0]
    pdf_narration = " — ".join(
        [first_details["method_plain"]]
        + ([first_details["reference"]] if first_details["reference"] else [])
        + (["; ".join(notes)] if notes else [])
        + [f"Proof: {pdf_proof[0].lower() + pdf_proof[1:]}"]
    )
    payment = {
        "pdf_reference": first_details["reference"],
        "pdf_method": first_details["method_plain"],
        "pdf_proof_text": pdf_proof,
        "method": " + ".join(_unique(item["method"] for item in details)),
        "method_plain": " + ".join(_unique(item["method_plain"] for item in details)),
        "bank_name": " + ".join(_unique(item["bank_name"] for item in details)),
        "reference": reference,
        "note": "; ".join(notes),
        "proof": None,
        "proofs": [item["proof"] for item in details],
        "proof_count": proof_count,
        "part_count": len(run),
        "proof_text": proof_text,
        "narration": narration,
        "narration_plain": narration,
    }
    return {
        "date": first["date"],
        "type": "+".join(_unique(row["type"] for row in run)),
        "number": " + ".join(row["number"] or "—" for row in run),
        "pdf_type": first["type"],
        "pdf_number": first["number"],
        "extra": "",
        "narration": narration,
        "pdf_narration": pdf_narration,
        "debit": sum(row["debit"] for row in run),
        "credit": 0.0,
        "is_payment": True,
        "payment": payment,
        "entry_id": None,
        "bank_entry_id": None,
        "bank_id": None,
        "bank_name": " + ".join(_unique(row["bank_name"] for row in run)),
        "balance": last["balance"],
        "balance_type": last["balance_type"],
        "is_opening": False,
        "combined_parts": run,
        "combined_day": first["date"],
    }


def _merge_combined_payments(timeline: list, supplier_id: int, combined: set) -> list:
    """Show each combined day's consecutive payment rows as one row; mark the first row of other
    runs of 2+ same-day payments with ``can_combine`` (the screen's "Combine" button)."""
    merged = []
    runs = payment_runs(
        timeline, lambda _row: supplier_id, lambda row: row["date"], lambda row: bool(row.get("is_payment"))
    )
    for run in runs:
        if len(run) < 2:
            merged.extend(run)
        elif (supplier_id, run[0]["date"]) in combined:
            merged.append(_combined_payment_row(run))
        else:
            merged.append({**run[0], "can_combine": run[0]["date"]})
            merged.extend(run[1:])
    return merged


def build_supplier_ledger_timeline(
    supplier_id: int,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> dict:
    supplier = ShSupplierCompany.query.get_or_404(supplier_id)
    bank_list = get_all_banks()
    banks = {bank.id: bank for bank in bank_list}
    ledger_bank_id = get_ledger_bank_id()
    proofs = _payment_screenshots(supplier_id)

    raw_rows = []
    # Loaded once: also used for the opening/closing balances below. All banks, or the one
    # bank of ?bank=<id>; report order = (date, purchases before payments, bank, id).
    entries = supplier_view_entries(supplier_id)
    ordered = sorted(entries, key=supplier_combined_sort_key)
    payment_entries = [entry for entry in ordered if _entry_kind(entry) == ENTRY_PAYMENT]
    bank_entries = _load_bank_entries(payment_entries)
    proof_for = _match_proofs(payment_entries, proofs)
    for entry in ordered:
        amount = float(entry.total_amount or 0)
        row_bank = banks.get(entry.bank_id)
        if _entry_kind(entry) == ENTRY_PAYMENT:
            details = _payment_details(entry, proof_for.get(entry.id), banks, bank_entries)
            raw_rows.append(
                {
                    "date": entry.entry_date,
                    "type": TYPE_BANK_PAYMENT if entry.source_bank_ledger_id else TYPE_PAYMENT,
                    "number": entry.reference_number,
                    "extra": "",
                    "narration": details["narration"],
                    "pdf_narration": details["narration_plain"],
                    "debit": amount,
                    "credit": 0.0,
                    "is_payment": True,
                    "payment": details,
                    "entry_id": entry.id,
                    "bank_entry_id": entry.source_bank_ledger_id,
                    "bank_id": entry.bank_id,
                    "bank_name": row_bank.name if row_bank else "",
                }
            )
        else:
            narration = _purchase_narration(entry)
            raw_rows.append(
                {
                    "date": entry.entry_date,
                    "type": TYPE_PURCHASE,
                    "number": entry.reference_number,
                    "extra": entry.factory_challan_no or "",
                    "narration": narration,
                    "pdf_narration": narration,
                    "debit": 0.0,
                    "credit": amount,
                    "is_payment": False,
                    "payment": None,
                    "entry_id": entry.id,
                    "bank_entry_id": None,
                    "bank_id": entry.bank_id,
                    "bank_name": row_bank.name if row_bank else "",
                }
            )

    if date_from:
        opening_balance, opening_type = supplier_account_balance_from(
            entries, before_date=date_from - timedelta(days=1)
        )
    else:
        opening_balance, opening_type = 0.0, PAYABLE

    filtered = [
        row for row in raw_rows
        if not (date_from and row["date"] < date_from) and not (date_to and row["date"] > date_to)
    ]

    timeline = []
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
                "balance": opening_balance,
                "balance_type": opening_type,
                "is_opening": True,
                "is_payment": False,
                "payment": None,
            }
        )

    running = _signed(opening_balance, opening_type)
    total_debit = total_credit = 0.0
    payments = []
    for row in filtered:
        running += row["credit"] - row["debit"]
        total_credit += row["credit"]
        total_debit += row["debit"]
        balance, balance_type = _unsigned(running)
        timeline_row = {**row, "balance": balance, "balance_type": balance_type, "is_opening": False}
        timeline.append(timeline_row)
        if row["is_payment"]:
            payments.append(timeline_row)

    closing_balance, closing_type = _unsigned(running)
    if not filtered and not (date_from or date_to):
        closing_balance, closing_type = supplier_account_balance_from(entries)

    # Same-day payments the owner combined -> one payment row (display only; totals unchanged).
    timeline = _merge_combined_payments(timeline, supplier.id, combined_days(KIND_SUPPLIER, supplier.id))
    payments = [row for row in timeline if row.get("is_payment")]

    # Screen only (combined view): each bank's own balance at the end of the period; together
    # they make up the closing balance above.
    bank_breakdown = []
    if ledger_bank_id is None:
        for bank in bank_list:
            bank_rows = [
                entry for entry in entries
                if entry.bank_id == bank.id and not (date_to and entry.entry_date > date_to)
            ]
            if bank_rows:
                balance, balance_type = supplier_account_balance_from(bank_rows)
                bank_breakdown.append(
                    {"bank_name": bank.name, "balance": balance, "balance_type": balance_type}
                )

    return {
        "supplier": supplier,
        "combined": ledger_bank_id is None,
        "ledger_bank": banks.get(ledger_bank_id) if ledger_bank_id else None,
        "bank_breakdown": bank_breakdown,
        "date_from": date_from,
        "date_to": date_to,
        "opening_balance": opening_balance,
        "opening_type": opening_type,
        "closing_balance": closing_balance,
        "closing_type": closing_type,
        "total_debit": total_debit,      # paid
        "total_credit": total_credit,    # purchased
        "purchase_count": sum(1 for row in filtered if not row["is_payment"]),
        "payment_count": len(payments),
        "proof_count": sum(1 for row in payments if _has_proof(row["payment"])),
        "payments": payments,
        "rows": timeline,
    }


# --------------------------------------------------------------------------- PDF


def generate_complete_supplier_ledger_pdf(report: dict) -> BytesIO:
    supplier = report["supplier"]
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=0.35 * inch,
        bottomMargin=0.35 * inch,
        leftMargin=0.3 * inch,
        rightMargin=0.3 * inch,
        title=f"Supplier Ledger - {supplier.name}",
    )
    styles = getSampleStyleSheet()
    elements = []

    brand_red = colors.HexColor("#B21E22")
    header_bg = colors.HexColor("#1A1A1A")
    alt_row = colors.HexColor("#F3F4F6")
    border = colors.HexColor("#9CA3AF")
    muted = colors.HexColor("#6B7280")
    pay_bg = colors.HexColor("#F0FDF4")

    title_style = ParagraphStyle("Title", parent=styles["Normal"], fontSize=14,
                                 fontName="Helvetica-Bold", alignment=TA_CENTER, spaceAfter=4)
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], fontSize=8,
                                fontName="Helvetica", alignment=TA_RIGHT)
    bar_style = ParagraphStyle("Bar", parent=styles["Normal"], fontSize=10,
                               fontName="Helvetica-Bold", textColor=colors.white)
    cell = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=7, leading=9, fontName="Helvetica")
    cell_bold = ParagraphStyle("CellBold", parent=cell, fontName="Helvetica-Bold")
    cell_right = ParagraphStyle("CellRight", parent=cell, alignment=TA_RIGHT)
    cell_right_bold = ParagraphStyle("CellRightBold", parent=cell_right, fontName="Helvetica-Bold")
    head = ParagraphStyle("Head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    head_right = ParagraphStyle("HeadRight", parent=head, alignment=TA_RIGHT)
    section = ParagraphStyle("Section", parent=styles["Normal"], fontSize=10,
                             fontName="Helvetica-Bold", spaceBefore=4, spaceAfter=4)
    summary_label = ParagraphStyle("SumLabel", parent=cell, textColor=muted, fontSize=7)
    summary_value = ParagraphStyle("SumValue", parent=cell, fontName="Helvetica-Bold", fontSize=10, leading=12)

    date_from, date_to = report["date_from"], report["date_to"]
    if date_from and date_to:
        range_text = f"Dated: {date_from.strftime('%d-%b-%y')} TO {date_to.strftime('%d-%b-%y')}"
    elif date_from:
        range_text = f"From: {date_from.strftime('%d-%b-%y')}"
    elif date_to:
        range_text = f"Up to: {date_to.strftime('%d-%b-%y')}"
    else:
        range_text = "Complete ledger from start"

    elements.append(Paragraph("SUPPLIER LEDGER REPORT", title_style))
    elements.append(Paragraph(
        f"Printed On: {datetime.now(PKT).strftime('%A %d/%m/%Y %H:%M')}<br/>{range_text}", meta_style))
    elements.append(Spacer(1, 6))

    closing_text = format_supplier_balance(report["closing_balance"], report["closing_type"])
    bar = Table(
        [[
            Paragraph(f"{supplier.id:08d} :===> {escape(supplier.name.upper())}", bar_style),
            Paragraph(f"{balance_label(report['closing_type'])}: {closing_text}",
                      ParagraphStyle("BarBal", parent=bar_style, alignment=TA_RIGHT)),
        ]],
        colWidths=[8.4 * inch, 2.6 * inch],
    )
    bar.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), header_bg),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(bar)
    elements.append(Spacer(1, 6))

    # Summary strip
    tiles = [
        ("TOTAL PURCHASED", _format_money(report["total_credit"], blank_if_zero=False),
         f"{report['purchase_count']} purchase(s)"),
        ("TOTAL PAID", _format_money(report["total_debit"], blank_if_zero=False),
         f"{report['payment_count']} payment(s)"),
        ("OPENING BALANCE", format_supplier_balance(report["opening_balance"], report["opening_type"]),
         "before this period")
        if (date_from or date_to)
        else ("PAYMENTS WITH PROOF", f"{report['proof_count']} of {report['payment_count']}",
              "payment screenshots on file"),
        (balance_label(report["closing_type"]).upper(), closing_text, "closing balance"),
    ]
    summary = Table(
        [[Paragraph(f"{label}", summary_label) for label, _v, _n in tiles],
         [Paragraph(value, summary_value) for _l, value, _n in tiles],
         [Paragraph(note, summary_label) for _l, _v, note in tiles]],
        colWidths=[2.75 * inch] * 4,
    )
    summary.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, border),
        ("LINEAFTER", (0, 0), (-2, -1), 0.4, border),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F9FAFB")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(summary)
    elements.append(Spacer(1, 8))

    # Main ledger table
    data = [[
        Paragraph("Date", head), Paragraph("Type", head), Paragraph("No", head), Paragraph("E-#", head),
        Paragraph("Narration", head), Paragraph("DEBIT (PAID)", head_right),
        Paragraph("CREDIT (PURCHASE)", head_right), Paragraph("BALANCE", head_right),
    ]]
    extra_styles = []
    for index, row in enumerate(report["rows"], start=1):
        data.append([
            Paragraph(row["date"].strftime("%d-%b-%y"), cell),
            Paragraph(row.get("pdf_type") or row["type"] or "—", cell),
            Paragraph(escape(row.get("pdf_number") or row["number"] or "—"), cell),
            Paragraph(escape(row["extra"] or "—"), cell),
            Paragraph(escape(row.get("pdf_narration") or row["narration"]),
                      cell_bold if row["is_opening"] else cell),
            Paragraph(_format_money(row["debit"]), cell_right),
            Paragraph(_format_money(row["credit"]), cell_right),
            Paragraph(format_supplier_balance(row["balance"], row["balance_type"]), cell_right_bold),
        ])
        if row.get("is_payment"):
            extra_styles.append(("BACKGROUND", (0, index), (-1, index), pay_bg))
    data.append([
        "", "", "", "", Paragraph("Totals", cell_bold),
        Paragraph(_format_money(report["total_debit"], blank_if_zero=False), cell_right_bold),
        Paragraph(_format_money(report["total_credit"], blank_if_zero=False), cell_right_bold),
        Paragraph(closing_text, cell_right_bold),
    ])
    col_widths = [0.75 * inch, 0.45 * inch, 0.85 * inch, 0.55 * inch, 5.25 * inch,
                  1.0 * inch, 1.15 * inch, 1.0 * inch]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), brand_red),
        ("BOX", (0, 0), (-1, -1), 1, border),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, border),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, -1), (-1, -1), alt_row),
        *extra_styles,
    ]))
    elements.append(table)

    # Payment details (the PDF never names a bank: "Method" instead of the screen's "Paid From")
    payments = report["payments"]
    elements.append(Spacer(1, 10))
    pay_rows = [[
        Paragraph("#", head), Paragraph("Date", head), Paragraph("Reference", head),
        Paragraph("Method", head), Paragraph("Note", head), Paragraph("Proof", head),
        Paragraph("Amount Paid", head_right), Paragraph("Balance After", head_right),
    ]]
    for number, row in enumerate(payments, start=1):
        details = row["payment"]
        pay_rows.append([
            Paragraph(str(number), cell),
            Paragraph(row["date"].strftime("%d-%b-%y"), cell),
            Paragraph(escape(" · ".join(x for x in (
                row.get("pdf_number") or row["number"], details.get("pdf_reference", details["reference"])
            ) if x)), cell),
            Paragraph(escape(details.get("pdf_method") or details["method_plain"]), cell),
            Paragraph(escape(details["note"] or "—"), cell),
            Paragraph(details.get("pdf_proof_text") or details.get("proof_text")
                      or ("Screenshot on file" if details["proof"] else "Not uploaded"), cell),
            Paragraph(_format_money(row["debit"], blank_if_zero=False), cell_right_bold),
            Paragraph(format_supplier_balance(row["balance"], row["balance_type"]), cell_right),
        ])
    if payments:
        pay_rows.append([
            "", "", "", "", "", Paragraph("Total paid", cell_bold),
            Paragraph(_format_money(report["total_debit"], blank_if_zero=False), cell_right_bold), "",
        ])
    else:
        pay_rows.append([Paragraph("No payments in this period.", cell)] + [""] * 7)
    pay_table = Table(
        pay_rows,
        colWidths=[0.3 * inch, 0.7 * inch, 1.75 * inch, 1.3 * inch, 3.5 * inch, 1.15 * inch, 1.2 * inch, 1.1 * inch],
        repeatRows=1,
    )
    pay_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#166534")),
        ("BOX", (0, 0), (-1, -1), 1, border),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, border),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, -1), (-1, -1), alt_row),
    ]
    if not payments:
        pay_style.append(("SPAN", (0, 1), (-1, 1)))
    pay_table.setStyle(TableStyle(pay_style))
    elements.append(KeepTogether([Paragraph(f"Payment Details ({len(payments)})", section), pay_table])
                    if len(payments) < 12 else Paragraph(f"Payment Details ({len(payments)})", section))
    if len(payments) >= 12:
        elements.append(pay_table)

    elements.append(Spacer(1, 8))
    elements.append(Paragraph(
        "P10 = purchase from supplier (credit) · BP = payment from bank ledger · PY = manual payment entry · "
        "Balance in brackets = advance paid to supplier",
        ParagraphStyle("Legend", parent=styles["Normal"], fontSize=7, alignment=TA_CENTER, textColor=muted)))
    elements.append(Spacer(1, 4))
    elements.append(Paragraph(
        "Sami Hamas Traders · RN COLOUR Accounts",
        ParagraphStyle("Foot", parent=styles["Normal"], fontSize=8, alignment=TA_CENTER, textColor=muted)))

    doc.build(elements)
    buffer.seek(0)
    return buffer
