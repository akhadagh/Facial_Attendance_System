"""The audit log: who did what and when (FR14). Admins only, read-only."""

from datetime import date, datetime, timedelta

from flask import Blueprint, flash, render_template, request

from ..auth import role_required
from ..extensions import db
from ..models import AuditLog, Role, User

bp = Blueprint("audit_log", __name__, url_prefix="/admin/audit")
PAGE_SIZE = 100


@bp.get("/")
@role_required(Role.ADMIN)
def list_entries():
    action = request.args.get("action", "")
    user_id = request.args.get("user_id", type=int)
    page = max(request.args.get("page", 1, type=int), 1)
    query = db.select(AuditLog, User).outerjoin(User, AuditLog.user_id == User.id)
    if action:
        # Whole families too: "session" matches session.started, session.ended, ...
        query = query.where(db.or_(AuditLog.action == action, AuditLog.action.like(f"{action}.%")))
    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    for name, op in (("date_from", ">="), ("date_to", "<")):
        raw = request.args.get(name, "")
        if not raw:
            continue
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            flash("Dates must be valid dates.", "error")
            continue
        start = datetime.combine(day if op == ">=" else day + timedelta(days=1), datetime.min.time())
        query = query.where(AuditLog.created_at >= start if op == ">=" else AuditLog.created_at < start)
    total = db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page, pages)
    rows = db.session.execute(query.order_by(AuditLog.id.desc()).limit(PAGE_SIZE)
                              .offset((page - 1) * PAGE_SIZE)).all()
    actions = sorted(db.session.scalars(db.select(AuditLog.action).distinct()).all())
    families = sorted({a.split(".")[0] for a in actions})
    users = db.session.scalars(db.select(User).order_by(User.full_name)).all()
    return render_template("audit/list.html", rows=rows, total=total, page=page, pages=pages, action=action,
                           user_id=user_id, actions=actions, families=families, users=users,
                           date_from=request.args.get("date_from", ""), date_to=request.args.get("date_to", ""))
