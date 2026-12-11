"""Rana Enterprises dashboard and account settings."""

from flask import render_template
from flask_login import login_required

from app.routes.rana import rana_bp


@rana_bp.route("/")
@login_required
def dashboard():
    return render_template("rana/_placeholder.html", title="Rana Enterprises")


@rana_bp.route("/account", methods=["GET", "POST"])
@login_required
def account():
    return render_template("rana/_placeholder.html", title="Account Settings")
