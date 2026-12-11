"""Figures for the Rana Enterprises dashboard (read-only)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func

from app.models import AccountPayment, AccountPurchase, PurchaseAccount, db
from app.services.rana_account import (
    account_totals,
    balance_label,
    limit_status,
    month_bounds,
    month_key,
    month_label,
    usage_by_month,
)


def _months_back(today: date, count: int) -> list[tuple[int, int]]:
    year, month = today.year, today.month
    months = []
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(months))


def gauge_geometry(percent: float) -> dict:
    """Needle end point for the half-circle gauge (0% = left, 100% = right; capped at 100% —
    an over-limit month shows an OVER stamp instead of a needle past the dial)."""
    import math

    shown = max(0.0, min(float(percent or 0), 100.0))
    angle = math.pi * (1 - shown / 100.0)
    cx, cy, r = 120.0, 120.0, 78.0

    def point(pct: float, radius: float) -> tuple[float, float]:
        a = math.pi * (1 - pct / 100.0)
        return round(cx + radius * math.cos(a), 2), round(cy - radius * math.sin(a), 2)

    def arc(start: float, end: float) -> str:
        x1, y1 = point(start, r)
        x2, y2 = point(end, r)
        return f"M{x1} {y1} A{r:g} {r:g} 0 0 1 {x2} {y2}"

    ticks = []
    for step in range(0, 101, 5):
        major = step % 25 == 0
        x1, y1 = point(step, r - 13)
        x2, y2 = point(step, r - (25 if major else 19))
        tick = {"x1": x1, "y1": y1, "x2": x2, "y2": y2, "major": major}
        if major:
            tick["lx"], tick["ly"] = point(step, r - 37)
            tick["pct"] = step
        ticks.append(tick)
    return {
        "x": round(cx + (r - 14) * math.cos(angle), 2),
        "y": round(cy - (r - 14) * math.sin(angle), 2),
        "shown": shown,
        "zones": {"ok": arc(0, 70), "warn": arc(70, 90), "full": arc(90, 100)},
        "track": arc(0, 100),
        "fill": arc(0, shown) if shown > 0.5 else "",
        "ticks": ticks,
    }


def dashboard_stats(account: PurchaseAccount, today: date) -> dict:
    first, last = month_bounds(today.year, today.month)
    usage = usage_by_month(account)
    this_key = month_key(today)
    status = limit_status(account, usage.get(this_key, 0.0))

    month_row = (
        db.session.query(
            func.count(AccountPurchase.id),
            func.coalesce(func.sum(AccountPurchase.base_amount), 0.0),
            func.coalesce(func.sum(AccountPurchase.markup_amount), 0.0),
            func.coalesce(func.sum(AccountPurchase.total_amount), 0.0),
        )
        .filter(
            AccountPurchase.account_id == account.id,
            AccountPurchase.purchase_date >= first,
            AccountPurchase.purchase_date <= last,
        )
        .one()
    )
    month_paid = (
        db.session.query(func.coalesce(func.sum(AccountPayment.amount), 0.0))
        .filter(
            AccountPayment.account_id == account.id,
            AccountPayment.payment_date >= first,
            AccountPayment.payment_date <= last,
        )
        .scalar()
    )

    history = []
    for year, month in _months_back(today, 6):
        used = usage.get(f"{year:04d}-{month:02d}", 0.0)
        item = limit_status(account, used)
        item.update(
            {
                "key": f"{year:04d}-{month:02d}",
                "label": date(year, month, 1).strftime("%b"),
                "long_label": month_label(year, month),
                "is_current": (year, month) == (today.year, today.month),
                "bar": min(item["percent"], 125.0),
            }
        )
        history.append(item)

    recent_purchases = (
        AccountPurchase.query.filter_by(account_id=account.id)
        .order_by(AccountPurchase.purchase_date.desc(), AccountPurchase.id.desc())
        .limit(6)
        .all()
    )
    recent_payments = (
        AccountPayment.query.filter_by(account_id=account.id)
        .order_by(AccountPayment.payment_date.desc(), AccountPayment.id.desc())
        .limit(6)
        .all()
    )
    totals = account_totals(account)

    return {
        "today": today,
        "month_label": month_label(today.year, today.month),
        "month_key": this_key,
        "limit": status,
        "gauge": gauge_geometry(status["percent"]),
        "days_left": (last - today).days,
        "month_purchase_count": int(month_row[0] or 0),
        "month_base": round(float(month_row[1] or 0), 2),
        "month_markup": round(float(month_row[2] or 0), 2),
        "month_total": round(float(month_row[3] or 0), 2),
        "month_paid": round(float(month_paid or 0), 2),
        "history": history,
        "recent_purchases": recent_purchases,
        "recent_payments": recent_payments,
        "last_payment": recent_payments[0] if recent_payments else None,
        "totals": totals,
        "balance_label": balance_label(totals["balance"]),
    }
