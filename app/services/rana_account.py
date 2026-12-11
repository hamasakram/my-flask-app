"""Rana Enterprises module — the account, the base-rate + 18% maths, the monthly KG limit
and the money owed. Shared by every page of the module (dashboard, purchases, payments,
ledger, PDFs).

Rules (from the owner):
* every purchase through the account costs base rate × 1.18 (base + 18%);
* at most 4,000 kg (4 tons) may be bought in one calendar month — going over is allowed
  but warned about;
* payments are recorded here only (they are not copied into the Bank Ledger module).
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Optional

from sqlalchemy import func

from app.models import AccountPayment, AccountPurchase, PurchaseAccount, db

DEFAULT_ACCOUNT_NAME = "Rana Enterprises"
DEFAULT_MARKUP_PERCENT = 18.0
DEFAULT_MONTHLY_LIMIT_KG = 4000.0
SESSION_ACCOUNT_KEY = "rana_account_id"


# ---------------------------------------------------------------- account


def ensure_default_account() -> PurchaseAccount:
    """Create the Rana Enterprises account the first time the app starts (boot step)."""
    account = PurchaseAccount.query.order_by(PurchaseAccount.id).first()
    if account is None:
        account = PurchaseAccount(
            name=DEFAULT_ACCOUNT_NAME,
            markup_percent=DEFAULT_MARKUP_PERCENT,
            monthly_limit_kg=DEFAULT_MONTHLY_LIMIT_KG,
            opening_balance=0.0,
        )
        db.session.add(account)
        db.session.commit()
    return account


def all_accounts() -> list[PurchaseAccount]:
    return PurchaseAccount.query.order_by(PurchaseAccount.id).all()


def get_account() -> PurchaseAccount:
    """The account the pages work on (the chosen one, else the first; created if missing)."""
    from flask import has_request_context, session

    account = None
    if has_request_context():
        chosen = session.get(SESSION_ACCOUNT_KEY)
        if chosen:
            account = db.session.get(PurchaseAccount, chosen)
    if account is None:
        account = PurchaseAccount.query.order_by(PurchaseAccount.id).first()
    if account is None:
        account = ensure_default_account()
    return account


# ---------------------------------------------------------------- maths


def purchase_amounts(quantity_kg: float, base_rate: float, markup_percent: float) -> dict:
    """KG × base rate, the markup on it, and the total owed (KG × base rate × 1.18).

    The total is worked from the unrounded product so it matches "base rate × 1.18 × kg"
    exactly; the markup is total − base so the three always add up.
    """
    kg = float(quantity_kg or 0)
    rate = float(base_rate or 0)
    pct = float(markup_percent or 0)
    base_amount = round(kg * rate, 2)
    total_amount = round(kg * rate * (1 + pct / 100), 2)
    return {
        "rate_with_markup": round(rate * (1 + pct / 100), 4),
        "base_amount": base_amount,
        "markup_amount": round(total_amount - base_amount, 2),
        "total_amount": total_amount,
    }


# ---------------------------------------------------------------- months + limit


def month_key(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def month_label(year: int, month: int) -> str:
    return date(year, month, 1).strftime("%B %Y")


def parse_month(value: Optional[str]) -> Optional[tuple[int, int]]:
    """'2026-12' -> (2026, 12); anything else -> None."""
    try:
        year_text, month_text = (value or "").strip().split("-")[:2]
        year, month = int(year_text), int(month_text)
    except (TypeError, ValueError):
        return None
    if 2000 <= year <= 2100 and 1 <= month <= 12:
        return year, month
    return None


def month_usage_kg(account: PurchaseAccount, year: int, month: int, exclude_id: Optional[int] = None) -> float:
    first, last = month_bounds(year, month)
    query = db.session.query(func.coalesce(func.sum(AccountPurchase.quantity_kg), 0.0)).filter(
        AccountPurchase.account_id == account.id,
        AccountPurchase.purchase_date >= first,
        AccountPurchase.purchase_date <= last,
    )
    if exclude_id:
        query = query.filter(AccountPurchase.id != exclude_id)
    return round(float(query.scalar() or 0), 3)


def usage_by_month(account: PurchaseAccount, exclude_id: Optional[int] = None) -> dict[str, float]:
    """{'2026-12': kg, …} for every month with purchases — one query (for the live form check)."""
    query = AccountPurchase.query.with_entities(
        AccountPurchase.purchase_date, AccountPurchase.quantity_kg
    ).filter(AccountPurchase.account_id == account.id)
    if exclude_id:
        query = query.filter(AccountPurchase.id != exclude_id)
    usage: dict[str, float] = {}
    for purchase_date, kg in query.all():
        key = month_key(purchase_date)
        usage[key] = round(usage.get(key, 0.0) + float(kg or 0), 3)
    return usage


def limit_status(account: PurchaseAccount, used_kg: float) -> dict:
    limit = float(account.monthly_limit_kg or 0)
    used = round(float(used_kg or 0), 3)
    remaining = round(limit - used, 3)
    return {
        "limit": limit,
        "used": used,
        "remaining": max(remaining, 0.0),
        "over": max(-remaining, 0.0),
        "is_over": remaining < 0,
        "is_full": limit > 0 and remaining <= 0,
        "percent": round(used / limit * 100, 1) if limit > 0 else 0.0,
    }


def over_limit_message(account: PurchaseAccount, purchase_date: date, exclude_id: Optional[int] = None) -> Optional[str]:
    """Warning text when the purchase's month is now above the limit (shown after saving)."""
    status = limit_status(
        account, month_usage_kg(account, purchase_date.year, purchase_date.month, exclude_id)
    )
    if not status["is_over"]:
        return None
    return (
        f"{month_label(purchase_date.year, purchase_date.month)} is now {fmt_kg(status['used'])} kg — "
        f"{fmt_kg(status['over'])} kg over the {fmt_kg(status['limit'])} kg monthly limit of {account.name}."
    )


# ---------------------------------------------------------------- money owed


def account_totals(account: PurchaseAccount, upto: Optional[date] = None) -> dict:
    """Purchases (with markup), payments and the balance still owed to the account."""
    purchases = db.session.query(
        func.count(AccountPurchase.id),
        func.coalesce(func.sum(AccountPurchase.quantity_kg), 0.0),
        func.coalesce(func.sum(AccountPurchase.base_amount), 0.0),
        func.coalesce(func.sum(AccountPurchase.markup_amount), 0.0),
        func.coalesce(func.sum(AccountPurchase.total_amount), 0.0),
    ).filter(AccountPurchase.account_id == account.id)
    payments = db.session.query(
        func.count(AccountPayment.id),
        func.coalesce(func.sum(AccountPayment.amount), 0.0),
    ).filter(AccountPayment.account_id == account.id)
    if upto:
        purchases = purchases.filter(AccountPurchase.purchase_date <= upto)
        payments = payments.filter(AccountPayment.payment_date <= upto)
    p_count, kg, base, markup, total = purchases.one()
    pay_count, paid = payments.one()
    opening = float(account.opening_balance or 0)
    balance = round(opening + float(total or 0) - float(paid or 0), 2)
    return {
        "opening": opening,
        "purchase_count": int(p_count or 0),
        "kg": round(float(kg or 0), 3),
        "base": round(float(base or 0), 2),
        "markup": round(float(markup or 0), 2),
        "purchased": round(float(total or 0), 2),
        "payment_count": int(pay_count or 0),
        "paid": round(float(paid or 0), 2),
        "balance": balance,  # > 0 = we still owe the account; < 0 = paid in advance
    }


def balance_label(balance: float) -> str:
    if balance > 0.004:
        return "Payable"
    if balance < -0.004:
        return "Advance paid"
    return "Settled"


# ---------------------------------------------------------------- formatting


def fmt_kg(value: float) -> str:
    """1,250.5 / 4,000 — KG without trailing zeros (up to 3 decimals)."""
    text = f"{float(value or 0):,.3f}".rstrip("0").rstrip(".")
    return text or "0"


def fmt_money(value: float) -> str:
    return f"{float(value or 0):,.2f}"
