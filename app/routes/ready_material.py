"""Ready Material module (url prefix /ready-material).

The list of material ready at each stage (Print, 2 Layer, Ready Maal, After Slitting …) with
its KG; add items one by one, several at once or by pasting a list; move an item to the next
stage; PDF of the whole list or one stage. Logic lives in app/services/ready_material.py.
"""

from __future__ import annotations

from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.models import ReadyItem, ReadyStage, db
from app.services.inventory import log_audit
from app.services.print_jobs import pkt_today
from app.services import ready_material as rm

ready_bp = Blueprint("ready", __name__, url_prefix="/ready-material")


def require_edit_access():
    if not current_user.can_edit():
        abort(403)


def parse_date(value: str):
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Pick a valid date.") from None


def _local_next(default: str) -> str:
    target = (request.form.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


@ready_bp.app_template_filter("rkg")
def _rkg_filter(value):
    return rm.fmt_kg(value)


def _render_dashboard(posted=None, open_tab=None):
    groups = rm.stage_groups()
    stages = [g["stage"] for g in groups]
    next_stage = {stages[i].id: stages[i + 1] for i in range(len(stages) - 1)}
    return render_template(
        "ready/dashboard.html",
        groups=groups,
        totals=rm.grand_totals(groups),
        stages=stages,
        next_stage=next_stage,
        today=pkt_today(),
        posted=posted or {},
        open_tab=open_tab or "lines",
    )


@ready_bp.route("/", methods=["GET", "POST"])
@login_required
def dashboard():
    if request.method == "GET":
        return _render_dashboard()

    require_edit_access()
    action = request.form.get("action")
    try:
        entry_date = parse_date(request.form.get("entry_date"))
        if action == "paste":
            default = db.session.get(ReadyStage, request.form.get("stage_id", type=int) or 0)
            rows = rm.parse_list_text(request.form.get("list_text", ""), default.name if default else None)
            created, made = rm.add_pasted(rows, entry_date, current_user.id)
            stage_count = len({row["stage"].lower() for row in rows})
            summary = (
                f"Added {len(created)} item{'s' if len(created) != 1 else ''} "
                f"({rm.fmt_kg(sum(r['kg'] for r in rows))} kg) to {stage_count} stage{'s' if stage_count != 1 else ''}"
            )
            if made:
                summary += " · new stage" + ("s" if len(made) > 1 else "") + ": " + ", ".join(made)
        else:
            stage = db.session.get(ReadyStage, request.form.get("stage_id", type=int) or 0)
            if stage is None:
                raise ValueError("Pick a stage.")
            lines = rm.parse_lines(request.form)
            notes = " ".join((request.form.get("notes") or "").split())[:255]
            created = rm.add_items(stage, lines, entry_date, notes, current_user.id)
            summary = (
                f"Added {len(created)} item{'s' if len(created) != 1 else ''} "
                f"({rm.fmt_kg(sum(line['kg'] for line in lines))} kg) to {stage.name}"
            )
        log_audit(current_user.id, "CREATE", "ReadyItem", created[0].id if created else None, summary)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        # Show the form again with what was typed, so nothing has to be written twice.
        posted = {
            "stage_id": request.form.get("stage_id", type=int),
            "entry_date": request.form.get("entry_date"),
            "notes": request.form.get("notes", ""),
            "list_text": request.form.get("list_text", ""),
            "lines": list(zip(request.form.getlist("item_name"), request.form.getlist("item_kg"))),
        }
        return _render_dashboard(posted, "paste" if action == "paste" else "lines")
    flash(summary + ".", "success")
    return redirect(url_for("ready.dashboard"))


@ready_bp.route("/item/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(item_id):
    item = db.session.get(ReadyItem, item_id) or abort(404)
    if request.method == "POST":
        require_edit_access()
        try:
            before = f"{item.label} {rm.fmt_kg(item.kg)} kg at {item.stage.name}"
            rm.update_item(item, request.form, parse_date)
            db.session.flush()
            log_audit(
                current_user.id, "UPDATE", "ReadyItem", item.id,
                f"{before} -> {item.label} {rm.fmt_kg(item.kg)} kg at {db.session.get(ReadyStage, item.stage_id).name}",
            )
            db.session.commit()
            flash(f"Saved {item.label}.", "success")
            return redirect(url_for("ready.dashboard") + f"#stage-{item.stage_id}")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            item = db.session.get(ReadyItem, item_id)
    return render_template("ready/edit_item.html", item=item, stages=rm.all_stages())


@ready_bp.route("/item/<int:item_id>/move", methods=["POST"])
@login_required
def move_item(item_id):
    require_edit_access()
    item = db.session.get(ReadyItem, item_id) or abort(404)
    stage = db.session.get(ReadyStage, request.form.get("stage_id", type=int) or 0)
    if stage is None:
        flash("Pick a stage to move it to.", "danger")
        return redirect(url_for("ready.dashboard"))
    old = item.stage.name
    rm.move_item(item, stage)
    log_audit(current_user.id, "UPDATE", "ReadyItem", item.id, f"Moved {item.label} {rm.fmt_kg(item.kg)} kg from {old} to {stage.name}")
    db.session.commit()
    flash(f"Moved {item.label} ({rm.fmt_kg(item.kg)} kg) from {old} to {stage.name}.", "success")
    return redirect(_local_next(url_for("ready.dashboard") + f"#stage-{stage.id}"))


@ready_bp.route("/item/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(item_id):
    require_edit_access()
    item = db.session.get(ReadyItem, item_id) or abort(404)
    text = f"{item.label} ({rm.fmt_kg(item.kg)} kg) from {item.stage.name}"
    stage_id = item.stage_id
    log_audit(current_user.id, "DELETE", "ReadyItem", item.id, f"Deleted {text}")
    db.session.delete(item)
    db.session.commit()
    flash(f"Deleted {text}.", "success")
    return redirect(_local_next(url_for("ready.dashboard") + f"#stage-{stage_id}"))


@ready_bp.route("/stages", methods=["GET", "POST"])
@login_required
def stages():
    if request.method == "POST":
        require_edit_access()
        action = request.form.get("action")
        stage = db.session.get(ReadyStage, request.form.get("stage_id", type=int) or 0)
        try:
            if action == "add":
                stage = rm.add_stage(request.form.get("name"))
                message = f'Added the stage "{stage.name}".'
            elif stage is None:
                raise ValueError("That stage no longer exists.")
            elif action == "rename":
                old = stage.name
                rm.rename_stage(stage, request.form.get("name"))
                message = f'Renamed "{old}" to "{stage.name}".'
            elif action in ("up", "down"):
                rm.move_stage(stage, action)
                message = f'Moved "{stage.name}" {action}.'
            elif action == "delete":
                name = stage.name
                rm.delete_stage(stage)
                message = f'Deleted the stage "{name}".'
            else:
                raise ValueError("Unknown action.")
            log_audit(current_user.id, "UPDATE", "ReadyStage", stage.id if stage else None, message)
            db.session.commit()
            flash(message, "success")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("ready.stages"))
    groups = rm.stage_groups()
    return render_template("ready/stages.html", groups=groups, totals=rm.grand_totals(groups))


@ready_bp.route("/pdf")
@login_required
def pdf():
    from app.services.ready_material_pdf import build_ready_material_pdf

    stage_id = request.args.get("stage", type=int)
    stage = db.session.get(ReadyStage, stage_id) if stage_id else None
    if stage_id and stage is None:
        abort(404)
    groups = rm.stage_groups(stage.id if stage else None, include_empty=bool(stage))
    today = pkt_today()
    buffer = build_ready_material_pdf(groups, rm.grand_totals(groups), today, stage.name if stage else None)
    slug = "".join(ch if ch.isalnum() else "_" for ch in stage.name).strip("_") if stage else ""
    name = f"Ready_Material{'_' + slug if slug else ''}_{today:%d-%m-%Y}.pdf"
    return send_file(buffer, mimetype="application/pdf", as_attachment=False, download_name=name)
