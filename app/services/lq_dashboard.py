"""Read-only figures for the "Rose Liquid" dashboard widgets.

* latest_activity(module)  — the 3 newest real things that happened in a module, for the
  Card Stack ("Latest activity") on its dashboard.
* compass_*()               — which way money "leans" for the Liquid Compass dial.
* orbit_actions(module)     — quick-add pages for the Radial Orbit "+" button.

Nothing here writes to the database.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from flask import current_app, url_for
from sqlalchemy import func

from app.models import (
    ReadyItem,
    AccountPayment,
    AccountPurchase,
    BankLedgerEntry,
    ChemicalTransaction,
    GlueTransaction,
    HallStockMovement,
    HallStockPurchase,
    HomeLedgerEntry,
    InventoryTransaction,
    MaterialTransaction,
    PrintJob,
    ShLedgerEntry,
    ShPaymentReceipt,
    ShSaleInvoice,
    db,
)

LIMIT = 3


# ---------------------------------------------------------------------------- helpers


def _endpoint_ok(endpoint: str) -> bool:
    return endpoint in current_app.view_functions


def _url(endpoint: str, **values) -> Optional[str]:
    if not _endpoint_ok(endpoint):
        return None
    try:
        return url_for(endpoint, **values)
    except Exception:  # noqa: BLE001 - a missing argument just means "no link"
        return None


def _num(value, places: int = 0) -> str:
    text = f"{float(value or 0):,.{places}f}"
    if places and "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def when_label(day: Optional[date], today: Optional[date] = None) -> str:
    """'Today', 'Yesterday', '3 days ago', or '12 Nov' (dates are the records' own dates)."""
    if not day:
        return ""
    if isinstance(day, datetime):
        day = day.date()
    from app.services.print_jobs import pkt_today

    today = today or pkt_today()
    diff = (today - day).days
    if diff == 0:
        return "Today"
    if diff == 1:
        return "Yesterday"
    if 1 < diff < 7:
        return f"{diff} days ago"
    if diff < 0:
        return day.strftime("%d %b")
    return day.strftime("%d %b") if day.year == today.year else day.strftime("%d %b %Y")


def _item(kind, title, detail, day, sort_key, href=None, amount=None, tone="rose"):
    return {
        "kind": kind,  # icon key in shared/_folio_dash.html
        "title": title,
        "detail": detail,
        "amount": amount,  # shown only to roles that may see money (can_view_sensitive)
        "date": day,
        "when": when_label(day),
        "href": href,
        "tone": tone,  # rose | green | amber | ink
        "_sort": sort_key,
    }


def _newest(items: list[dict]) -> list[dict]:
    items.sort(key=lambda it: it["_sort"], reverse=True)
    out = items[:LIMIT]
    for it in out:
        it.pop("_sort", None)
    return out


def _key(day, created, ident) -> tuple:
    return (day or date.min, created or datetime.min, ident or 0)


# ---------------------------------------------------------------------------- activity


def _ink() -> list[dict]:
    rows = (
        InventoryTransaction.query.order_by(
            InventoryTransaction.transaction_date.desc(), InventoryTransaction.id.desc()
        )
        .limit(LIMIT)
        .all()
    )
    items = []
    for t in rows:
        is_in = t.transaction_type == InventoryTransaction.TRANSACTION_CANS_IN
        ink = t.ink_type
        name = " ".join(x for x in ((ink.color_code or "") if ink else "", ink.name if ink else "") if x)
        qty = f"{_num(t.quantity, 2)} can{'' if float(t.quantity or 0) == 1 else 's'}"
        items.append(
            _item(
                "in" if is_in else "out",
                "Cans in" if is_in else "Cans out",
                f"{name or 'Ink'} · {qty}",
                t.transaction_date,
                _key(t.transaction_date, t.created_at, t.id),
                _url("inventory.cans_in" if is_in else "inventory.cans_out"),
                tone="green" if is_in else "rose",
            )
        )
    return items


def _materials() -> list[dict]:
    items = []
    for t in (
        MaterialTransaction.query.order_by(
            MaterialTransaction.transaction_date.desc(), MaterialTransaction.id.desc()
        )
        .limit(LIMIT)
        .all()
    ):
        is_in = t.transaction_type == MaterialTransaction.TRANSACTION_STOCK_IN
        m = t.material
        name = " ".join(x for x in ((m.name if m else "Material"), (m.size if m else "")) if x)
        items.append(
            _item(
                "in" if is_in else "out",
                "Stock in" if is_in else "Stock left",
                f"{name} · {_num(t.quantity, 2)} kg",
                t.transaction_date,
                _key(t.transaction_date, t.created_at, t.id),
                _url("materials.stock_in" if is_in else "materials.stock_left"),
                tone="green" if is_in else "rose",
            )
        )
    for p in (
        HallStockPurchase.query.order_by(HallStockPurchase.purchase_date.desc(), HallStockPurchase.id.desc())
        .limit(LIMIT)
        .all()
    ):
        name = " ".join(x for x in (p.material_name, p.size) if x)
        hall = "Machine Hall" if p.location == "machine_hall" else "In Hall"
        items.append(
            _item(
                "cart",
                f"Purchase · {hall}",
                f"{name} · {_num(p.kg, 2)} kg" + (f" · {p.supplier_name}" if p.supplier_name else ""),
                p.purchase_date,
                _key(p.purchase_date, p.created_at, p.id),
                _url("materials.hall_purchases"),
                amount=p.amount,
                tone="amber",
            )
        )
    for mv in (
        HallStockMovement.query.order_by(HallStockMovement.movement_date.desc(), HallStockMovement.id.desc())
        .limit(LIMIT)
        .all()
    ):
        transfer = mv.movement_type == HallStockMovement.TYPE_TRANSFER
        back = mv.movement_type == HallStockMovement.TYPE_RETURN
        name = " ".join(x for x in (mv.material_name, mv.size) if x)
        items.append(
            _item(
                "move" if transfer or back else "out",
                "Sent to Machine Hall" if transfer else ("Back to In Hall" if back else "Used in Machine Hall"),
                f"{name} · {_num(mv.gross_kg, 2)} kg",
                mv.movement_date,
                _key(mv.movement_date, mv.created_at, mv.id),
                _url("materials.in_hall_stock" if transfer or back else "materials.machine_hall_stock"),
                tone="ink",
            )
        )
    return items


def _product(model, prefix: str) -> list[dict]:
    items = []
    for t in model.query.order_by(model.transaction_date.desc(), model.id.desc()).limit(LIMIT).all():
        is_in = t.transaction_type == model.TRANSACTION_RECEIVED
        item = t.item
        unit = (item.unit_type if item else "") or ""
        items.append(
            _item(
                "in" if is_in else "out",
                "Stock received" if is_in else "Stock used",
                f"{item.name if item else 'Item'} · {_num(t.quantity, 2)} {unit}".strip(),
                t.transaction_date,
                _key(t.transaction_date, t.created_at, t.id),
                _url(f"{prefix}.receive_stock" if is_in else f"{prefix}.use_stock"),
                tone="green" if is_in else "rose",
            )
        )
    return items


def _jobs() -> list[dict]:
    from app.services.print_jobs import to_pkt

    items = []
    for job in PrintJob.query.order_by(PrintJob.created_at.desc(), PrintJob.id.desc()).limit(LIMIT).all():
        who = f" · {job.customer_name}" if job.customer_name else ""
        items.append(
            _item(
                "job",
                f"Job added · {job.job_number}",
                f"{job.job_name}{who}",
                job.job_date,
                _key(job.job_date, job.created_at, job.id),
                _url("jobs.job_detail", job_id=job.id) or _url("jobs.jobs_list"),
                tone="ink",
            )
        )
    done = (
        PrintJob.query.filter(PrintJob.completed_at.isnot(None))
        .order_by(PrintJob.completed_at.desc())
        .limit(LIMIT)
        .all()
    )
    for job in done:
        when = to_pkt(job.completed_at)
        day = when.date() if when else job.job_date
        items.append(
            _item(
                "check",
                f"Job completed · {job.job_number}",
                job.job_name,
                day,
                _key(day, job.completed_at, job.id),
                _url("jobs.job_detail", job_id=job.id) or _url("jobs.jobs_list"),
                tone="green",
            )
        )
    return items


def _sh() -> list[dict]:
    from app.services.sh_bank import get_current_sh_bank_id

    bank_id = get_current_sh_bank_id()
    items = []
    q = ShLedgerEntry.query
    if bank_id:
        q = q.filter(ShLedgerEntry.bank_id == bank_id)
    for e in q.order_by(ShLedgerEntry.entry_date.desc(), ShLedgerEntry.id.desc()).limit(LIMIT).all():
        incoming = float(e.credit or 0) > 0
        party = (e.client.name if e.client else None) or (e.supplier.name if e.supplier else None) or (
            e.partner.name if e.partner else None
        )
        amount = float(e.credit or 0) if incoming else float(e.debit or 0)
        items.append(
            _item(
                "in" if incoming else "out",
                "Payment received" if incoming else "Payment sent",
                party or (e.notes or "Bank payments ledger")[:60],
                e.entry_date,
                _key(e.entry_date, e.created_at, e.id),
                _url("sh_main.payments"),
                amount=amount,
                tone="green" if incoming else "rose",
            )
        )
    q = ShSaleInvoice.query
    if bank_id:
        q = q.filter(ShSaleInvoice.bank_id == bank_id)
    for inv in q.order_by(ShSaleInvoice.invoice_date.desc(), ShSaleInvoice.id.desc()).limit(LIMIT).all():
        items.append(
            _item(
                "invoice",
                f"Sale invoice · {inv.invoice_number}",
                inv.sold_to.name if inv.sold_to else "Client",
                inv.invoice_date,
                _key(inv.invoice_date, inv.created_at, inv.id),
                _url("sh_main.sale_invoices"),
                amount=inv.total_amount,
                tone="amber",
            )
        )
    q = ShPaymentReceipt.query
    if bank_id:
        q = q.filter(ShPaymentReceipt.bank_id == bank_id)
    for r in q.order_by(ShPaymentReceipt.receipt_date.desc(), ShPaymentReceipt.id.desc()).limit(LIMIT).all():
        client = getattr(r, "client", None)
        items.append(
            _item(
                "receipt",
                f"Receipt · {r.receipt_number}",
                client.name if client is not None else "Client receipt",
                r.receipt_date,
                _key(r.receipt_date, r.created_at, r.id),
                _url("sh_main.payment_receipt"),
                amount=r.amount_received,
                tone="green",
            )
        )
    return items


def _home() -> list[dict]:
    items = []
    for e in (
        HomeLedgerEntry.query.order_by(HomeLedgerEntry.entry_date.desc(), HomeLedgerEntry.id.desc())
        .limit(LIMIT)
        .all()
    ):
        received = float(e.received or 0) > 0
        party = e.party.name if e.party else "Party"
        items.append(
            _item(
                "in" if received else "out",
                f"Received from {party}" if received else f"Given to {party}",
                (e.notes or "Home ledger entry")[:70],
                e.entry_date,
                _key(e.entry_date, e.created_at, e.id),
                _url("home_ledger.party_ledger", party_id=e.party_id),
                amount=float(e.received or 0) if received else float(e.given or 0),
                tone="green" if received else "rose",
            )
        )
    return items


def _bank() -> list[dict]:
    items = []
    for e in (
        BankLedgerEntry.query.order_by(BankLedgerEntry.entry_date.desc(), BankLedgerEntry.id.desc())
        .limit(LIMIT)
        .all()
    ):
        deposit = float(e.deposit or 0) > 0
        bank = e.bank.bank_name if e.bank else "Bank"
        if e.is_transfer:
            title = "Transfer in" if deposit else "Transfer out"
        else:
            label = dict(BankLedgerEntry.EXPENSE_CATEGORIES).get(e.expense_category or "", "")
            title = ("Deposit" if deposit else "Withdrawal") + (f" · {label}" if label and label != "General" else "")
            if e.expense_category in BankLedgerEntry.DASTI_CATEGORIES and e.dasti_by:
                title += f" ({e.dasti_by})"
        items.append(
            _item(
                "move" if e.is_transfer else ("in" if deposit else "out"),
                title,
                f"{bank}" + (f" · {e.notes[:60]}" if e.notes else ""),
                e.entry_date,
                _key(e.entry_date, e.created_at, e.id),
                _url("bank_ledger.bank_ledger", bank_id=e.bank_id),
                amount=float(e.deposit or 0) if deposit else float(e.withdrawal or 0),
                tone="ink" if e.is_transfer else ("green" if deposit else "rose"),
            )
        )
    return items


def _ready() -> list[dict]:
    from app.services.ready_material import fmt_kg

    items = []
    for it in ReadyItem.query.order_by(ReadyItem.created_at.desc(), ReadyItem.id.desc()).limit(LIMIT).all():
        items.append(
            _item(
                "box",
                it.stage.name if it.stage else "Ready material",
                f"{it.label} · {fmt_kg(it.kg)} kg",
                it.entry_date,
                _key(it.entry_date, it.created_at, it.id),
                _url("ready.dashboard"),
                tone="ink",
            )
        )
    return items


def _rana() -> list[dict]:
    from app.services.rana_account import fmt_kg, get_account

    account = get_account()
    items = []
    for p in (
        AccountPurchase.query.filter_by(account_id=account.id)
        .order_by(AccountPurchase.purchase_date.desc(), AccountPurchase.id.desc())
        .limit(LIMIT)
        .all()
    ):
        items.append(
            _item(
                "cart",
                "Purchase",
                " ".join(x for x in (p.item_name, p.size or "") if x) + f" · {fmt_kg(p.quantity_kg)} kg",
                p.purchase_date,
                _key(p.purchase_date, p.created_at, p.id),
                _url("rana.purchases", month=f"{p.purchase_date:%Y-%m}"),
                amount=p.total_amount,
                tone="amber",
            )
        )
    for pay in (
        AccountPayment.query.filter_by(account_id=account.id)
        .order_by(AccountPayment.payment_date.desc(), AccountPayment.id.desc())
        .limit(LIMIT)
        .all()
    ):
        detail = pay.method + (f" · {pay.paid_from}" if pay.paid_from else "") + (f" · {pay.reference}" if pay.reference else "")
        items.append(
            _item(
                "out",
                f"Payment to {account.name}",
                detail,
                pay.payment_date,
                _key(pay.payment_date, pay.created_at, pay.id),
                _url("rana.payments", month=f"{pay.payment_date:%Y-%m}"),
                amount=pay.amount,
                tone="green",
            )
        )
    return items


_SOURCES = {
    "ink": _ink,
    "materials": _materials,
    "glue": lambda: _product(GlueTransaction, "glue"),
    "chemicals": lambda: _product(ChemicalTransaction, "chemicals"),
    "jobs": _jobs,
    "sh_traders": _sh,
    "home_ledger": _home,
    "bank_ledger": _bank,
    "rana": _rana,
    "ready": _ready,
}


def latest_activity(module: str) -> list[dict]:
    source = _SOURCES.get(module)
    if source is None:
        return []
    try:
        return _newest(source())
    except Exception:  # noqa: BLE001 - a widget must never break a dashboard
        db.session.rollback()
        current_app.logger.exception("latest activity for %s failed", module)
        return []


# ---------------------------------------------------------------------------- compass


def _compass(left_label: str, right_label: str, left: float, right: float, caption: str) -> dict:
    """Needle points east (90°) when everything is on the right, west (−90°) when all left."""
    left = max(float(left or 0), 0.0)
    right = max(float(right or 0), 0.0)
    total = left + right
    if total <= 0.004:
        return {
            "left_label": left_label, "right_label": right_label, "left": left, "right": right,
            "angle": 0.0, "lean": "even", "share": 0, "readout": "NO MOVEMENT YET", "caption": caption,
            "empty": True,
        }
    share_right = right / total
    angle = round((share_right - 0.5) * 180, 1)
    if abs(share_right - 0.5) < 0.005:
        lean, share, readout = "even", 50, "EVEN · 50%"
    elif share_right > 0.5:
        lean, share = "right", round(share_right * 100)
        readout = f"{right_label.upper()} · {share}%"
    else:
        lean, share = "left", round((1 - share_right) * 100)
        readout = f"{left_label.upper()} · {share}%"
    return {
        "left_label": left_label, "right_label": right_label, "left": left, "right": right,
        "angle": angle, "lean": lean, "share": share, "readout": readout, "caption": caption,
        "empty": False,
    }


def compass_home(stats: dict) -> dict:
    return _compass(
        "Pay", "Receive", stats.get("total_to_pay", 0), stats.get("total_to_receive", 0),
        "Where the home ledger leans: money to receive (right) or to pay (left).",
    )


def _month_bounds(today: date) -> tuple[date, date]:
    import calendar

    return today.replace(day=1), today.replace(day=calendar.monthrange(today.year, today.month)[1])


def compass_bank(today: date) -> dict:
    first, last = _month_bounds(today)
    deposit, withdrawal = (
        db.session.query(
            func.coalesce(func.sum(BankLedgerEntry.deposit), 0.0),
            func.coalesce(func.sum(BankLedgerEntry.withdrawal), 0.0),
        )
        .filter(
            BankLedgerEntry.entry_date >= first,
            BankLedgerEntry.entry_date <= last,
            BankLedgerEntry.transfer_id.is_(None),  # moving money between own banks isn't in / out
        )
        .one()
    )
    return _compass(
        "Out", "In", withdrawal, deposit,
        f"{today:%B}: money in (right) against money out (left), all banks, transfers left out.",
    )


def compass_sh(today: date) -> dict:
    from app.services.sh_bank import get_current_sh_bank

    bank = get_current_sh_bank()
    first, last = _month_bounds(today)
    q = db.session.query(
        func.coalesce(func.sum(ShLedgerEntry.credit), 0.0),
        func.coalesce(func.sum(ShLedgerEntry.debit), 0.0),
    ).filter(ShLedgerEntry.entry_date >= first, ShLedgerEntry.entry_date <= last)
    if bank:
        q = q.filter(ShLedgerEntry.bank_id == bank.id)
    credit, debit = q.one()
    where = f" ({bank.name})" if bank is not None and getattr(bank, "name", None) else ""
    return _compass(
        "Out", "In", debit, credit,
        f"{today:%B} bank payments{where}: received (right) against paid out (left).",
    )


# ---------------------------------------------------------------------------- orbit

# (label, endpoint, icon, kwargs) — only endpoints that exist are offered.
_ORBIT = {
    "ink": [("Cans In", "inventory.cans_in", "in"), ("Cans Out", "inventory.cans_out", "out"),
            ("Add Ink", "inventory.inks_list", "plus"), ("Used Ink", "inventory.used_inks_stock", "drop")],
    "materials": [("Stock In", "materials.stock_in", "in"), ("Stock Left", "materials.stock_left", "out"),
                  ("In Hall", "materials.in_hall_stock", "box"), ("Hall purchase", "materials.hall_purchases", "cart")],
    "glue": [("Receive", "glue.receive_stock", "in"), ("Use", "glue.use_stock", "out"),
             ("Opening", "glue.opening_stock", "box")],
    "chemicals": [("Receive", "chemicals.receive_stock", "in"), ("Use", "chemicals.use_stock", "out"),
                  ("Opening", "chemicals.opening_stock", "box")],
    "sh_traders": [("Bank payment", "sh_main.payments", "money"), ("Sale invoice", "sh_main.sale_invoices", "invoice"),
                   ("Client ledger", "sh_main.client_ledger", "in"), ("Supplier ledger", "sh_main.supplier_ledger", "out"),
                   ("P/L record", "sh_main.profit_loss", "chart")],
    "home_ledger": [("Parties", "home_ledger.parties", "users"), ("Dashboard", "home_ledger.dashboard", "chart")],
    "bank_ledger": [("Daily Rokar", "bank_ledger.rokar", "money"), ("Transfer", "bank_ledger.transfers", "move"),
                    ("Banks", "bank_ledger.banks", "box"), ("Monthly Rokar", "bank_ledger.rokar_monthly", "chart")],
    "jobs": [("New job", "jobs.new_job", "plus"), ("Pending", "jobs.pending_jobs", "job"),
             ("To purchase", "jobs.purchase_list", "cart")],
    "rana": [("Purchase", "rana.purchases", "cart"), ("Payment", "rana.payments", "money"),
             ("Ledger", "rana.ledger", "invoice")],
    "ready": [("Add items", "ready.dashboard", "plus"), ("Stages", "ready.stages", "box"),
              ("PDF", "ready.pdf", "invoice")],
}


def orbit_actions(module: Optional[str]) -> list[dict]:
    actions = []
    for label, endpoint, icon in _ORBIT.get(module or "", []):
        href = _url(endpoint)
        if href:
            actions.append({"label": label, "href": href, "icon": icon})
    return actions[:5]
