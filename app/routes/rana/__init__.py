"""Rana Enterprises module (url prefix /rana).

One blueprint, split by area so each file stays small:
  dashboard.py — dashboard + account settings
  purchases.py — purchases (base rate + 18%), monthly 4-ton limit, purchases PDF
  payments.py  — payments (with optional proof), account ledger, statement PDF
Shared maths and totals live in app/services/rana_account.py.
"""

from __future__ import annotations

from datetime import datetime

from flask import Blueprint, abort
from flask_login import current_user

rana_bp = Blueprint("rana", __name__, url_prefix="/rana")


def require_edit_access():
    if not current_user.can_edit():
        abort(403)


def parse_date(value: str):
    return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()


@rana_bp.app_template_filter("kg")
def _kg_filter(value):
    from app.services.rana_account import fmt_kg

    return fmt_kg(value)


@rana_bp.app_template_filter("money")
def _money_filter(value):
    from app.services.rana_account import fmt_money

    return fmt_money(value)


# Routes register themselves on rana_bp when their modules are imported.
from app.routes.rana import dashboard, payments, purchases  # noqa: E402,F401
