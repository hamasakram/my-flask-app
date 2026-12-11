"""Rana Enterprises module — payments to the account and the account ledger (statement).

Payments are recorded only here (owner's choice: they are NOT copied into the Bank Ledger
module). The ledger lists purchases (what we owe goes up) and payments (it goes down) with a
running balance that starts from the account's opening balance:

    balance = opening balance + Σ purchase totals (base + 18%) − Σ payments
    > 0 → still payable to the account, < 0 → paid in advance.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func

from app.models import AccountPayment, AccountPurchase, PurchaseAccount, db
from app.services.rana_account import fmt_kg, fmt_money

PKT = timezone(timedelta(hours=5))


def pkt_today() -> date:
    """Today in Pakistan (the server runs in UTC)."""
    return datetime.now(PKT).date()


# ---------------------------------------------------------------- payments


def parse_payment_form(form) -> dict:
    """Validate the payment form. Raises ValueError with a message for the user."""
    raw_date = (form.get("payment_date") or "").strip()
    try:
        payment_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Enter the payment date.") from None

    raw_amount = (form.get("amount") or "").strip().replace(",", "")
    try:
        amount = round(float(raw_amount), 2)
    except ValueError:
        raise ValueError("Enter the amount paid.") from None
    if amount <= 0:
        raise ValueError("The amount paid must be more than zero.")

    method = (form.get("method") or "").strip()
    if method not in AccountPayment.METHODS:
        raise ValueError("Choose how it was paid: " + ", ".join(AccountPayment.METHODS) + ".")

    return {
        "payment_date": payment_date,
        "amount": amount,
        "method": method,
        "paid_from": (form.get("paid_from") or "").strip()[:120] or None,
        "reference": (form.get("reference") or "").strip()[:80] or None,
        "notes": (form.get("notes") or "").strip() or None,
    }


def apply_payment_fields(payment: AccountPayment, data: dict) -> None:
    for key, value in data.items():
        setattr(payment, key, value)


def payments_query(account: PurchaseAccount, first: Optional[date] = None, last: Optional[date] = None):
    query = AccountPayment.query.filter(AccountPayment.account_id == account.id)
    if first:
        query = query.filter(AccountPayment.payment_date >= first)
    if last:
        query = query.filter(AccountPayment.payment_date <= last)
    return query.order_by(AccountPayment.payment_date.desc(), AccountPayment.id.desc())


def paid_from_suggestions(account: PurchaseAccount) -> list[str]:
    """Earlier "Paid from" names (most used first) for the form's datalist."""
    rows = (
        db.session.query(AccountPayment.paid_from, func.count(AccountPayment.id))
        .filter(AccountPayment.account_id == account.id, AccountPayment.paid_from.isnot(None))
        .group_by(AccountPayment.paid_from)
        .order_by(func.count(AccountPayment.id).desc(), AccountPayment.paid_from)
        .limit(30)
        .all()
    )
    return [name for name, _ in rows if name]


def payment_months(account: PurchaseAccount) -> list[str]:
    """'YYYY-MM' of every month that has a payment, newest first (for the month filter)."""
    dates = (
        db.session.query(AccountPayment.payment_date)
        .filter(AccountPayment.account_id == account.id)
        .all()
    )
    months = {f"{d.year:04d}-{d.month:02d}" for (d,) in dates}
    return sorted(months, reverse=True)


# ---------------------------------------------------------------- ledger


def purchase_details(purchase: AccountPurchase) -> dict:
    name = purchase.item_name + (f" — {purchase.size}" if purchase.size else "")
    line = (
        f"{fmt_kg(purchase.quantity_kg)} kg × {fmt_money(purchase.base_rate)} "
        f"+ {purchase.markup_label} = {fmt_money(purchase.rate_with_markup)}/kg"
    )
    extra = []
    if purchase.bill_no:
        extra.append(f"Bill {purchase.bill_no}")
    if purchase.notes:
        extra.append(purchase.notes)
    return {"title": name, "line": line, "extra": " · ".join(extra)}


def payment_details(payment: AccountPayment) -> dict:
    title = payment.method + (f" — {payment.paid_from}" if payment.paid_from else "")
    line = f"Ref {payment.reference}" if payment.reference else ""
    return {"title": title, "line": line, "extra": payment.notes or ""}


def ledger(
    account: PurchaseAccount,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> dict:
    """Statement rows with a running balance.

    Order: date, then purchases before payments on the same date, then id. With date_from,
    everything earlier (and the opening balance) is carried in one "Brought forward" row.
    """
    purchases = AccountPurchase.query.filter(AccountPurchase.account_id == account.id)
    payments = AccountPayment.query.filter(AccountPayment.account_id == account.id)
    if date_to:
        purchases = purchases.filter(AccountPurchase.purchase_date <= date_to)
        payments = payments.filter(AccountPayment.payment_date <= date_to)

    events = [(p.purchase_date, 0, p.id, p) for p in purchases.all()]
    events += [(p.payment_date, 1, p.id, p) for p in payments.all()]
    events.sort(key=lambda e: (e[0], e[1], e[2]))

    opening = round(float(account.opening_balance or 0), 2)
    balance = opening
    carried_debit = carried_credit = 0.0
    rows = []
    for when, kind, _, record in events:
        debit = float(record.total_amount) if kind == 0 else 0.0
        credit = float(record.amount) if kind == 1 else 0.0
        if date_from and when < date_from:
            balance = round(balance + debit - credit, 2)
            carried_debit += debit
            carried_credit += credit
            continue
        balance = round(balance + debit - credit, 2)
        rows.append(
            {
                "date": when,
                "kind": "purchase" if kind == 0 else "payment",
                "record": record,
                "details": purchase_details(record) if kind == 0 else payment_details(record),
                "kg": float(record.quantity_kg) if kind == 0 else 0.0,
                "debit": round(debit, 2),
                "credit": round(credit, 2),
                "balance": balance,
            }
        )

    if date_from:
        start = {
            "label": "Brought forward",
            "date": date_from - timedelta(days=1),
            "balance": round(opening + carried_debit - carried_credit, 2),
            "note": (
                f"Opening {fmt_money(opening)} + purchases {fmt_money(carried_debit)} "
                f"− payments {fmt_money(carried_credit)} before {date_from.strftime('%d-%m-%Y')}"
            ),
        }
    elif opening or account.opening_date:
        start = {
            "label": "Opening balance",
            "date": account.opening_date,
            "balance": opening,
            "note": "Owed to the account before records started here",
        }
    else:
        start = None

    total_debit = round(sum(r["debit"] for r in rows), 2)
    total_credit = round(sum(r["credit"] for r in rows), 2)
    start_balance = start["balance"] if start else 0.0
    return {
        "start": start,
        "rows": rows,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "total_kg": round(sum(r["kg"] for r in rows), 3),
        "purchase_count": sum(1 for r in rows if r["kind"] == "purchase"),
        "payment_count": sum(1 for r in rows if r["kind"] == "payment"),
        "opening": start_balance,
        "closing": round(start_balance + total_debit - total_credit, 2),
    }


def balance_text(balance: float) -> str:
    """'Rs 12,000.00 payable' / 'Rs 500.00 advance' / 'Settled'."""
    if balance > 0.004:
        return f"{fmt_money(balance)} payable"
    if balance < -0.004:
        return f"{fmt_money(-balance)} advance"
    return "Settled"


def parse_iso_date(value: Optional[str]) -> Optional[date]:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
