"""Combined payments: a party's payments on one date shown as one payment in the party ledgers.

The owner pays a supplier (or a client pays him) on the same day from / into different bank
accounts. Each bank keeps its own entry, but the party ledgers (Supplier/Client Ledger, Ledger
Complete and their PDFs) can show those parts as ONE payment. The owner chooses per day with the
"Combine into one payment" button on the ledger pages; "Separate" undoes it.

Display only: totals, running balances and every bank's own records stay exactly the same.
"""
from datetime import date

from sqlalchemy import func

from app import db
from app.models import ShClientLedgerEntry, ShCombinedPayment, ShSupplierLedgerEntry

KIND_SUPPLIER = "supplier"
KIND_CLIENT = "client"
KINDS = (KIND_SUPPLIER, KIND_CLIENT)
ENTRY_PAYMENT = "payment"


def _party_ledger(kind: str):
    """(model, party column) of the party ledger table for this kind."""
    if kind == KIND_SUPPLIER:
        return ShSupplierLedgerEntry, ShSupplierLedgerEntry.supplier_company_id
    if kind == KIND_CLIENT:
        return ShClientLedgerEntry, ShClientLedgerEntry.sold_to_client_id
    raise ValueError(f"Unknown party kind: {kind!r}")


def combined_days(kind: str, party_id: int | None = None) -> set[tuple[int, date]]:
    """{(party_id, date)} the owner has combined. One query; pass party_id for one party."""
    query = db.session.query(ShCombinedPayment.party_id, ShCombinedPayment.pay_date).filter(
        ShCombinedPayment.party_kind == kind
    )
    if party_id is not None:
        query = query.filter(ShCombinedPayment.party_id == party_id)
    return {(pid, day) for pid, day in query.all()}


def days_with_several_payments(kind: str, party_id: int | None = None) -> set[tuple[int, date]]:
    """{(party_id, date)} with two or more payment rows across all banks (could be combined)."""
    model, party_col = _party_ledger(kind)
    query = (
        db.session.query(party_col, model.entry_date)
        .filter(model.entry_type == ENTRY_PAYMENT)
        .group_by(party_col, model.entry_date)
        .having(func.count(model.id) >= 2)
    )
    if party_id is not None:
        query = query.filter(party_col == party_id)
    return {(pid, day) for pid, day in query.all()}


def combine_day(kind: str, party_id: int, pay_date: date, user_id: int | None) -> ShCombinedPayment:
    """Mark the party's payments on pay_date as one payment (no-op if already combined)."""
    if kind not in KINDS:
        raise ValueError("Unknown ledger.")
    existing = ShCombinedPayment.query.filter_by(
        party_kind=kind, party_id=party_id, pay_date=pay_date
    ).first()
    if existing:
        return existing
    record = ShCombinedPayment(party_kind=kind, party_id=party_id, pay_date=pay_date, created_by_id=user_id)
    db.session.add(record)
    db.session.flush()
    return record


def separate_day(kind: str, party_id: int, pay_date: date) -> ShCombinedPayment | None:
    """Show the party's payments on pay_date separately again. Returns the removed record."""
    record = ShCombinedPayment.query.filter_by(
        party_kind=kind, party_id=party_id, pay_date=pay_date
    ).first()
    if record:
        db.session.delete(record)
        db.session.flush()
    return record


def payment_runs(rows, party_of, date_of, is_payment) -> list[list]:
    """Split display rows (already in display order) into runs: consecutive payment rows of the
    same party on the same date form one run; every other row is a run of one.

    A run of 2+ rows whose (party, date) is in combined_days() is shown as one payment; a run of
    2+ that is not combined gets the "Combine into one payment" button. Only consecutive rows
    are joined, so running balances stay right (the joined row shows the last row's balance).
    """
    runs: list[list] = []
    for row in rows:
        if runs and is_payment(row) and is_payment(runs[-1][-1]):
            last = runs[-1][-1]
            if party_of(row) == party_of(last) and date_of(row) == date_of(last):
                runs[-1].append(row)
                continue
        runs.append([row])
    return runs
