"""Job Planning module: add jobs, check In Hall / Machine Hall material stock, track pending jobs."""

import uuid

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload, lazyload

from app import db
from app.models import PrintJob
from app.services import print_jobs as jobs_service
from app.services.inventory import log_audit

jobs_bp = Blueprint("jobs", __name__, url_prefix="/jobs")


def require_edit_access():
    if not current_user.can_edit():
        abort(403)


def _get_job_or_404(job_id: int, *, with_inks: bool = True, with_creator: bool = False) -> PrintJob:
    # Pages that never show a job's (legacy) ink lines skip loading them up front;
    # job.inks still loads on first use. Pages that show "Created by" read the user in the
    # same query.
    options = [] if with_inks else [lazyload(PrintJob.inks)]
    if with_creator:
        options.append(joinedload(PrintJob.created_by))
    job = db.session.get(PrintJob, job_id, options=options)
    if not job:
        abort(404)
    return job


def _form_context(job=None, values=None):
    material_catalog = jobs_service.build_material_catalog()
    return {
        "job": job,
        "values": values or jobs_service.job_form_values(job, material_catalog, {}),
        "material_groups": jobs_service.material_options(material_catalog),
        "material_slots": jobs_service.MATERIAL_SLOTS,
        "required_slots": jobs_service.REQUIRED_MATERIAL_SLOTS,
        "production_units": jobs_service.PRODUCTION_UNITS,
        "new_choice": jobs_service.NEW_CHOICE,
    }, material_catalog, None


def _wants_json() -> bool:
    """The job form saves with fetch() (so a dropped connection can be retried) and asks for JSON."""
    return request.headers.get("X-Job-Form") == "fetch"


def _done(url: str, ok: bool = True, error: str | None = None):
    if _wants_json():
        return jsonify({"ok": ok, "redirect": url, "error": error})
    return redirect(url)


def _job_summary(job: PrintJob) -> str:
    materials = ", ".join(line.material_name for line in job.materials)
    return f"{job.job_number} {job.job_name} | produce: {job.production_label or '-'} | materials: {materials}"


@jobs_bp.route("/")
@login_required
def dashboard():
    # Last few finished jobs for the "Completed" column of the job board (display only).
    recently_completed = (
        PrintJob.query.options(lazyload(PrintJob.inks))
        .filter(PrintJob.status == PrintJob.STATUS_COMPLETED)
        .order_by(db.func.coalesce(PrintJob.completed_at, PrintJob.created_at).desc(), PrintJob.id.desc())
        .limit(6)
        .all()
    )
    return render_template(
        "jobs/dashboard.html",
        stats=jobs_service.dashboard_stats(),
        recently_completed=recently_completed,
        to_pkt=jobs_service.to_pkt,
    )


@jobs_bp.route("/new", methods=["GET", "POST"])
@login_required
def new_job():
    context, material_catalog, ink_catalog = _form_context()

    if request.method == "POST":
        require_edit_access()
        token = request.form.get("form_token", "")
        existing = jobs_service.find_job_by_token(token)
        if existing:
            # Same form submitted again (e.g. the phone retried after a dropped connection).
            return _done(url_for("jobs.job_detail", job_id=existing.id))
        try:
            data = jobs_service.parse_job_form(request.form, material_catalog, ink_catalog)
            job = jobs_service.create_job(
                data, current_user.id, form_token=token, material_catalog=material_catalog
            )
            log_audit(current_user.id, "CREATE", "PrintJob", job.id, _job_summary(job))
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            if _wants_json():
                return _done(url_for("jobs.new_job"), ok=False, error=str(exc))
            flash(str(exc), "danger")
            return redirect(url_for("jobs.new_job"))

        check = jobs_service.evaluate_job(job)
        if check["ready"]:
            flash(f"{job.job_number} saved. All materials are in stock.", "success")
        else:
            flash(
                f"{job.job_number} saved, but {check['problem_count']} material(s) are short or not in stock.",
                "warning",
            )
        return _done(url_for("jobs.job_detail", job_id=job.id))

    context["form_token"] = uuid.uuid4().hex
    return render_template("jobs/job_form.html", **context)


@jobs_bp.route("/added")
@login_required
def jobs_list():
    status = request.args.get("status", "").strip()
    search = request.args.get("q", "").strip()
    jobs = jobs_service.list_jobs(status or None, search or None)
    return render_template(
        "jobs/jobs_list.html",
        rows=jobs_service.evaluate_jobs(jobs),
        status=status,
        search=search,
        status_labels=PrintJob.STATUS_LABELS,
    )


@jobs_bp.route("/pending")
@login_required
def pending_jobs():
    rows = jobs_service.evaluate_jobs(jobs_service.list_open_jobs())
    return render_template(
        "jobs/pending_jobs.html",
        rows=rows,
        ready_count=sum(1 for row in rows if row["ready"]),
        short_count=sum(1 for row in rows if not row["ready"]),
    )


@jobs_bp.route("/<int:job_id>")
@login_required
def job_detail(job_id):
    job = _get_job_or_404(job_id, with_inks=False, with_creator=True)
    return render_template(
        "jobs/job_detail.html",
        check=jobs_service.evaluate_job(job),
        job=job,
        statuses=PrintJob.STATUS_LABELS,
        to_pkt=jobs_service.to_pkt,
    )


@jobs_bp.route("/<int:job_id>/edit", methods=["GET", "POST"])
@login_required
def edit_job(job_id):
    require_edit_access()
    job = _get_job_or_404(job_id)
    context, material_catalog, ink_catalog = _form_context(job)

    if request.method == "POST":
        try:
            data = jobs_service.parse_job_form(request.form, material_catalog, ink_catalog)
            jobs_service.update_job(job, data, material_catalog=material_catalog)
            log_audit(current_user.id, "UPDATE", "PrintJob", job.id, _job_summary(job))
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            if _wants_json():
                return _done(url_for("jobs.edit_job", job_id=job.id), ok=False, error=str(exc))
            flash(str(exc), "danger")
            return redirect(url_for("jobs.edit_job", job_id=job.id))
        flash(f"{job.job_number} updated.", "success")
        return _done(url_for("jobs.job_detail", job_id=job.id))

    return render_template("jobs/job_form.html", **context)


@jobs_bp.route("/<int:job_id>/status", methods=["POST"])
@login_required
def change_status(job_id):
    require_edit_access()
    job = _get_job_or_404(job_id, with_inks=False)
    status = request.form.get("status", "").strip()
    try:
        old_label = job.status_label
        jobs_service.set_job_status(job, status)
        log_audit(
            current_user.id,
            "UPDATE",
            "PrintJob",
            job.id,
            f"{job.job_number} status {old_label} -> {job.status_label}",
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    else:
        flash(f"{job.job_number} marked {job.status_label}.", "success")

    next_url = request.form.get("next", "")
    if next_url.startswith("/jobs"):
        return redirect(next_url)
    return redirect(url_for("jobs.job_detail", job_id=job.id))


@jobs_bp.route("/<int:job_id>/delete", methods=["POST"])
@login_required
def delete_job(job_id):
    require_edit_access()
    job = _get_job_or_404(job_id)
    summary = _job_summary(job)
    number = job.job_number
    db.session.delete(job)
    log_audit(current_user.id, "DELETE", "PrintJob", job_id, summary)
    db.session.commit()
    flash(f"{number} deleted.", "success")
    return redirect(url_for("jobs.jobs_list"))


@jobs_bp.route("/<int:job_id>/pdf")
@login_required
def job_pdf(job_id):
    from app.services.print_jobs_pdf import generate_job_card_pdf

    job = _get_job_or_404(job_id, with_inks=False, with_creator=True)
    buffer = generate_job_card_pdf(jobs_service.evaluate_job(job))
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"{job.job_number}_job_card.pdf",
    )


@jobs_bp.route("/pending/pdf")
@login_required
def pending_jobs_pdf():
    from app.services.print_jobs_pdf import generate_pending_jobs_pdf

    rows = jobs_service.evaluate_jobs(jobs_service.list_open_jobs())
    buffer = generate_pending_jobs_pdf(rows)
    stamp = jobs_service.pkt_today().strftime("%Y%m%d")
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"pending_jobs_{stamp}.pdf",
    )


@jobs_bp.route("/purchase")
@login_required
def purchase_list():
    return render_template("jobs/purchase_list.html", purchase=jobs_service.purchase_list_for_open_jobs())


@jobs_bp.route("/purchase/pdf")
@login_required
def purchase_list_pdf():
    from app.services.print_jobs_pdf import generate_purchase_list_pdf

    buffer = generate_purchase_list_pdf(jobs_service.purchase_list_for_open_jobs())
    stamp = jobs_service.pkt_today().strftime("%Y%m%d")
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"materials_to_purchase_{stamp}.pdf",
    )
