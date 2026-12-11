"""Rana Enterprises — purchases through the account (base rate + 18%), the monthly KG limit
page and the purchases PDF."""

from __future__ import annotations

import json

from flask import flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.models import AccountPurchase, db
from app.routes.rana import rana_bp, require_edit_access
from app.services.inventory import log_audit
from app.services.rana_account import (
    fmt_kg,
    fmt_money,
    get_account,
    limit_status,
    month_label,
    month_usage_kg,
    over_limit_message,
    usage_by_month,
)
from app.services.rana_purchases import (
    create_purchases,
    describe,
    group_positions,
    item_names,
    list_purchases,
    monthly_summary,
    month_of,
    parse_purchase_form,
    parse_purchase_items,
    pkt_today,
    resolve_month,
    shift_month,
    totals,
    update_purchase,
)


def _saved_flash(purchase: AccountPurchase, verb: str) -> None:
    flash(
        f"Purchase {verb}: {purchase.item_name} — {fmt_kg(purchase.quantity_kg)} kg, "
        f"total ₨{fmt_money(purchase.total_amount)} (incl. {purchase.markup_label}).",
        "success",
    )
    warning = over_limit_message(purchase.account or get_account(), purchase.purchase_date)
    if warning:
        flash(warning + " Saved anyway.", "warning")


@rana_bp.route("/purchases", methods=["GET", "POST"])
@login_required
def purchases():
    account = get_account()

    if request.method == "POST":
        require_edit_access()
        try:
            shared, items = parse_purchase_items(request.form)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("rana.purchases", month=request.form.get("return_month") or None))
        saved = create_purchases(account, items, current_user.id)
        for number, purchase in enumerate(saved, start=1):
            detail = describe(purchase)
            if len(saved) > 1:
                detail += f" (item {number} of {len(saved)})"
            log_audit(current_user.id, "CREATE", "AccountPurchase", purchase.id, detail)
        db.session.commit()
        if len(saved) == 1:
            _saved_flash(saved[0], "saved")
        else:
            total_kg = sum(p.quantity_kg for p in saved)
            total = round(sum(p.total_amount for p in saved), 2)
            bill = f" (Bill {shared['bill_no']})" if shared["bill_no"] else ""
            flash(
                f"{len(saved)} items saved{bill}: {fmt_kg(total_kg)} kg, "
                f"total ₨{fmt_money(total)} (incl. {saved[0].markup_label}).",
                "success",
            )
            warning = over_limit_message(account, shared["purchase_date"])
            if warning:
                flash(warning + " Saved anyway.", "warning")
        return redirect(url_for("rana.purchases", month=month_of(saved[0])))

    today = pkt_today()
    month_value, selected = resolve_month(request.args.get("month"), today)
    if selected:
        rows = list_purchases(account, *selected)
        month_status = limit_status(account, totals(rows)["kg"])
        prev_month = "%04d-%02d" % shift_month(*selected, -1)
        next_month = "%04d-%02d" % shift_month(*selected, 1)
        heading = month_label(*selected)
    else:
        rows = list_purchases(account)
        month_status = None
        prev_month = next_month = None
        heading = "All months"

    this_month = limit_status(account, month_usage_kg(account, today.year, today.month))
    return render_template(
        "rana/purchases.html",
        account=account,
        purchases=rows,
        sums=totals(rows),
        month_value=month_value,
        selected=selected,
        heading=heading,
        month_status=month_status,
        prev_month=prev_month,
        next_month=next_month,
        today=today,
        this_month=this_month,
        this_month_label=month_label(today.year, today.month),
        usage_json=json.dumps(usage_by_month(account)),
        item_names=item_names(account),
        group_pos=group_positions(rows),
    )


@rana_bp.route("/purchases/<int:purchase_id>/edit", methods=["GET", "POST"])
@login_required
def edit_purchase(purchase_id):
    require_edit_access()
    purchase = AccountPurchase.query.get_or_404(purchase_id)
    account = purchase.account or get_account()

    if request.method == "POST":
        try:
            data = parse_purchase_form(request.form)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("rana.edit_purchase", purchase_id=purchase.id))
        before = describe(purchase)
        update_purchase(purchase, data)
        log_audit(current_user.id, "UPDATE", "AccountPurchase", purchase.id, f"{before} -> {describe(purchase)}")
        db.session.commit()
        _saved_flash(purchase, "updated")
        return redirect(url_for("rana.purchases", month=month_of(purchase)))

    return render_template(
        "rana/edit_purchase.html",
        account=account,
        purchase=purchase,
        usage_json=json.dumps(usage_by_month(account, exclude_id=purchase.id)),
        item_names=item_names(account),
        back_month=month_of(purchase),
        group_pos=group_positions([purchase]).get(purchase.id),
    )


@rana_bp.route("/purchases/<int:purchase_id>/delete", methods=["POST"])
@login_required
def delete_purchase(purchase_id):
    require_edit_access()
    purchase = AccountPurchase.query.get_or_404(purchase_id)
    month = month_of(purchase)
    log_audit(current_user.id, "DELETE", "AccountPurchase", purchase.id, describe(purchase))
    db.session.delete(purchase)
    db.session.commit()
    flash("Purchase deleted.", "success")
    return redirect(url_for("rana.purchases", month=month))


@rana_bp.route("/monthly-limit")
@login_required
def monthly():
    account = get_account()
    today = pkt_today()
    summary = monthly_summary(account, today)
    return render_template(
        "rana/monthly.html",
        account=account,
        months=summary["months"],
        years=summary["years"],
        today=today,
    )


@rana_bp.route("/purchases/pdf")
@login_required
def purchases_pdf():
    from app.services.rana_purchases_pdf import generate_purchases_pdf

    account = get_account()
    today = pkt_today()
    month_value, selected = resolve_month(request.args.get("month"), today)
    if selected:
        rows = list_purchases(account, *selected, newest_first=False)
        summary = None
    else:
        rows = list_purchases(account, newest_first=False)
        summary = monthly_summary(account, today)
    buffer = generate_purchases_pdf(account, rows, selected, summary)
    slug = month_value if selected else "all"
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"rana-purchases-{slug}.pdf",
    )
