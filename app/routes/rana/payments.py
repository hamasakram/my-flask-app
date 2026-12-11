"""Rana Enterprises — payments to the account, the account ledger and the statement PDF."""

from __future__ import annotations

from pathlib import Path

from flask import current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.models import AccountPayment, db
from app.routes.rana import rana_bp, require_edit_access
from app.services.inventory import log_audit
from app.services.rana_account import (
    account_totals,
    balance_label,
    get_account,
    month_bounds,
    month_label,
    parse_month,
)
from app.services.rana_ledger import (
    apply_payment_fields,
    ledger as build_ledger,
    paid_from_suggestions,
    parse_iso_date,
    parse_payment_form,
    payment_months,
    payments_query,
    pkt_today,
)
from app.services.receipt_uploads import apply_receipt_file, prepare_receipt_upload, resolve_receipt_file

PROOF_DIR = Path("uploads") / "rana_payments"


def _attach_proof(payment: AccountPayment) -> None:
    """Store an uploaded proof file in the database (never on disk: Render wipes it)."""
    upload = request.files.get("proof")
    if upload and upload.filename:
        apply_receipt_file(payment, prepare_receipt_upload(upload, PROOF_DIR))


def _clear_proof(payment: AccountPayment) -> None:
    payment.screenshot_filename = None
    payment.screenshot_data = None
    payment.screenshot_mimetype = None


def _audit_text(payment: AccountPayment, account) -> str:
    return (
        f"{account.name} payment {payment.payment_date:%d-%m-%Y} Rs {payment.amount:,.2f} "
        f"({payment.method}{', ' + payment.paid_from if payment.paid_from else ''})"
    )


@rana_bp.route("/payments", methods=["GET", "POST"])
@login_required
def payments():
    account = get_account()

    if request.method == "POST":
        require_edit_access()
        try:
            data = parse_payment_form(request.form)
            payment = AccountPayment(account_id=account.id, created_by_id=current_user.id)
            apply_payment_fields(payment, data)
            _attach_proof(payment)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("rana.payments"))
        db.session.add(payment)
        db.session.flush()
        log_audit(current_user.id, "CREATE", "AccountPayment", payment.id, _audit_text(payment, account))
        db.session.commit()
        flash(f"Payment of ₨ {payment.amount:,.2f} saved.", "success")
        month = f"{payment.payment_date.year:04d}-{payment.payment_date.month:02d}"
        return redirect(url_for("rana.payments", month=month))

    today = pkt_today()
    raw_month = request.args.get("month")
    show_all = raw_month == "all"
    chosen = None if show_all else (parse_month(raw_month) or (today.year, today.month))
    if chosen:
        first, last = month_bounds(*chosen)
        rows = payments_query(account, first, last).all()
        period_label = month_label(*chosen)
        month_value = f"{chosen[0]:04d}-{chosen[1]:02d}"
    else:
        rows = payments_query(account).all()
        period_label = "All payments"
        month_value = "all"

    months = payment_months(account)
    current_key = f"{today.year:04d}-{today.month:02d}"
    if current_key not in months:
        months.insert(0, current_key)
    if month_value != "all" and month_value not in months:
        months.append(month_value)
        months.sort(reverse=True)

    totals = account_totals(account)
    return render_template(
        "rana/payments.html",
        account=account,
        payments=rows,
        period_label=period_label,
        month_value=month_value,
        month_options=[(m, month_label(*parse_month(m))) for m in months],
        period_total=round(sum(p.amount for p in rows), 2),
        totals=totals,
        balance_label=balance_label(totals["balance"]),
        methods=AccountPayment.METHODS,
        paid_from_options=paid_from_suggestions(account),
        today=today,
    )


@rana_bp.route("/payments/<int:payment_id>/edit", methods=["GET", "POST"])
@login_required
def edit_payment(payment_id):
    require_edit_access()
    payment = AccountPayment.query.get_or_404(payment_id)
    account = payment.account

    if request.method == "POST":
        try:
            data = parse_payment_form(request.form)
            apply_payment_fields(payment, data)
            if request.form.get("remove_proof"):
                _clear_proof(payment)
            _attach_proof(payment)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("rana.edit_payment", payment_id=payment_id))
        log_audit(current_user.id, "UPDATE", "AccountPayment", payment.id, _audit_text(payment, account))
        db.session.commit()
        flash("Payment updated.", "success")
        month = f"{payment.payment_date.year:04d}-{payment.payment_date.month:02d}"
        return redirect(url_for("rana.payments", month=month))

    return render_template(
        "rana/edit_payment.html",
        account=account,
        payment=payment,
        methods=AccountPayment.METHODS,
        paid_from_options=paid_from_suggestions(account),
    )


@rana_bp.route("/payments/<int:payment_id>/delete", methods=["POST"])
@login_required
def delete_payment(payment_id):
    require_edit_access()
    payment = AccountPayment.query.get_or_404(payment_id)
    text = _audit_text(payment, payment.account)
    month = f"{payment.payment_date.year:04d}-{payment.payment_date.month:02d}"
    log_audit(current_user.id, "DELETE", "AccountPayment", payment.id, text)
    db.session.delete(payment)
    db.session.commit()
    flash("Payment deleted.", "success")
    return redirect(url_for("rana.payments", month=month))


@rana_bp.route("/payments/<int:payment_id>/file")
@login_required
def payment_file(payment_id):
    payment = AccountPayment.query.get_or_404(payment_id)
    return resolve_receipt_file(payment)


def _ledger_period():
    date_from = parse_iso_date(request.args.get("from"))
    date_to = parse_iso_date(request.args.get("to"))
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    return date_from, date_to


@rana_bp.route("/ledger")
@login_required
def ledger():
    account = get_account()
    date_from, date_to = _ledger_period()
    data = build_ledger(account, date_from, date_to)
    return render_template(
        "rana/ledger.html",
        account=account,
        ledger=data,
        date_from=date_from,
        date_to=date_to,
        closing_label=balance_label(data["closing"]),
        today=pkt_today(),
        # the purchases page (other file) may or may not offer an edit page
        purchase_edit="rana.edit_purchase" in current_app.view_functions,
    )


@rana_bp.route("/ledger/pdf")
@login_required
def ledger_pdf():
    from app.services.rana_statement_pdf import generate_statement_pdf

    account = get_account()
    date_from, date_to = _ledger_period()
    buffer = generate_statement_pdf(account, date_from, date_to)
    start = date_from.strftime("%Y-%m-%d") if date_from else "start"
    end = (date_to or pkt_today()).strftime("%Y-%m-%d")
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"rana-statement-{start}-{end}.pdf",
    )
