"""Payments to the account and the account ledger (statement). (placeholder)"""

from flask import render_template
from flask_login import login_required

from app.routes.rana import rana_bp


@rana_bp.route("/payments", methods=["GET", "POST"])
@login_required
def payments():
    return render_template("rana/_placeholder.html", title="Payments")


@rana_bp.route("/ledger")
@login_required
def ledger():
    return render_template("rana/_placeholder.html", title="Account Ledger")


@rana_bp.route("/ledger/pdf")
@login_required
def ledger_pdf():
    return render_template("rana/_placeholder.html", title="Statement PDF")
