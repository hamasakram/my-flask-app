"""Rana Enterprises dashboard and account settings."""

from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.models import PurchaseAccount, db
from app.routes.rana import parse_date, rana_bp, require_edit_access
from app.services.inventory import log_audit
from app.services.print_jobs import pkt_today
from app.services.rana_account import get_account
from app.services.rana_dashboard import dashboard_stats


@rana_bp.route("/")
@login_required
def dashboard():
    account = get_account()
    return render_template(
        "rana/dashboard.html",
        account=account,
        stats=dashboard_stats(account, pkt_today()),
    )


def _float_field(name: str, label: str, *, minimum=None, maximum=None, required=True) -> float:
    raw = (request.form.get(name) or "").strip().replace(",", "")
    if not raw:
        if required:
            raise ValueError(f"{label} is required.")
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{label} must be a number.") from None
    if minimum is not None and value < minimum:
        raise ValueError(f"{label} can't be less than {minimum:g}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{label} can't be more than {maximum:g}.")
    return value


@rana_bp.route("/account", methods=["GET", "POST"])
@login_required
def account():
    acct = get_account()
    if request.method == "POST":
        require_edit_access()
        try:
            name = (request.form.get("name") or "").strip()
            if not name:
                raise ValueError("Account name is required.")
            clash = PurchaseAccount.query.filter(
                db.func.lower(PurchaseAccount.name) == name.lower(), PurchaseAccount.id != acct.id
            ).first()
            if clash:
                raise ValueError(f"Another account is already called {name}.")
            markup = _float_field("markup_percent", "Markup %", minimum=0, maximum=100)
            limit = _float_field("monthly_limit_kg", "Monthly limit (KG)", minimum=1)
            opening = _float_field("opening_balance", "Opening balance", required=False)
            opening_date_raw = (request.form.get("opening_date") or "").strip()
            opening_date = parse_date(opening_date_raw) if opening_date_raw else None
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("rana.account"))

        changes = []
        for field, new_value in (
            ("name", name),
            ("markup_percent", markup),
            ("monthly_limit_kg", limit),
            ("opening_balance", opening),
            ("opening_date", opening_date),
        ):
            if getattr(acct, field) != new_value:
                changes.append(f"{field}: {getattr(acct, field)} -> {new_value}")
                setattr(acct, field, new_value)
        acct.notes = (request.form.get("notes") or "").strip() or None
        log_audit(
            current_user.id,
            "UPDATE",
            "PurchaseAccount",
            acct.id,
            "Rana account settings" + (": " + "; ".join(changes) if changes else ""),
        )
        db.session.commit()
        flash("Account settings saved.", "success")
        return redirect(url_for("rana.account"))

    return render_template("rana/account.html", account=acct)
