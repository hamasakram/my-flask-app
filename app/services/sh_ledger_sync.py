"""Sync bank payment ledger entries with client/supplier ledgers."""

from app import db
from app.models import ShClientLedgerEntry, ShLedgerEntry, ShSaleInvoice, ShSupplierLedgerEntry
from app.services.sh_bank import filter_by_bank, get_current_sh_bank_id


ENTRY_SALE = "sale"
ENTRY_PAYMENT = "payment"


def _entry_kind(entry) -> str:
    kind = getattr(entry, "entry_type", None) or ENTRY_SALE
    return ENTRY_PAYMENT if kind == ENTRY_PAYMENT else ENTRY_SALE


def _apply_client_ledger_entry(
    running: float, running_type: str, entry: ShClientLedgerEntry
) -> tuple[float, str]:
    amount = float(entry.total_amount or 0)
    if _entry_kind(entry) == ENTRY_PAYMENT:
        return balance_after_payment(running, running_type, amount)
    return balance_after_sale(running, running_type, amount)


def _client_sale_invoices(client_id: int, bank_id: int | None) -> list[ShSaleInvoice]:
    query = ShSaleInvoice.query.filter(ShSaleInvoice.sold_to_client_id == client_id)
    if bank_id:
        query = query.filter(
            db.or_(ShSaleInvoice.bank_id == bank_id, ShSaleInvoice.bank_id.is_(None))
        )
    return query.order_by(
        ShSaleInvoice.invoice_date.asc(), ShSaleInvoice.id.asc()
    ).all()


def _client_ledger_entries(client_id: int) -> list[ShClientLedgerEntry]:
    query = ShClientLedgerEntry.query.filter(
        ShClientLedgerEntry.sold_to_client_id == client_id
    )
    query = filter_by_bank(query, ShClientLedgerEntry)
    return query.order_by(
        ShClientLedgerEntry.entry_date.asc(), ShClientLedgerEntry.id.asc()
    ).all()


def get_client_account_balance(
    client_id: int,
    before_date=None,
    before_ledger_id: int | None = None,
    exclude_invoice_id: int | None = None,
) -> tuple[float, str]:
    """Client balance = total billed (sale invoices) minus payments received.

    When a client has sale invoices, those are the bill totals. Client ledger
    sale rows are ignored in that case to avoid double-counting legacy entries.
    Client ledger payment rows (including bank sync) reduce the balance.
    """
    bank_id = get_current_sh_bank_id()
    return client_account_balance_from(
        _client_sale_invoices(client_id, bank_id),
        _client_ledger_entries(client_id),
        before_date=before_date,
        before_ledger_id=before_ledger_id,
        exclude_invoice_id=exclude_invoice_id,
    )


def client_account_balance_from(
    invoices,
    entries,
    before_date=None,
    before_ledger_id: int | None = None,
    exclude_invoice_id: int | None = None,
) -> tuple[float, str]:
    """``get_client_account_balance`` on rows already loaded by the caller.

    ``invoices`` must be the client's sale invoices as ``_client_sale_invoices`` returns
    them and ``entries`` the client's ledger rows as ``_client_ledger_entries`` returns
    them (same rows, same order), so the result is identical without querying again.
    """
    invoice_sales = 0.0
    for invoice in invoices:
        if exclude_invoice_id and invoice.id == exclude_invoice_id:
            continue
        if before_date and invoice.invoice_date > before_date:
            continue
        invoice_sales += float(invoice.total_amount or 0)

    ledger_sales = 0.0
    total_payments = 0.0
    for entry in entries:
        if before_date and entry.entry_date > before_date:
            continue
        if (
            before_ledger_id is not None
            and entry.entry_date == before_date
            and entry.id >= before_ledger_id
        ):
            continue
        amount = float(entry.total_amount or 0)
        if _entry_kind(entry) == ENTRY_PAYMENT:
            total_payments += amount
        else:
            ledger_sales += amount

    total_sales = invoice_sales if invoice_sales > 0 else ledger_sales
    balance = max(0.0, total_sales - total_payments)
    return balance, "DR"


def get_client_ledger_balance_before(
    client_id: int,
    before_date,
    before_id: int | None = None,
    exclude_invoice_id: int | None = None,
) -> tuple[float, str]:
    """Balance before a new client ledger row or sale invoice on before_date."""
    return get_client_account_balance(
        client_id,
        before_date=before_date,
        before_ledger_id=before_id,
        exclude_invoice_id=exclude_invoice_id,
    )


def get_last_client_ledger_balance(client_id: int) -> tuple[float, str]:
    return get_client_account_balance(client_id)


def compute_invoice_balances(client_id: int) -> dict[int, dict]:
    """FIFO allocation of ledger payments to sale invoices (oldest first)."""
    bank_id = get_current_sh_bank_id()
    invoices = _client_sale_invoices(client_id, bank_id)
    return _fifo_invoice_balances(invoices, _client_ledger_entries(client_id))


def compute_invoice_balances_for_clients(client_ids) -> dict[int, dict[int, dict]]:
    """``compute_invoice_balances`` for many clients with two queries in total.

    Loads the invoice and ledger columns the FIFO needs for the whole current bank once
    (same filters and order as the per-client queries), then runs the unchanged FIFO per
    client. Returns ``{client_id: compute_invoice_balances(client_id)}``.
    """
    wanted = set(client_ids)
    if not wanted:
        return {}
    bank_id = get_current_sh_bank_id()
    invoice_query = db.session.query(
        ShSaleInvoice.id, ShSaleInvoice.sold_to_client_id, ShSaleInvoice.total_amount
    )
    if bank_id:
        invoice_query = invoice_query.filter(
            db.or_(ShSaleInvoice.bank_id == bank_id, ShSaleInvoice.bank_id.is_(None))
        )
    invoices_by_client: dict[int, list] = {}
    for row in invoice_query.order_by(ShSaleInvoice.invoice_date.asc(), ShSaleInvoice.id.asc()):
        if row.sold_to_client_id in wanted:
            invoices_by_client.setdefault(row.sold_to_client_id, []).append(row)

    entry_query = filter_by_bank(
        db.session.query(
            ShClientLedgerEntry.sold_to_client_id,
            ShClientLedgerEntry.entry_type,
            ShClientLedgerEntry.total_amount,
        ),
        ShClientLedgerEntry,
    )
    entries_by_client: dict[int, list] = {}
    for row in entry_query.order_by(
        ShClientLedgerEntry.entry_date.asc(), ShClientLedgerEntry.id.asc()
    ):
        if row.sold_to_client_id in wanted:
            entries_by_client.setdefault(row.sold_to_client_id, []).append(row)

    return {
        client_id: _fifo_invoice_balances(
            invoices_by_client.get(client_id, []), entries_by_client.get(client_id, [])
        )
        for client_id in wanted
    }


def _fifo_invoice_balances(invoices, entries) -> dict[int, dict]:
    payment_pool = 0.0
    for entry in entries:
        if _entry_kind(entry) == ENTRY_PAYMENT:
            payment_pool += float(entry.total_amount or 0)

    result = {}
    for invoice in invoices:
        total = float(invoice.total_amount or 0)
        paid = min(total, payment_pool)
        payment_pool = max(0.0, payment_pool - paid)
        result[invoice.id] = {
            "total": total,
            "paid": paid,
            "remaining": max(0.0, total - paid),
        }
    return result


def get_invoice_remaining(invoice_id: int) -> float:
    from app.models import ShSaleInvoice

    invoice = ShSaleInvoice.query.get(invoice_id)
    if not invoice:
        return 0.0
    balances = compute_invoice_balances(invoice.sold_to_client_id)
    return balances.get(invoice_id, {}).get("remaining", float(invoice.total_amount or 0))


# ---------------------------------------------------------------------------
# Client ledger VIEWS across bank accounts (client ledger page, ledger report, aging).
# ``bank_id=None`` means every bank combined (the default for party ledger pages, see
# sh_bank.get_ledger_bank_id); a bank id gives exactly the rows that bank's view used before.
# The owner's own per-bank records (stored running-balance chains, sale invoice list, entry
# forms, payment receipts) keep using the per-bank functions above.
# ---------------------------------------------------------------------------


def client_ledger_entries_in(client_id: int | None, bank_id: int | None) -> list[ShClientLedgerEntry]:
    """Client ledger rows of one bank (same rows/order as ``_client_ledger_entries`` with that
    bank selected) or, with ``bank_id=None``, of every bank in date order (date, bank, id)."""
    query = ShClientLedgerEntry.query
    if client_id is not None:
        query = query.filter(ShClientLedgerEntry.sold_to_client_id == client_id)
    if bank_id is not None:
        return query.filter(ShClientLedgerEntry.bank_id == bank_id).order_by(
            ShClientLedgerEntry.entry_date.asc(), ShClientLedgerEntry.id.asc()
        ).all()
    return query.order_by(
        ShClientLedgerEntry.entry_date.asc(),
        ShClientLedgerEntry.bank_id.asc(),
        ShClientLedgerEntry.id.asc(),
    ).all()


def client_sale_invoices_all_banks(client_id: int) -> list[ShSaleInvoice]:
    """Every sale invoice of the client, oldest first; same-day invoices by bank, then id."""
    invoices = _client_sale_invoices(client_id, None)
    return sorted(invoices, key=lambda inv: (inv.invoice_date, inv.bank_id or 0, inv.id))


def client_banks_with_invoices(invoices) -> set:
    """Banks whose own view has sale invoices (an invoice with no bank shows in every bank)."""
    return {invoice.bank_id for invoice in invoices}


def client_bank_has_invoices(banks_with_invoices: set, bank_id) -> bool:
    """Whether ``bank_id``'s own view has sale invoices for the client (then that bank's
    client ledger *sale* rows are not billed again, exactly as in the single-bank view)."""
    return bank_id in banks_with_invoices or None in banks_with_invoices


def client_totals_all_banks(invoices, entries, before_date=None) -> tuple[float, float, float]:
    """(total sales, total payments, signed net) for every bank combined.

    Each bank is added up exactly the way its own view adds it up (``client_account_balance_from``):
    its sale invoices are the bills, and its client ledger sale rows only count when it has no
    invoices. An invoice without a bank appears in every bank's view; here it is counted once.
    The per-bank results are then summed, so nothing is clipped per bank.
    """
    no_bank_sales = 0.0
    invoice_sales: dict = {}
    for invoice in invoices:
        if before_date and invoice.invoice_date > before_date:
            continue
        amount = float(invoice.total_amount or 0)
        if invoice.bank_id is None:
            no_bank_sales += amount
        else:
            invoice_sales[invoice.bank_id] = invoice_sales.get(invoice.bank_id, 0.0) + amount

    ledger_sales: dict = {}
    total_payments = 0.0
    for entry in entries:
        if before_date and entry.entry_date > before_date:
            continue
        amount = float(entry.total_amount or 0)
        if _entry_kind(entry) == ENTRY_PAYMENT:
            total_payments += amount
        else:
            ledger_sales[entry.bank_id] = ledger_sales.get(entry.bank_id, 0.0) + amount

    total_sales = no_bank_sales
    for bank_id in set(invoice_sales) | set(ledger_sales):
        bank_invoice_sales = invoice_sales.get(bank_id, 0.0)
        if bank_invoice_sales + no_bank_sales > 0:
            total_sales += bank_invoice_sales
        else:
            total_sales += ledger_sales.get(bank_id, 0.0)
    return total_sales, total_payments, total_sales - total_payments


def client_balance_all_banks_before(
    client_id: int,
    before_date=None,
    exclude_invoice_id: int | None = None,
) -> tuple[float, str]:
    """The client's balance across EVERY bank account up to ``before_date`` — the same figure
    the Client Ledger page shows as "Remaining" (party ledgers are not bank specific).
    Used as the Previous Balance on the sale invoice and client ledger forms."""
    invoices = [
        invoice
        for invoice in client_sale_invoices_all_banks(client_id)
        if not (exclude_invoice_id and invoice.id == exclude_invoice_id)
    ]
    entries = client_ledger_entries_in(client_id, None)
    return client_account_balance_all_banks(invoices, entries, before_date=before_date)


def client_account_balance_all_banks(invoices, entries, before_date=None) -> tuple[float, str]:
    """``client_account_balance_from`` for every bank combined: the banks' balances are added
    up, then shown the same way a single-bank client balance is (never below 0, DR)."""
    _sales, _payments, net = client_totals_all_banks(invoices, entries, before_date=before_date)
    return max(0.0, net), "DR"


class ClientLedgerRowView:
    """A client ledger entry as shown in the all-banks view.

    Everything is read from the stored entry except the running balance, which is worked out
    across every bank in date order. The stored previous/current balance columns are a chain
    per (client, bank) and are never shown in the combined view; nothing here is saved.
    """

    __slots__ = (
        "_entry",
        "previous_balance",
        "previous_balance_type",
        "current_balance",
        "current_balance_type",
    )

    def __init__(self, entry, previous, previous_type, current, current_type):
        self._entry = entry
        self.previous_balance = previous
        self.previous_balance_type = previous_type
        self.current_balance = current
        self.current_balance_type = current_type

    def __getattr__(self, name):
        return getattr(self._entry, name)


def client_rows_with_running_balance(entries) -> list[ClientLedgerRowView]:
    """Running balance over client ledger rows of all banks, in (date, bank, id) order —
    the same arithmetic as ``recalculate_client_ledger_chain`` uses for one bank."""
    ordered = sorted(entries, key=lambda entry: (entry.entry_date, entry.bank_id or 0, entry.id))
    running, running_type = 0.0, "DR"
    rows = []
    for entry in ordered:
        previous, previous_type = running, running_type
        running, running_type = _apply_client_ledger_entry(running, running_type, entry)
        rows.append(ClientLedgerRowView(entry, previous, previous_type, running, running_type))
    return rows


def client_invoice_balances_all_banks(invoices, entries) -> dict[int, dict]:
    """FIFO of every payment (all banks) against every invoice (all banks), oldest first.

    ``invoices`` must be in (date, bank, id) order, as ``client_sale_invoices_all_banks`` gives.
    """
    return _fifo_invoice_balances(invoices, entries)


def _apply_supplier_ledger_entry(
    running: float, running_type: str, entry: ShSupplierLedgerEntry
) -> tuple[float, str]:
    amount = float(entry.total_amount or 0)
    if _entry_kind(entry) == ENTRY_PAYMENT:
        return balance_after_payment(running, running_type, amount)
    return balance_after_sale(running, running_type, amount)


def _supplier_ledger_entries(supplier_id: int) -> list[ShSupplierLedgerEntry]:
    query = ShSupplierLedgerEntry.query.filter(
        ShSupplierLedgerEntry.supplier_company_id == supplier_id
    )
    query = filter_by_bank(query, ShSupplierLedgerEntry)
    return query.order_by(
        ShSupplierLedgerEntry.entry_date.asc(), ShSupplierLedgerEntry.id.asc()
    ).all()


def get_supplier_account_balance(
    supplier_id: int,
    before_date=None,
    before_ledger_id: int | None = None,
) -> tuple[float, str]:
    """Supplier balance = total purchases minus total paid.

    DR = still owed to supplier. CR = advance paid (supplier credit / owes you back).
    """
    return supplier_account_balance_from(
        _supplier_ledger_entries(supplier_id),
        before_date=before_date,
        before_ledger_id=before_ledger_id,
    )


def supplier_account_balance_from(
    entries,
    before_date=None,
    before_ledger_id: int | None = None,
) -> tuple[float, str]:
    """``get_supplier_account_balance`` on the rows ``_supplier_ledger_entries`` returned."""
    total_purchases = 0.0
    total_payments = 0.0
    for entry in entries:
        if before_date and entry.entry_date > before_date:
            continue
        if (
            before_ledger_id is not None
            and entry.entry_date == before_date
            and entry.id >= before_ledger_id
        ):
            continue
        amount = float(entry.total_amount or 0)
        if _entry_kind(entry) == ENTRY_PAYMENT:
            total_payments += amount
        else:
            total_purchases += amount

    net = total_purchases - total_payments
    if net >= 0:
        return net, "DR"
    return abs(net), "CR"


def get_supplier_ledger_balance_before(
    supplier_id: int,
    before_date,
    before_id: int | None = None,
) -> tuple[float, str]:
    """Balance before a new supplier ledger entry on before_date."""
    return get_supplier_account_balance(
        supplier_id,
        before_date=before_date,
        before_ledger_id=before_id,
    )


def get_last_supplier_ledger_balance(supplier_id: int) -> tuple[float, str]:
    return get_supplier_account_balance(supplier_id)


def supplier_balance_all_banks_before(supplier_id: int, before_date=None) -> tuple[float, str]:
    """The supplier's balance across EVERY bank account up to ``before_date`` — the same figure
    the Supplier Ledger page shows (all banks). Used as the Previous Balance on the forms."""
    entries = (
        ShSupplierLedgerEntry.query.filter(ShSupplierLedgerEntry.supplier_company_id == supplier_id)
        .order_by(ShSupplierLedgerEntry.entry_date.asc(), ShSupplierLedgerEntry.id.asc())
        .all()
    )
    return supplier_account_balance_from(entries, before_date=before_date)


# --- Supplier ledger VIEWS (Supplier Ledger page, Supplier Ledger Complete, their PDFs) ---
# These show the supplier's ledger across ALL bank accounts by default; ?bank=<id> narrows
# them to one bank (sh_bank.get_ledger_bank_id). The stored previous/current balance columns
# are a running chain per (supplier, bank) — the owner's per-bank record, kept as it is — so
# the combined view works its running balance out on the fly instead of showing them.
# Entry forms, get_supplier_account_balance & co. above stay tied to the selected bank.


def supplier_view_entries(supplier_id: int | None = None) -> list[ShSupplierLedgerEntry]:
    """Supplier ledger rows in the view scope (all banks, or ?bank=<id>), date/id order."""
    from app.services.sh_bank import filter_by_ledger_bank

    query = filter_by_ledger_bank(ShSupplierLedgerEntry.query, ShSupplierLedgerEntry)
    if supplier_id is not None:
        query = query.filter(ShSupplierLedgerEntry.supplier_company_id == supplier_id)
    return query.order_by(
        ShSupplierLedgerEntry.entry_date.asc(), ShSupplierLedgerEntry.id.asc()
    ).all()


def supplier_combined_sort_key(entry) -> tuple:
    """Combined (all banks) order: date, purchases before payments on the same day (the order
    Supplier Ledger Complete uses), then bank id, then entry id — stable and repeatable."""
    return (
        entry.entry_date,
        1 if _entry_kind(entry) == ENTRY_PAYMENT else 0,
        entry.bank_id or 0,
        entry.id,
    )


class SupplierLedgerViewRow:
    """A supplier ledger entry with its running balance across all banks.

    Every attribute other than the four balance fields is read from the entry itself, so
    templates and the PDF builder can use it exactly like the entry.
    """

    __slots__ = (
        "entry",
        "previous_balance",
        "previous_balance_type",
        "current_balance",
        "current_balance_type",
    )

    def __init__(self, entry, previous, previous_type, current, current_type):
        self.entry = entry
        self.previous_balance = previous
        self.previous_balance_type = previous_type
        self.current_balance = current
        self.current_balance_type = current_type

    def __getattr__(self, name):
        return getattr(self.entry, name)


def supplier_combined_rows(entries) -> list[SupplierLedgerViewRow]:
    """One supplier's rows from every bank in combined order, running balance from zero."""
    running, running_type = 0.0, "DR"
    rows = []
    for entry in sorted(entries, key=supplier_combined_sort_key):
        previous, previous_type = running, running_type
        running, running_type = _apply_supplier_ledger_entry(running, running_type, entry)
        rows.append(
            SupplierLedgerViewRow(entry, previous, previous_type, running, running_type)
        )
    return rows


def balance_after_sale(previous: float, prev_type: str, amount: float) -> tuple[float, str]:
    signed = _signed_balance(previous, prev_type) + float(amount or 0)
    return _from_signed_balance(signed)


def balance_after_payment(previous: float, prev_type: str, amount: float) -> tuple[float, str]:
    signed = _signed_balance(previous, prev_type) - float(amount or 0)
    return _from_signed_balance(signed)


def _signed_balance(amount: float, balance_type: str) -> float:
    """Positive = DR (owed), negative = CR (advance/credit)."""
    if (balance_type or "DR") == "CR":
        return -float(amount or 0)
    return float(amount or 0)


def _from_signed_balance(signed: float) -> tuple[float, str]:
    if signed >= 0:
        return signed, "DR"
    return abs(signed), "CR"


def recalculate_client_ledger_chain(client_id: int, bank_id: int) -> None:
    entries = (
        ShClientLedgerEntry.query.filter_by(
            sold_to_client_id=client_id,
            bank_id=bank_id,
        )
        .order_by(ShClientLedgerEntry.entry_date.asc(), ShClientLedgerEntry.id.asc())
        .all()
    )
    running = 0.0
    running_type = "DR"
    for entry in entries:
        entry.previous_balance = running
        entry.previous_balance_type = running_type
        running, running_type = _apply_client_ledger_entry(running, running_type, entry)
        entry.current_balance = running
        entry.current_balance_type = running_type


def recalculate_supplier_ledger_chain(supplier_id: int, bank_id: int) -> None:
    entries = (
        ShSupplierLedgerEntry.query.filter_by(
            supplier_company_id=supplier_id,
            bank_id=bank_id,
        )
        .order_by(ShSupplierLedgerEntry.entry_date.asc(), ShSupplierLedgerEntry.id.asc())
        .all()
    )
    running = 0.0
    running_type = "DR"
    for entry in entries:
        entry.previous_balance = running
        entry.previous_balance_type = running_type
        amount = float(entry.total_amount or 0)
        if _entry_kind(entry) == ENTRY_PAYMENT:
            running, running_type = balance_after_payment(running, running_type, amount)
        else:
            running, running_type = balance_after_sale(running, running_type, amount)
        entry.current_balance = running
        entry.current_balance_type = running_type


def _linked_client_bank_ids() -> set[int]:
    rows = (
        db.session.query(ShClientLedgerEntry.source_bank_ledger_id)
        .filter(ShClientLedgerEntry.source_bank_ledger_id.isnot(None))
        .all()
    )
    return {row[0] for row in rows}


def _linked_supplier_bank_ids() -> set[int]:
    rows = (
        db.session.query(ShSupplierLedgerEntry.source_bank_ledger_id)
        .filter(ShSupplierLedgerEntry.source_bank_ledger_id.isnot(None))
        .all()
    )
    return {row[0] for row in rows}


def sync_bank_entry_to_party_ledgers(bank_entry: ShLedgerEntry, user_id: int) -> list[str]:
    """Create client/supplier ledger payment rows from a bank ledger entry."""
    messages = []
    client_pairs: set[tuple[int, int]] = set()
    supplier_pairs: set[tuple[int, int]] = set()

    if bank_entry.client_company_id and float(bank_entry.credit or 0) > 0:
        existing = ShClientLedgerEntry.query.filter_by(
            source_bank_ledger_id=bank_entry.id
        ).first()
        if not existing and bank_entry.bank_id:
            amount = float(bank_entry.credit)
            entry = ShClientLedgerEntry(
                bank_id=bank_entry.bank_id,
                entry_date=bank_entry.entry_date,
                reference_number=f"PAY-BL-{bank_entry.id}",
                sold_to_client_id=bank_entry.client_company_id,
                location="MULTAN",
                previous_balance=0,
                previous_balance_type="DR",
                current_balance=0,
                current_balance_type="DR",
                total_amount=amount,
                entry_type=ENTRY_PAYMENT,
                source_bank_ledger_id=bank_entry.id,
                notes=f"Payment received (bank ledger): {bank_entry.notes or ''}".strip(),
                created_by_id=user_id,
            )
            db.session.add(entry)
            client_pairs.add((bank_entry.client_company_id, bank_entry.bank_id))
            messages.append("Client ledger updated with payment received.")

    if bank_entry.supplier_company_id and float(bank_entry.debit or 0) > 0:
        existing = ShSupplierLedgerEntry.query.filter_by(
            source_bank_ledger_id=bank_entry.id
        ).first()
        if not existing and bank_entry.bank_id:
            amount = float(bank_entry.debit)
            entry = ShSupplierLedgerEntry(
                bank_id=bank_entry.bank_id,
                entry_date=bank_entry.entry_date,
                reference_number=f"PAY-BL-{bank_entry.id}",
                supplier_company_id=bank_entry.supplier_company_id,
                location="MULTAN",
                previous_balance=0,
                previous_balance_type="DR",
                current_balance=0,
                current_balance_type="DR",
                total_amount=amount,
                entry_type=ENTRY_PAYMENT,
                source_bank_ledger_id=bank_entry.id,
                notes=f"Payment sent (bank ledger): {bank_entry.notes or ''}".strip(),
                created_by_id=user_id,
            )
            db.session.add(entry)
            supplier_pairs.add((bank_entry.supplier_company_id, bank_entry.bank_id))
            messages.append("Supplier ledger updated with payment sent.")

    db.session.flush()
    for client_id, bank_id in client_pairs:
        recalculate_client_ledger_chain(client_id, bank_id)
    for supplier_id, bank_id in supplier_pairs:
        recalculate_supplier_ledger_chain(supplier_id, bank_id)

    return messages


def resync_bank_entry_party_ledgers(bank_entry: ShLedgerEntry, user_id: int) -> None:
    """Replace linked party ledger rows after a bank entry edit."""
    client_id = bank_entry.client_company_id
    supplier_id = bank_entry.supplier_company_id
    bank_id = bank_entry.bank_id
    remove_linked_party_entries(bank_entry.id)
    sync_bank_entry_to_party_ledgers(bank_entry, user_id)
    if client_id and bank_id:
        recalculate_client_ledger_chain(client_id, bank_id)
    if supplier_id and bank_id:
        recalculate_supplier_ledger_chain(supplier_id, bank_id)


def remove_linked_party_entries(bank_ledger_id: int) -> None:
    ShClientLedgerEntry.query.filter_by(source_bank_ledger_id=bank_ledger_id).delete(
        synchronize_session=False
    )
    ShSupplierLedgerEntry.query.filter_by(source_bank_ledger_id=bank_ledger_id).delete(
        synchronize_session=False
    )


def recalculate_all_ledger_chains() -> None:
    """Recalculate every client/supplier ledger chain for all banks."""
    for row in db.session.query(
        ShClientLedgerEntry.sold_to_client_id, ShClientLedgerEntry.bank_id
    ).distinct():
        recalculate_client_ledger_chain(row[0], row[1])
    for row in db.session.query(
        ShSupplierLedgerEntry.supplier_company_id, ShSupplierLedgerEntry.bank_id
    ).distinct():
        recalculate_supplier_ledger_chain(row[0], row[1])


def sync_unsynced_bank_payments() -> dict[str, int]:
    """Import bank ledger client/supplier payments missing from party ledgers."""
    from sqlalchemy import inspect as sa_inspect

    from app.models import AppSetting
    from app.services.sh_bank import get_default_bank

    stats = {"client_payments": 0, "supplier_payments": 0}
    if not sa_inspect(db.engine).has_table("sh_ledger_entries"):
        return stats

    default_bank = get_default_bank()
    linked_clients = _linked_client_bank_ids()
    linked_suppliers = _linked_supplier_bank_ids()

    client_entries = (
        ShLedgerEntry.query.filter(
            ShLedgerEntry.client_company_id.isnot(None),
            ShLedgerEntry.credit > 0,
        )
        .order_by(ShLedgerEntry.entry_date.asc(), ShLedgerEntry.id.asc())
        .all()
    )
    for bank_entry in client_entries:
        if bank_entry.id in linked_clients:
            continue
        if not bank_entry.bank_id and default_bank:
            bank_entry.bank_id = default_bank.id
        if not bank_entry.bank_id:
            continue
        amount = float(bank_entry.credit)
        entry = ShClientLedgerEntry(
            bank_id=bank_entry.bank_id,
            entry_date=bank_entry.entry_date,
            reference_number=f"PAY-BL-{bank_entry.id}",
            sold_to_client_id=bank_entry.client_company_id,
            location="MULTAN",
            previous_balance=0,
            previous_balance_type="DR",
            current_balance=0,
            current_balance_type="DR",
            total_amount=amount,
            entry_type=ENTRY_PAYMENT,
            source_bank_ledger_id=bank_entry.id,
            notes=f"Payment received (bank ledger): {bank_entry.notes or ''}".strip(),
            created_by_id=bank_entry.created_by_id,
        )
        db.session.add(entry)
        stats["client_payments"] += 1

    supplier_entries = (
        ShLedgerEntry.query.filter(
            ShLedgerEntry.supplier_company_id.isnot(None),
            ShLedgerEntry.debit > 0,
        )
        .order_by(ShLedgerEntry.entry_date.asc(), ShLedgerEntry.id.asc())
        .all()
    )
    for bank_entry in supplier_entries:
        if bank_entry.id in linked_suppliers:
            continue
        if not bank_entry.bank_id and default_bank:
            bank_entry.bank_id = default_bank.id
        if not bank_entry.bank_id:
            continue
        amount = float(bank_entry.debit)
        entry = ShSupplierLedgerEntry(
            bank_id=bank_entry.bank_id,
            entry_date=bank_entry.entry_date,
            reference_number=f"PAY-BL-{bank_entry.id}",
            supplier_company_id=bank_entry.supplier_company_id,
            location="MULTAN",
            previous_balance=0,
            previous_balance_type="DR",
            current_balance=0,
            current_balance_type="DR",
            total_amount=amount,
            entry_type=ENTRY_PAYMENT,
            source_bank_ledger_id=bank_entry.id,
            notes=f"Payment sent (bank ledger): {bank_entry.notes or ''}".strip(),
            created_by_id=bank_entry.created_by_id,
        )
        db.session.add(entry)
        stats["supplier_payments"] += 1

    db.session.flush()
    recalculate_all_ledger_chains()

    flag_key = "sh_ledger_sync_v1"
    setting = AppSetting.query.filter_by(key=flag_key).first()
    if setting:
        setting.value = "done"
    else:
        db.session.add(AppSetting(key=flag_key, value="done"))
    db.session.commit()
    return stats


def backfill_unsynced_bank_payments() -> None:
    """Startup hook — always sync any missing bank payments, then recalculate."""
    sync_unsynced_bank_payments()


def fix_mashaallah_packages_bill() -> None:
    """Correct MashaAllah Packages purchase total (4,170,530 → 4,194,599)."""
    from datetime import date

    from app.models import AppSetting, ShSupplierCompany, ShSupplierLedgerLine

    flag_key = "fix_mashaallah_packages_bill_v1"
    if AppSetting.query.filter_by(key=flag_key).first():
        return

    supplier = (
        ShSupplierCompany.query.filter(
            db.func.lower(ShSupplierCompany.name).like("%masha%packages%")
        ).first()
    )
    if not supplier:
        return

    purchase_entries = (
        ShSupplierLedgerEntry.query.filter_by(
            supplier_company_id=supplier.id,
        )
        .filter(ShSupplierLedgerEntry.entry_type != ENTRY_PAYMENT)
        .order_by(
            ShSupplierLedgerEntry.entry_date.asc(),
            ShSupplierLedgerEntry.id.asc(),
        )
        .all()
    )
    if not purchase_entries:
        return

    expected_total = 4_194_599.0
    current_total = sum(float(entry.total_amount or 0) for entry in purchase_entries)
    if abs(current_total - expected_total) < 1:
        db.session.add(AppSetting(key=flag_key, value="already_correct"))
        db.session.commit()
        return

    wrong_total = 4_170_530.0
    if abs(current_total - wrong_total) > 1:
        return

    delta = expected_total - current_total
    target_entry = None
    for entry in reversed(purchase_entries):
        note = (entry.notes or "").lower()
        if "bopp" in note or entry.entry_date == date(2026, 6, 22):
            target_entry = entry
            break
    if not target_entry:
        target_entry = max(purchase_entries, key=lambda e: float(e.total_amount or 0))

    target_entry.total_amount = float(target_entry.total_amount or 0) + delta
    if target_entry.lines:
        last_line = target_entry.lines[-1]
        last_line.line_total = float(last_line.line_total or 0) + delta
    else:
        db.session.add(
            ShSupplierLedgerLine(
                entry_id=target_entry.id,
                line_number=1,
                item_name="Bill adjustment (660 BOPP)",
                size="",
                qty=0,
                qty_unit="KG",
                gross_weight=0,
                net_weight=0,
                unit_price=0,
                line_total=delta,
            )
        )

    bank_ids = {
        row[0]
        for row in db.session.query(ShSupplierLedgerEntry.bank_id)
        .filter_by(supplier_company_id=supplier.id)
        .distinct()
    }
    for bank_id in bank_ids:
        if bank_id:
            recalculate_supplier_ledger_chain(supplier.id, bank_id)

    db.session.add(AppSetting(key=flag_key, value="done"))
    db.session.commit()
