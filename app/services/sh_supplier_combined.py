"""Supplier ledger views: same-day payments the owner combined, shown as ONE payment.

Used by the Supplier Ledger page and its PDFs (``group_supplier_ledger_by_party``). The owner
presses "Combine into one payment" for a supplier's payments on one date (``sh_combined_payments``);
consecutive payment rows of that supplier on that date are then shown as one row. Display only:
amounts, balances and every bank's own records are unchanged. The Supplier Ledger Complete report
does the same on its own row dicts (``sh_supplier_ledger_report._merge_combined_payments``).
"""
from __future__ import annotations

from app.services.sh_combined_payments import payment_runs
from app.services.sh_ledger_sync import ENTRY_PAYMENT, _entry_kind


def _is_payment(row) -> bool:
    return _entry_kind(row) == ENTRY_PAYMENT


class CombinedSupplierPaymentRow:
    """Several same-day payment rows of one supplier shown as one payment.

    Reads like a ledger entry for the page and the grouped PDF builder: the amount is the sum of
    the parts and the balance is the last part's running balance (the parts are consecutive, so
    that is the balance after all of them). PDFs read it like ONE ordinary payment: ``reference_number``
    is the first part's reference and nothing says "combined" (owner's choice). The page shows
    ``reference_display`` (all parts' references) and lists ``parts``.
    """

    is_combined = True
    entry_type = ENTRY_PAYMENT
    lines = ()
    source_bank_ledger_id = None
    factory_challan_no = None
    id = None
    bank_id = None

    def __init__(self, parts: list):
        first, last = parts[0], parts[-1]
        self.parts = parts
        self.entry_date = first.entry_date
        self.supplier_company_id = first.supplier_company_id
        self.total_amount = sum(float(part.total_amount or 0) for part in parts)
        self.previous_balance = first.previous_balance
        self.previous_balance_type = first.previous_balance_type
        self.current_balance = last.current_balance
        self.current_balance_type = last.current_balance_type
        refs = [part.reference_number or "—" for part in parts]
        self.reference_display = " + ".join(refs)
        self.reference_number = first.reference_number
        self.bank_ids = list(dict.fromkeys(part.bank_id for part in parts))
        notes = [(part.notes or "").strip() for part in parts]
        self.notes = "; ".join(dict.fromkeys(note for note in notes if note))


def merge_supplier_rows(rows: list, supplier_id: int, combined: set) -> tuple[list, dict]:
    """Rows of one supplier in display order -> (rows with combined days merged,
    {first row id: date} for runs of 2+ same-day payments that are not combined yet)."""
    merged: list = []
    combine_starts: dict = {}
    for run in payment_runs(rows, lambda _row: supplier_id, lambda row: row.entry_date, _is_payment):
        if len(run) > 1 and (supplier_id, run[0].entry_date) in combined:
            merged.append(CombinedSupplierPaymentRow(run))
            continue
        if len(run) > 1:
            combine_starts[run[0].id] = run[0].entry_date
        merged.extend(run)
    return merged, combine_starts
