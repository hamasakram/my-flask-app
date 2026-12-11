"""Rana Enterprises — purchases through the account (base rate + markup, e.g. 18%) and the
monthly KG limit. Shared maths (amounts, month usage, limit status) come from
app/services/rana_account.py; this file adds the form parsing, saving and the per-month
summaries used by the Purchases page, the Monthly Limit page and the purchases PDF.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from app.models import AccountPurchase, PurchaseAccount, db
from app.services.rana_account import (
    limit_status,
    month_bounds,
    month_key,
    month_label,
    parse_month,
    purchase_amounts,
)


def pkt_today() -> date:
    from app.services.print_jobs import pkt_today as _pkt_today

    return _pkt_today()


# ---------------------------------------------------------------- form


def _number(form, field: str, label: str) -> float:
    raw = (form.get(field) or "").strip().replace(",", "")
    if not raw:
        raise ValueError(f"Enter the {label}.")
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{label[:1].upper() + label[1:]} must be a number.") from None
    if value != value or value in (float("inf"), float("-inf")):  # NaN / inf
        raise ValueError(f"{label[:1].upper() + label[1:]} must be a number.")
    if value <= 0:
        raise ValueError(f"{label[:1].upper() + label[1:]} must be more than zero.")
    return value


def parse_purchase_form(form) -> dict:
    raw_date = (form.get("purchase_date") or "").strip()
    try:
        purchase_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Enter the purchase date.") from None
    item_name = (form.get("item_name") or "").strip()
    if not item_name:
        raise ValueError("Enter the item / material name.")
    return {
        "purchase_date": purchase_date,
        "item_name": item_name[:150],
        "size": (form.get("size") or "").strip()[:60] or None,
        "bill_no": (form.get("bill_no") or "").strip()[:60] or None,
        "quantity_kg": round(_number(form, "quantity_kg", "quantity (KG)"), 3),
        "base_rate": round(_number(form, "base_rate", "base rate per KG"), 4),
        "notes": (form.get("notes") or "").strip() or None,
    }


def _apply(purchase: AccountPurchase, data: dict) -> None:
    purchase.purchase_date = data["purchase_date"]
    purchase.item_name = data["item_name"]
    purchase.size = data["size"]
    purchase.bill_no = data["bill_no"]
    purchase.quantity_kg = data["quantity_kg"]
    purchase.base_rate = data["base_rate"]
    purchase.notes = data["notes"]
    amounts = purchase_amounts(purchase.quantity_kg, purchase.base_rate, purchase.markup_percent)
    purchase.base_amount = amounts["base_amount"]
    purchase.markup_amount = amounts["markup_amount"]
    purchase.total_amount = amounts["total_amount"]


def create_purchase(account: PurchaseAccount, data: dict, user_id: Optional[int]) -> AccountPurchase:
    """New purchase at the account's current markup (kept on the purchase from now on)."""
    purchase = AccountPurchase(
        account_id=account.id,
        markup_percent=float(account.markup_percent or 0),
        created_by_id=user_id,
    )
    _apply(purchase, data)
    db.session.add(purchase)
    db.session.flush()
    return purchase


def update_purchase(purchase: AccountPurchase, data: dict) -> None:
    """Edit keeps the markup the purchase was saved with and recomputes its amounts."""
    _apply(purchase, data)


def describe(purchase: AccountPurchase) -> str:
    from app.services.rana_account import fmt_kg, fmt_money

    return (
        f"Rana purchase {purchase.purchase_date:%d-%m-%Y}: {purchase.item_name}"
        f"{' ' + purchase.size if purchase.size else ''}, {fmt_kg(purchase.quantity_kg)} kg @ "
        f"{fmt_money(purchase.base_rate)} + {purchase.markup_label} = Rs {fmt_money(purchase.total_amount)}"
    )


# ---------------------------------------------------------------- lists + totals


def resolve_month(value: Optional[str], today: Optional[date] = None):
    """?month= → ('2026-12', (2026, 12)) / ('all', None); default = this month (PKT)."""
    if (value or "").strip().lower() == "all":
        return "all", None
    parsed = parse_month(value)
    if parsed is None:
        today = today or pkt_today()
        parsed = (today.year, today.month)
    return f"{parsed[0]:04d}-{parsed[1]:02d}", parsed


def shift_month(year: int, month: int, step: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + step
    return index // 12, index % 12 + 1


def list_purchases(account: PurchaseAccount, year: Optional[int] = None, month: Optional[int] = None,
                   newest_first: bool = True) -> list[AccountPurchase]:
    query = AccountPurchase.query.filter(AccountPurchase.account_id == account.id)
    if year and month:
        first, last = month_bounds(year, month)
        query = query.filter(AccountPurchase.purchase_date >= first, AccountPurchase.purchase_date <= last)
    if newest_first:
        query = query.order_by(AccountPurchase.purchase_date.desc(), AccountPurchase.id.desc())
    else:
        query = query.order_by(AccountPurchase.purchase_date, AccountPurchase.id)
    return query.all()


def totals(purchases: list[AccountPurchase]) -> dict:
    return {
        "count": len(purchases),
        "kg": round(sum(float(p.quantity_kg or 0) for p in purchases), 3),
        "base": round(sum(float(p.base_amount or 0) for p in purchases), 2),
        "markup": round(sum(float(p.markup_amount or 0) for p in purchases), 2),
        "total": round(sum(float(p.total_amount or 0) for p in purchases), 2),
    }


def monthly_summary(account: PurchaseAccount, today: Optional[date] = None) -> dict:
    """Every month that has purchases (newest first) plus the current month, with the limit
    status of each, and the totals per year."""
    today = today or pkt_today()
    rows: dict[str, dict] = {}

    def row_for(year: int, month: int) -> dict:
        key = f"{year:04d}-{month:02d}"
        if key not in rows:
            rows[key] = {
                "key": key, "year": year, "month": month, "label": month_label(year, month),
                "count": 0, "kg": 0.0, "base": 0.0, "markup": 0.0, "total": 0.0,
                "is_current": (year, month) == (today.year, today.month),
            }
        return rows[key]

    row_for(today.year, today.month)
    for purchase in AccountPurchase.query.filter(AccountPurchase.account_id == account.id).all():
        row = row_for(purchase.purchase_date.year, purchase.purchase_date.month)
        row["count"] += 1
        row["kg"] += float(purchase.quantity_kg or 0)
        row["base"] += float(purchase.base_amount or 0)
        row["markup"] += float(purchase.markup_amount or 0)
        row["total"] += float(purchase.total_amount or 0)

    ordered = sorted(rows.values(), key=lambda r: r["key"], reverse=True)
    years: dict[int, dict] = {}
    for row in ordered:
        for field in ("kg",):
            row[field] = round(row[field], 3)
        for field in ("base", "markup", "total"):
            row[field] = round(row[field], 2)
        row["status"] = limit_status(account, row["kg"])
        year = years.setdefault(row["year"], {"year": row["year"], "months": 0, "count": 0, "kg": 0.0,
                                               "base": 0.0, "markup": 0.0, "total": 0.0, "over_months": 0})
        if row["count"]:
            year["months"] += 1
        year["count"] += row["count"]
        year["kg"] = round(year["kg"] + row["kg"], 3)
        year["base"] = round(year["base"] + row["base"], 2)
        year["markup"] = round(year["markup"] + row["markup"], 2)
        year["total"] = round(year["total"] + row["total"], 2)
        if row["status"]["is_over"]:
            year["over_months"] += 1
    return {"months": ordered, "years": sorted(years.values(), key=lambda y: y["year"], reverse=True)}


def month_of(purchase: AccountPurchase) -> str:
    return month_key(purchase.purchase_date)


def item_names(account: PurchaseAccount) -> list[str]:
    """Item names used before (suggestions on the form)."""
    rows = (
        db.session.query(AccountPurchase.item_name)
        .filter(AccountPurchase.account_id == account.id)
        .distinct()
        .all()
    )
    return sorted({(name or "").strip() for (name,) in rows if (name or "").strip()}, key=str.casefold)
