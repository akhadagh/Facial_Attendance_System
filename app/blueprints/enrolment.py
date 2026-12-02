"""Face capture, stored face images, and model training pages (admin only)."""

import time

from flask import (Blueprint, Response, abort, current_app, flash, jsonify, redirect, render_template, request,
                   send_file, url_for)
from flask_login import current_user

from ..auth import role_required
from ..auth.forms import ConfirmForm
from ..extensions import db
from ..models import FaceSample, RecognitionModel, Role, SampleSplit, Student, audit
from ..services import ServiceError, calibration, enrolment, training
from .forms import ThresholdForm
from ..workers.camera_worker import get_worker

bp = Blueprint("enrolment", __name__)


def _student(student_id: int) -> Student:
    return db.session.get(Student, student_id) or abort(404)


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------- capture ----------

@bp.get("/students/<int:student_id>/capture")
@role_required(Role.ADMIN)
def capture_page(student_id: int):
    student = _student(student_id)
    blocked = None
    try:
        enrolment.check_can_capture(student)
    except ServiceError as exc:
        blocked = str(exc)
    return render_template("enrolment/capture.html", student=student, blocked=blocked, purposes=enrolment.PURPOSES,
                           target=current_app.config["ENROLMENT_IMAGES"], status=enrolment.capture_status(student.id),
                           form=ConfirmForm())


@bp.post("/students/<int:student_id>/capture")
@role_required(Role.ADMIN)
def start_capture(student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    student = _student(student_id)
    try:
        split = SampleSplit(request.form.get("purpose", "train"))
    except ValueError:
        abort(400)
    try:
        enrolment.start_capture(student, actor=current_user, split=split, ip=request.remote_addr)
    except ServiceError as exc:
        flash(str(exc), "error")
    return redirect(url_for("enrolment.capture_page", student_id=student.id))


@bp.post("/students/<int:student_id>/capture/stop")
@role_required(Role.ADMIN)
def stop_capture(student_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    enrolment.stop_capture(_student(student_id).id, actor=current_user, ip=request.remote_addr)
    return redirect(url_for("enrolment.capture_page", student_id=student_id))


@bp.get("/students/<int:student_id>/capture/status")
@role_required(Role.ADMIN)
def capture_status(student_id: int):
    return _no_store(jsonify(enrolment.capture_status(_student(student_id).id)))


@bp.get("/students/<int:student_id>/capture/stream")
@role_required(Role.ADMIN)
def capture_stream(student_id: int):
    """Live preview as a stream of JPEG pictures (MJPEG). Ends shortly after the capture stops."""
    _student(student_id)
    worker = get_worker(current_app)

    def frames():
        last_seq, idle_since = -1, None
        while True:
            seq, jpeg = worker.preview()
            if jpeg is not None and seq != last_seq:
                last_seq = seq
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            if worker.busy:
                idle_since = None
            else:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since > 2:
                    return
            time.sleep(0.05)

    return _no_store(Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame"))


# ---------- stored images ----------

@bp.get("/students/<int:student_id>/faces")
@role_required(Role.ADMIN)
def faces(student_id: int):
    student = _student(student_id)
    audit("faces.viewed", user_id=current_user.id, entity="student", entity_id=student.id,
          ip_address=request.remote_addr)
    db.session.commit()
    return _no_store(Response(render_template("enrolment/faces.html", student=student,
                                              samples=enrolment.samples_for(student), form=ConfirmForm())))


@bp.get("/students/<int:student_id>/faces/<int:sample_id>.png")
@role_required(Role.ADMIN)
def face_image(student_id: int, sample_id: int):
    sample = db.session.get(FaceSample, sample_id)
    if sample is None or sample.student_id != student_id:
        abort(404)
    path = enrolment.image_path(sample)
    if path is None:
        abort(404)
    return _no_store(send_file(path, mimetype="image/png", max_age=0))


@bp.post("/students/<int:student_id>/faces/<int:sample_id>/delete")
@role_required(Role.ADMIN)
def delete_face(student_id: int, sample_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    sample = db.session.get(FaceSample, sample_id)
    if sample is None or sample.student_id != student_id:
        abort(404)
    enrolment.delete_sample(sample, actor=current_user, ip=request.remote_addr)
    flash("Image deleted.", "success")
    return redirect(url_for("enrolment.faces", student_id=student_id))


# ---------- training ----------

@bp.get("/admin/model")
@role_required(Role.ADMIN)
def model_page():
    models = db.session.scalars(db.select(RecognitionModel).order_by(RecognitionModel.version.desc())).all()
    threshold, source = calibration.effective_threshold(training.active_model())
    return render_template("enrolment/model.html", plan=training.plan(), models=models,
                           file_exists=training.model_file_exists, form=ConfirmForm(),
                           threshold=threshold, threshold_source=source,
                           minimum=current_app.config["MIN_TRAINING_IMAGES"])


@bp.post("/admin/model/train")
@role_required(Role.ADMIN)
def train():
    if not ConfirmForm().validate_on_submit():
        abort(400)
    started = time.perf_counter()
    try:
        model = training.train_and_activate(actor=current_user, ip=request.remote_addr)
    except ServiceError as exc:
        flash(str(exc), "error")
    else:
        flash(f"Model version {model.version} trained on {model.student_count} students and "
              f"{model.sample_count} images in {time.perf_counter() - started:.1f} s, and is now active.", "success")
    return redirect(url_for("enrolment.model_page"))


@bp.post("/admin/model/<int:model_id>/activate")
@role_required(Role.ADMIN)
def activate(model_id: int):
    if not ConfirmForm().validate_on_submit():
        abort(400)
    model = db.session.get(RecognitionModel, model_id) or abort(404)
    try:
        training.activate(model, actor=current_user, ip=request.remote_addr)
        flash(f"Model version {model.version} is now active.", "success")
    except ServiceError as exc:
        flash(str(exc), "error")
    return redirect(url_for("enrolment.model_page"))


# ---------- threshold ----------

@bp.route("/admin/model/threshold", methods=["GET", "POST"])
@role_required(Role.ADMIN)
def threshold():
    """Show what each threshold would do on the Validation images, and save the chosen one."""
    model = training.active_model()
    try:
        result = calibration.calibrate(model)
    except ServiceError as exc:
        flash(str(exc), "error")
        return redirect(url_for("enrolment.model_page"))
    form = ThresholdForm()
    if form.validate_on_submit():
        try:
            calibration.save_threshold(model, float(form.threshold.data), actor=current_user, calibration=result,
                                       ip=request.remote_addr)
        except ServiceError as exc:
            flash(str(exc), "error")
        else:
            flash(f"Threshold {model.threshold:.1f} saved on model version {model.version}.", "success")
            return redirect(url_for("enrolment.model_page"))
    elif request.method == "GET" and result.suggestion is not None:
        form.threshold.data = round(result.suggestion.threshold, 1)
    elif request.method == "GET" and model.threshold is not None:
        form.threshold.data = round(model.threshold, 1)
    configured = current_app.config.get("RECOGNITION_THRESHOLD")
    return render_template("enrolment/threshold.html", result=result, form=form, model=model,
                           configured=configured, pct=_pct)


def _pct(value):
    return "n/a" if value is None else f"{value * 100:.1f}%"
