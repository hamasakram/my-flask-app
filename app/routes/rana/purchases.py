"""Purchases through the account (base rate + 18%) and the monthly KG limit. (placeholder)"""

from flask import render_template
from flask_login import login_required

from app.routes.rana import rana_bp


@rana_bp.route("/purchases", methods=["GET", "POST"])
@login_required
def purchases():
    return render_template("rana/_placeholder.html", title="Purchases")


@rana_bp.route("/monthly-limit")
@login_required
def monthly():
    return render_template("rana/_placeholder.html", title="Monthly Limit")


@rana_bp.route("/purchases/pdf")
@login_required
def purchases_pdf():
    return render_template("rana/_placeholder.html", title="Purchases PDF")
