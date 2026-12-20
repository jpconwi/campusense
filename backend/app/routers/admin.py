"""
routers/admin.py - the Admin Dashboard API (/api/admin/...).

Every route here needs the admin role. The role is checked on the server
from the database + ADMIN_EMAILS list, never from the browser. Anyone who is
not a signed-in admin gets a plain 404.
All numbers on the dashboard are real counts from the database.
"""

import csv
import io
import json
import shutil
import tempfile
from typing import Optional
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, select, text, update
from zoneinfo import ZoneInfo

from app import config
from app.database import engine, get_db
from app.models import (AIProviderSetting, AdminActivityLog, CampusDepartment, User, Feedback,
                        UserDailyActivity, UserPresence, Reservation, Concern, Report, Room)
from app.security import (CurrentUser, admin_required, csrf_protect, is_admin_email,
                          is_nemsu_email, super_admin_required)
from app.services import (announcement_service, campus_service, chart_service, common, concern_service,
                          photo_report_service, registration_help_service, report_service, reservation_service,
                          room_service, upload_service, user_service)
from app.services import gmail_notification_service
from app.services.common import ValidationError

# admin_required runs first so non-admins cannot even tell these URLs exist
router = APIRouter(prefix="/api/admin", tags=["admin"],
                   dependencies=[Depends(admin_required), Depends(csrf_protect)])

SECTIONS = {
    "concerns": {"title": "Student Concerns", "image": True, "pdf": True},
    "reports": {"title": "Campus Reports", "image": True, "pdf": True},
    "feedback": {"title": "Feedback", "image": False, "pdf": True},
    "reservations": {"title": "Reservations", "image": False, "pdf": False},
}


def _strings(body):
    """JSON values -> text, so the validators always receive strings."""
    return {str(k): ("" if v is None else ", ".join(str(item) for item in v)
                     if isinstance(v, list) else str(v)) for k, v in (body or {}).items()}


def _without_sentiment(rows):
    """Keep sentiment metadata out of the administrator interface payloads."""
    return [{k: v for k, v in row.items() if k not in ("sentiment", "sentiment_score")}
            for row in rows]


def _without_cost_estimates(rows):
    """Keep detailed repair estimates private while exposing the planning cost range."""
    safe_rows = []
    private_cost_fields = {"estimate_assumptions", "pricing_basis", "pricing_sources",
                           "estimated_staff", "estimated_days_min", "estimated_days_max",
                           "suggested_materials"}
    for row in rows:
        safe = dict(row)
        safe.pop("ai_analysis", None)
        if isinstance(safe.get("ai"), dict):
            safe["ai"] = {key: value for key, value in safe["ai"].items()
                          if key not in private_cost_fields}
        safe_rows.append(safe)
    return safe_rows


def _log_admin_action(db, actor_email, action, target_email, details):
    """Record an account decision so the super admin can see who acted."""
    db.add(AdminActivityLog(actor_email=actor_email, action=action, target_email=target_email,
                            details=details, created_at=common.now()))
    db.commit()


def _account_review_rows(db, is_super_admin=False):
    """Registration accounts (student/instructor) for the first-level check queue."""
    rows = []
    for r in user_service.list_users(db):
        if r.get("deleted_at") or r.get("registration_type") not in ("student", "instructor"):
            continue
        r.pop("google_id", None)
        r.pop("face_image_filename", None)
        r.pop("face_image_content_type", None)
        r.pop("face_scan_pdf_filename", None)
        r.pop("face_scan_pdf_content_type", None)
        if r.get("face_image_filename") and r.get("face_review_status") != "Verified":
            r["face_review_status"] = "Verified"
        r["is_nemsu"] = is_nemsu_email(r["email"])
        r["has_verification_document"] = bool(r.get("verification_filename") or r.get("verification_cor_filename"))
        r["has_cor_document"] = bool(r.get("verification_cor_filename"))
        r["has_id_back_document"] = bool(r.get("verification_id_back_filename"))
        r["has_id_front"] = bool(r.get("verification_filename")) and r.get("verification_document_kind") != "cor"
        r["has_cor"] = r["has_cor_document"] or (r["has_verification_document"] and r.get("verification_document_kind") == "cor")
        r["has_id_back"] = r["has_id_back_document"]
        r["approval_missing"] = user_service.account_approval_missing_values(
            approval_status=r.get("approval_status"), deleted_at=r.get("deleted_at"),
            review_status=r.get("review_status"), face_review_status=r.get("face_review_status"),
            student_id=r.get("student_id"), registration_type=r.get("registration_type"),
            has_verification_document=r["has_verification_document"],
            department=r.get("department"), is_super_admin=is_super_admin, is_nemsu=r["is_nemsu"])
        rows.append(r)
    return rows


# --------------------------------------------------------- AI provider chain
@router.get("/ai-status")
def ai_status(_me: CurrentUser = Depends(super_admin_required)):
    """Which AI providers are set up, in the order they are tried. Never shows keys."""
    from app.model import systemAi
    return {"providers": systemAi.chain_status()}


def _urgent_open(db):
    rows = [r for r in common.list_rows(db, "reports") if r["urgent"]
            and r["status"] in ("Pending", "Under Review", "In Progress")]
    return _without_sentiment([photo_report_service.for_admin(r) for r in rows])


# ------------------------------------------------------------- dashboard
@router.get("/dashboard")
def dashboard(me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    # Temporarily disabled: faculty availability no longer appears in dashboard totals.
    pending_accounts = sum(
        row["approval_status"] == "Pending"
        or (row["review_status"] == "Unreviewed" and row["is_nemsu"])
        for row in _account_review_rows(db))
    report_scope = db.query(Report)
    concern_scope = db.query(Concern)
    feedback_scope = db.query(Feedback)
    if me.role == "admin":
        owner = me.email.lower()
        report_scope = report_scope.filter(Report.workflow_review == "Accepted",
                                           Report.assigned_admin_email == owner)
        concern_scope = concern_scope.filter(Concern.workflow_review == "Accepted",
                                             Concern.assigned_admin_email == owner)
        feedback_scope = feedback_scope.filter(Feedback.feedback_scope == "campus")

    open_statuses = ("Pending", "Under Review", "In Progress")
    counts = {
        "concerns": concern_scope.count(),
        "pending_concerns": concern_scope.filter(Concern.status == "Pending").count(),
        "reports": report_scope.count(),
        "pending_reports": report_scope.filter(Report.status == "Pending").count(),
        "open_reports": report_scope.filter(Report.status.in_(open_statuses)).count(),
        "resolved_reports": report_scope.filter(Report.status == "Resolved").count(),
        "feedback": feedback_scope.count(),
        "urgent_reports": len([row for row in _urgent_open(db)
                                if me.role == "super_admin" or (
                                    row.get("workflow_review") == "Accepted"
                                    and (row.get("assigned_admin_email") or "").lower() == me.email.lower())]),
    }
    open_reports = report_scope.filter(Report.status.in_(open_statuses))
    open_concerns = concern_scope.filter(Concern.status.in_(open_statuses))
    workload = {
        "open_count": open_reports.count() + open_concerns.count(),
        "completed_count": report_scope.filter(Report.status == "Resolved").count()
        + concern_scope.filter(Concern.status == "Resolved").count(),
        "by_priority": {
            level: open_reports.filter(Report.priority == level).count()
            + open_concerns.filter(Concern.priority == level).count()
            for level in ("Urgent", "High", "Medium", "Low")
        },
    }

    def stat(label, value, href, tone, icon):
        return {"label": label, "value": value, "href": href, "tone": tone, "icon": icon}

    if me.role == "super_admin":
        stats = [
            ["Total Students", user_service.count_role(db, "student")],
            ["Total Instructors", user_service.count_role(db, "instructor")],
            ["Pending Concerns", common.count_rows(db, "concerns", "Pending")],
            ["Total Reports", common.count_rows(db, "reports") + common.count_rows(db, "concerns")],
            ["Pending Reports", common.count_rows(db, "reports", "Pending")],
            ["Urgent Photo Reports (open)", len(_urgent_open(db))],
            ["Resolved Reports", common.count_rows(db, "reports", "Resolved")],
            ["Total Feedback", common.count_rows(db, "feedback")],
            ["Total Reservations", common.count_rows(db, "reservations")],
            ["Pending Accounts", pending_accounts],
            ["Reports to Finish", workload["open_count"]],
            ["Completed Reports", workload["completed_count"]],
            ["Open Reports", counts["open_reports"]],
        ]
        stat_cards = [
            stat("Total Students", stats[0][1], "/admin/users?filter=student", "slate", "users"),
            stat("Total Instructors", stats[1][1], "/admin/users?filter=instructor", "slate", "users"),
            stat("Pending Concerns", stats[2][1], "/admin/reports?type=concern&status=Pending", "amber", "concern"),
            stat("Total Reports", stats[3][1], "/admin/reports", "teal", "report"),
            stat("Pending Reports", stats[4][1], "/admin/reports?status=Pending", "amber", "report"),
            stat("Urgent Photo Reports (open)", stats[5][1], "/admin/reports?urgent=1", "red", "alert"),
            stat("Resolved Reports", stats[6][1], "/admin/reports?status=Resolved", "green", "report"),
            stat("Total Feedback", stats[7][1], "/admin/feedback?scope=all", "violet", "feedback"),
            stat("Total Reservations", stats[8][1], "/admin/reservations", "green", "reserve"),
            stat("Pending Accounts", stats[9][1], "/admin/accounts?status=Pending", "amber", "users"),
            stat("Reports to Finish", stats[10][1], "/admin/reports?open_only=true", "amber", "report"),
            stat("Completed Reports", stats[11][1], "/admin/reports?status=Resolved", "green", "report"),
        ]
    else:
        stats = [
            ["Assigned Concerns", counts["concerns"]],
            ["Pending Concerns", counts["pending_concerns"]],
            ["Assigned Reports", counts["reports"]],
            ["Pending Reports", counts["pending_reports"]],
            ["Urgent Photo Reports (open)", counts["urgent_reports"]],
            ["Resolved Reports", counts["resolved_reports"]],
            ["Campus Feedback", counts["feedback"]],
            ["Total Reservations", common.count_rows(db, "reservations")],
            ["Pending Accounts", pending_accounts],
            ["Reports to Finish", workload["open_count"]],
            ["Completed Reports", workload["completed_count"]],
            ["Open Reports", counts["open_reports"]],
        ]
        stat_cards = [
            stat("Assigned Concerns", stats[0][1], "/admin/reports?type=concern", "blue", "concern"),
            stat("Pending Concerns", stats[1][1], "/admin/reports?type=concern&status=Pending", "amber", "concern"),
            stat("Assigned Reports", stats[2][1], "/admin/reports?type=problem", "teal", "report"),
            stat("Pending Reports", stats[3][1], "/admin/reports?type=problem&status=Pending", "amber", "report"),
            stat("Urgent Photo Reports (open)", stats[4][1], "/admin/reports?urgent=1", "red", "alert"),
            stat("Resolved Reports", stats[5][1], "/admin/reports?type=problem&status=Resolved", "green", "report"),
            stat("Campus Feedback", stats[6][1], "/admin/feedback?scope=campus", "violet", "feedback"),
            stat("Total Reservations", stats[7][1], "/admin/reservations", "green", "reserve"),
            stat("Pending Accounts", stats[8][1], "/admin/accounts?status=Pending", "amber", "users"),
            stat("Reports to Finish", stats[9][1], "/admin/reports?open_only=true", "amber", "report"),
            stat("Completed Reports", stats[10][1], "/admin/reports?status=Resolved", "green", "report"),
        ]
    recent_reports = common.list_rows(db, "reports", status="Pending")
    recent_concerns = common.list_rows(db, "concerns", status="Pending")
    urgent_reports = _urgent_open(db)
    if me.role == "admin":
        assigned = lambda row: row.get("workflow_review") == "Accepted" and \
            (row.get("assigned_admin_email") or "").lower() == me.email.lower()
        recent_reports = [row for row in recent_reports if assigned(row)]
        recent_concerns = [row for row in recent_concerns if assigned(row)]
        urgent_reports = _without_cost_estimates([row for row in urgent_reports if assigned(row)])
        recent_reports = _without_cost_estimates(recent_reports)
        recent_concerns = _without_cost_estimates(recent_concerns)
    recent_reports = recent_reports[:5]
    recent_concerns = recent_concerns[:5]
    urgent_reports = urgent_reports[:5]
    return {
        "stats": stats,
        "stat_cards": stat_cards,
        "charts": chart_service.dashboard_charts(db),
        "recent_concerns": _without_sentiment(recent_concerns),
        "recent_reports": _without_sentiment(recent_reports),
        "urgent_reports": urgent_reports,
        "workload": workload,
    }


@router.get("/dashboard/records-export")
def dashboard_records_export(kind: str = Query(...), period: str = Query(...), file_format: str = Query("pdf"),
                              me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    """Download recent concerns or reports as PDF or Excel for the selected time window."""
    if kind not in ("concerns", "reports", "all") or period not in ("day", "week", "month", "all") \
            or file_format not in ("pdf", "xlsx"):
        raise HTTPException(status_code=400, detail="Choose concerns or reports, a valid time window, and PDF or Excel.")
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    days = {"day": 1, "week": 7, "month": 30}.get(period)
    start_date = today - timedelta(days=days - 1) if days else None
    models = ([ ("Concern", Concern, Concern.concern_date), ("Report", Report, Report.report_date)]
              if kind == "all" else
              [("Concern", Concern, Concern.concern_date)] if kind == "concerns" else
              [("Report", Report, Report.report_date)])
    records = []
    for record_kind, model, date_field in models:
        query = db.query(model)
        if start_date:
            query = query.filter(date_field >= start_date, date_field <= today)
        if me.role == "admin":
            query = query.filter(model.workflow_review == "Accepted",
                                 model.assigned_admin_email == me.email.lower())
        records.extend((record_kind, record, getattr(record, "concern_date", None)
                        or getattr(record, "report_date", None)) for record in query.all())
    records.sort(key=lambda item: (item[2], item[1].id), reverse=True)

    headers = ["Record kind", "ID", "Date", "Type", "Reporter", "Reporter email", "Location", "Area", "Room",
               "Description", "Status", "Priority", "Assigned admin"]
    rows = [headers]
    for record_kind, row, record_date in records:
        rows.append([record_kind, row.id, record_date,
                     getattr(row, "concern_type", None) or getattr(row, "report_type", None),
                     row.reporter_name, row.reporter_email, row.location,
                     getattr(row, "area", "") or "", row.room or "", row.description,
                     row.status, row.priority, row.assigned_admin_email or ""])
    filename_base = (f"{kind}-{period}-{start_date.isoformat()}-to-{today.isoformat()}" if start_date
                     else f"{kind}-all-time")
    output = io.BytesIO()
    if file_format == "xlsx":
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = {"concerns": "Concerns", "reports": "Reports", "all": "Concerns and Reports"}[kind]
        for values in rows:
            cells = [value.isoformat() if hasattr(value, "isoformat") else value for value in values]
            sheet.append([f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@"))
                          else value for value in cells])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        workbook.save(output)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{filename_base}.xlsx"
    else:
        from html import escape
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape, A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, LongTable, TableStyle, Paragraph, Spacer
        pdf_columns = ["Record", "ID", "Date", "Type", "Reporter", "Location", "Description", "Status", "Priority"]
        pdf_rows = [[Paragraph(escape(str(value or "")), ParagraphStyle(
            "header" if row_index == 0 else "cell", fontName="Helvetica-Bold" if row_index == 0 else "Helvetica",
            fontSize=7, leading=9, textColor=colors.white if row_index == 0 else colors.black))
                    for value in (pdf_columns if row_index == 0 else
                                  [row[index] for index in (0, 1, 2, 3, 4, 6, 9, 10, 11)])]
                   for row_index, row in enumerate(rows)]
        pdf = SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                                topMargin=12 * mm, bottomMargin=12 * mm,
                                title=f"{kind.title()} from {start_date} to {today}")
        table = LongTable(pdf_rows, colWidths=[42, 30, 55, 55, 100, 85, 280, 55, 55], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173b66")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6fa")]),
        ]))
        date_label = f"{start_date} to {today}" if start_date else "All time"
        title_label = "Concerns and Reports" if kind == "all" else kind.title()
        pdf.build([Paragraph(f"{title_label} · {date_label}", ParagraphStyle(
            "title", fontName="Helvetica-Bold", fontSize=15, leading=20)), Spacer(1, 5 * mm), table])
        media_type = "application/pdf"
        filename = f"{filename_base}.pdf"
    return Response(output.getvalue(), media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/user-activity")
def user_activity(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    """Recent foreground activity for active student and instructor accounts."""
    now = datetime.utcnow().replace(microsecond=0)
    today = now.replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=8))).date()
    cutoffs = {"1d": today, "7d": today - timedelta(days=6),
               "30d": today - timedelta(days=29)}
    users = db.scalars(select(User).where(
        User.role.in_(("student", "instructor")), User.is_active.is_(True),
        User.approval_status == "Approved", User.deleted_at.is_(None)
    ).order_by(User.name)).all()
    presence = {row.user_id: row.last_seen_at for row in db.scalars(select(UserPresence)).all()}
    activity = db.scalars(select(UserDailyActivity).where(
        UserDailyActivity.activity_date >= (now - timedelta(days=30)).date()
    )).all()
    totals = {}
    for row in activity:
        values = totals.setdefault(row.user_id, {"1d": 0, "7d": 0, "30d": 0})
        for key, cutoff in cutoffs.items():
            if row.activity_date >= cutoff:
                values[key] += row.active_seconds
    rows = []
    online_cutoff = now - timedelta(seconds=120)
    for person in users:
        seen = presence.get(person.id)
        seconds = totals.get(person.id, {})
        rows.append({
            "id": person.id, "name": person.name, "email": person.email, "role": person.role,
            "online": bool(seen and seen >= online_cutoff),
            "last_seen_at": seen.isoformat() if seen else None,
            "minutes_1d": seconds.get("1d", 0) // 60,
            "minutes_7d": seconds.get("7d", 0) // 60,
            "minutes_30d": seconds.get("30d", 0) // 60,
        })
    # Keep currently online users first, then most recently seen, then name.
    rows.sort(key=lambda row: (not row["online"],
                               -(datetime.fromisoformat(row["last_seen_at"]).timestamp()
                                 if row["last_seen_at"] else 0), row["name"].lower()))
    return {"rows": rows, "online_count": sum(row["online"] for row in rows), "as_of": now.isoformat()}


# -------------------------------------------------------- record lists
@router.get("/records/{kind}")
def records(kind: str, status: Optional[str] = None, urgent: Optional[str] = None,
            scope: Optional[str] = None, page: int = Query(1, ge=1),
            page_size: int = Query(100, ge=1, le=250), search: str = "",
            record_type: str = "", priority: str = "", open_only: bool = False,
            me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    if kind not in SECTIONS:
        raise HTTPException(404, "That page was not found.")
    if status and status not in common.TABLE_STATUSES[kind]:
        status = None
    rows = common.list_rows(db, kind, status=status)
    if kind == "reservations":
        reviewer_emails = {row["reviewed_by"].strip().lower() for row in rows if row.get("reviewed_by")}
        reviewers = {person.email.lower(): person for person in db.scalars(
            select(User).where(func.lower(User.email).in_(reviewer_emails))
        ).all()} if reviewer_emails else {}
        for row in rows:
            reviewer = reviewers.get((row.get("reviewed_by") or "").strip().lower())
            if reviewer:
                row["reviewed_by_name"] = row.get("reviewed_by_name") or reviewer.name
                row["reviewed_by_role"] = row.get("reviewed_by_role") or reviewer.role
    if kind == "concerns":
        for row in rows:
            if row.get("source") == "photo":
                try:
                    row["ai"] = json.loads(row.get("ai_analysis") or "null")
                except ValueError:
                    row["ai"] = None
    if kind == "reports":
        rows = [photo_report_service.for_admin(r) for r in rows]
        for row in rows:
            row["record_kind"] = "problem"
        concerns = common.list_rows(db, "concerns", status=status)
        for row in concerns:
            try:
                row["ai"] = json.loads(row.get("ai_analysis") or "null") if row.get("source") == "photo" else None
            except ValueError:
                row["ai"] = None
            row["record_kind"] = "concern"
            row["report_type"] = row.get("concern_type")
            row["urgent"] = bool(row["ai"] and row["ai"].get("urgent"))
        rows.extend(concerns)
        if urgent == "1":
            rows = [r for r in rows if r["urgent"]]
        open_now = ("Pending", "Under Review", "In Progress")
        # possible hazards that are still open come first (the sort keeps newest-first inside each group)
        rows.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
        rows.sort(key=lambda r: not (r["urgent"] and r["status"] in open_now))
    elif kind == "concerns":
        for row in rows:
            try:
                row["ai"] = json.loads(row.get("ai_analysis") or "null") if row.get("source") == "photo" else None
            except ValueError:
                row["ai"] = None
            row["urgent"] = bool(row["ai"] and row["ai"].get("urgent"))
    if kind == "feedback":
        if me.role == "admin":
            rows = [row for row in rows if row.get("feedback_scope") == "campus"]
        if scope == "campus":
            rows = [row for row in rows if row.get("feedback_scope") == "campus"]
        elif scope == "suggestions":
            rows = [row for row in rows if row.get("feedback_scope") == "campus"
                    and row.get("feedback_type") == "Suggestion"]
        elif scope == "system":
            rows = [row for row in rows if row.get("feedback_scope") == "system"]
        elif scope == "technical":
            rows = [row for row in rows if row.get("feedback_scope") == "technical"]
        elif scope == "system-technical":
            rows = [row for row in rows if row.get("feedback_scope") in ("system", "technical")]
    if kind in ("reports", "concerns") and me.role == "admin":
        rows = [r for r in rows if r.get("workflow_review") == "Accepted"
                and (r.get("assigned_admin_email") or "").lower() == me.email.lower()]
        rows = _without_cost_estimates(rows)
    rows = _without_sentiment(rows)
    if kind == "reports" and record_type in ("concern", "problem"):
        rows = [row for row in rows if row.get("record_kind") == record_type]
    if priority in ("Urgent", "High", "Medium", "Low"):
        rows = [row for row in rows if row.get("priority", "Medium") == priority]
    if open_only:
        rows = [row for row in rows if row.get("status") in ("Pending", "Under Review", "In Progress")]
    if kind in ("reports", "concerns"):
        priority_order = {"Urgent": 0, "High": 1, "Medium": 2, "Low": 3}
        rows.sort(key=lambda row: priority_order.get(row.get("priority", "Medium"), 2))
        rows.sort(key=lambda row: row.get("status") == "Resolved")
    if search.strip():
        term = search.strip().casefold()[:120]
        searchable_fields = ("id", "reporter_name", "reporter_email", "location", "area", "room",
                             "description", "report_type", "concern_type", "status", "assigned_admin_email")
        rows = [row for row in rows if any(term in str(row.get(field) or "").casefold()
                                           for field in searchable_fields)]
    total = len(rows)
    rows = rows[(page - 1) * page_size:page * page_size]
    assignees = []
    if kind in ("reports", "concerns") and me.role == "super_admin":
        admins = db.scalars(select(User).where(User.role == "admin").order_by(User.name)).all()
        presence = {row.user_id: row.last_seen_at for row in db.scalars(select(UserPresence)).all()}
        now_utc = datetime.utcnow().replace(microsecond=0)
        for admin in admins:
            seen = presence.get(admin.id)
            account_active = bool(admin.is_active and admin.deleted_at is None
                                  and admin.approval_status == "Approved")
            assignees.append({
                "id": admin.id, "name": admin.name, "email": admin.email,
                "account_active": account_active,
                "online": bool(account_active and seen and seen >= now_utc - timedelta(seconds=120)),
                "last_active_at": (seen.isoformat() + "Z" if seen else
                                   admin.last_login.replace(tzinfo=ZoneInfo("Asia/Manila")).isoformat()),
            })
        assignees.sort(key=lambda row: (not row["online"], row["name"].lower()))
    return {
        "kind": kind, "spec": ({**SECTIONS[kind], "title": "Reports and Concerns"}
                                 if kind == "reports" else SECTIONS[kind]), "current": status,
        "urgent_only": urgent == "1",
        "statuses": common.TABLE_STATUSES[kind],
        "columns": [[h, k] for h, k, _ in common.COLUMNS[kind]],
        "rows": rows,
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
        "assignees": assignees,
    }


class StatusBody(BaseModel):
    status: str = ""
    note: str = ""


@router.post("/records/{kind}/{row_id}/status")
def change_status(kind: str, row_id: int, body: StatusBody, me: CurrentUser = Depends(admin_required),
                  db: Session = Depends(get_db)):
    if kind not in SECTIONS:
        raise HTTPException(404, "That page was not found.")
    notification = None
    if kind in ("reports", "concerns"):
        row = db.get(common.MODELS[kind], row_id)
        if row is None:
            raise ValidationError("Report not found.")
        if me.role != "admin" or row.workflow_review != "Accepted" \
                or (row.assigned_admin_email or "").lower() != me.email.lower():
            raise HTTPException(403, "Only the assigned administrator can update this report.")
        if body.status not in common.TABLE_STATUSES[kind]:
            raise ValidationError("Invalid status.")
        if body.status == "Resolved":
            raise ValidationError("Upload a completion photo to resolve this report.")
        previous_status = row.status
        row.status = body.status
        row.updated_at = common.now()
        db.commit()
        if body.status != previous_status:
            notification = gmail_notification_service.notify_record_owner(
                row.reporter_email, kind, row.id, row.status)
    elif kind == "feedback":
        row = db.get(common.MODELS["feedback"], row_id)
        if row is None:
            raise ValidationError("Feedback not found.")
        if row.response_by_email and row.response_by_email.strip().lower() != me.email.lower():
            owner = row.response_by_name or row.response_by_email
            raise HTTPException(403, f"Only the administrator who responded, {owner}, can update this feedback status.")
        if me.role == "admin" and row.feedback_scope != "campus":
            raise HTTPException(403, "Admins can update campus feedback only.")
        if me.role == "admin" and body.status == "Forwarded":
            raise ValidationError("Use the forward action to send feedback to the Super Admin.")
        if not common.update_status(db, kind, row_id, body.status):
            raise ValidationError("Feedback not found.")
    elif kind == "reservations":
        row = db.get(common.MODELS["reservations"], row_id)
        if row and row.reviewed_by and row.reviewed_by.strip().lower() != me.email.lower():
            approver = row.reviewed_by_name or row.reviewed_by
            raise HTTPException(403, f"Only the approving administrator, {approver}, can update this reservation.")
        previous = row.status if row else None
        reservation_service.change_status(db, row_id, body.status, me.email, body.note,
                                          reviewer_name=me.name, reviewer_role=me.role)
        if row and row.status != previous and row.status in ("Approved", "Rejected"):
            notification = gmail_notification_service.notify_record_owner(
                row.requester_email, kind, row.id, row.status)
        _log_admin_action(db, me.email, "reservation_status_changed", row.requester_email,
                          f"Reservation #{row_id} changed from {previous} to {body.status}."
                          + (f" Note: {body.note.strip()[:350]}" if body.note.strip() else ""))
    elif not common.update_status(db, kind, row_id, body.status):
        raise ValidationError("Record not found.")
    message = f"Status of #{row_id} changed to {body.status}."
    if notification is not None:
        message += gmail_notification_service.notification_notice(notification)
    return {"success": True, "message": message, "status": row.status,
            "resolution_image_filename": getattr(row, "resolution_image_filename", None)}


@router.post("/records/{kind}/{row_id}/resolve")
def resolve_report(kind: str, row_id: int, image: UploadFile = File(...),
                   me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    if kind not in ("reports", "concerns"):
        raise HTTPException(404, "That page was not found.")
    row = db.get(common.MODELS[kind], row_id)
    if row is None:
        raise ValidationError("Report not found.")
    if me.role != "admin" or row.workflow_review != "Accepted" \
            or (row.assigned_admin_email or "").lower() != me.email.lower():
        raise HTTPException(403, "Only the assigned administrator can update this report.")
    previous_status = row.status
    previous_photo = row.resolution_image_filename
    filename = upload_service.save_image(image)
    row.resolution_image_filename = filename
    row.status = "Resolved"
    row.updated_at = common.now()
    try:
        db.commit()
    except Exception:
        db.rollback()
        upload_service.delete_image(filename)
        raise
    if previous_photo and previous_photo != filename:
        upload_service.delete_image(previous_photo)
    message = f"Report #{row_id} resolved with a completion photo."
    if previous_status != row.status:
        notification = gmail_notification_service.notify_record_owner(
            row.reporter_email, kind, row.id, row.status)
        message += gmail_notification_service.notification_notice(notification)
    return {"success": True, "message": message, "status": row.status,
            "resolution_image_filename": row.resolution_image_filename}


class VerifyBody(BaseModel):
    verification: str = ""
    note: str = ""


class ReportAssignmentBody(BaseModel):
    assigned_admin_email: Optional[str] = None


@router.post("/records/{kind}/{row_id}/assign")
def assign_record(kind: str, row_id: int, body: ReportAssignmentBody,
                  me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    if kind not in ("reports", "concerns"):
        raise HTTPException(404, "That page was not found.")
    row = db.get(common.MODELS[kind], row_id)
    if row is None:
        raise ValidationError("Report not found.")
    requested = (body.assigned_admin_email or "").strip().lower()
    if row.workflow_review != "Accepted":
        raise ValidationError("Accept the report before assigning it.")
    assignee = db.scalars(select(User).where(User.email == requested, User.role == "admin")).first()
    if (assignee is None or not assignee.is_active or assignee.deleted_at is not None
            or assignee.approval_status != "Approved"):
        raise ValidationError("That administrator account is inactive and cannot be assigned reports.")
    row.assigned_admin_email = requested
    row.updated_at = common.now()
    db.commit()
    return {"success": True, "message": "Report assignment updated."}


class AdminFeedbackBody(BaseModel):
    message: str = ""


@router.post("/records/{kind}/{row_id}/feedback")
def update_reporter_feedback(kind: str, row_id: int, body: AdminFeedbackBody,
                             me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    if kind not in ("reports", "concerns"):
        raise HTTPException(404, "That page was not found.")
    message = common.clean_text(body.message, "Update", 2000, required=False)
    row = db.get(common.MODELS[kind], row_id)
    if row is None:
        raise ValidationError("Report not found.")
    if me.role != "admin" or row.workflow_review != "Accepted" \
            or (row.assigned_admin_email or "").lower() != me.email.lower():
        raise HTTPException(403, "Only the assigned administrator can update the reporter.")
    row.admin_feedback = message or None
    row.updated_at = common.now()
    db.commit()
    response_message = "Reporter update saved."
    if message:
        notification = gmail_notification_service.notify_record_update(
            row.reporter_email, kind, row.id, row.status, message)
        response_message += gmail_notification_service.update_notification_notice(notification)
    return {"success": True, "message": response_message}


@router.post("/feedback/{feedback_id}/response")
def respond_to_feedback(feedback_id: int, body: AdminFeedbackBody,
                        me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = db.get(common.MODELS["feedback"], feedback_id)
    if row is None:
        raise ValidationError("Feedback not found.")
    if me.role == "admin" and row.feedback_scope != "campus":
        raise HTTPException(403, "Admins can respond to campus feedback only.")
    message = common.clean_text(body.message, "Response", 2000, required=False) or None
    stamp = common.now()
    if row.response_by_email:
        if row.response_by_email.strip().lower() != me.email.lower():
            raise HTTPException(403, f"Only {row.response_by_name or row.response_by_email} can edit this response.")
        result = db.execute(update(Feedback).where(
            Feedback.id == feedback_id, func.lower(Feedback.response_by_email) == me.email.lower()
        ).values(admin_response=message, updated_at=stamp))
    elif message:
        result = db.execute(update(Feedback).where(
            Feedback.id == feedback_id, Feedback.response_by_email.is_(None)
        ).values(admin_response=message, response_by_email=me.email.lower(),
                 response_by_name=me.name, response_by_role=me.role, response_at=stamp,
                 updated_at=stamp))
    else:
        result = db.execute(update(Feedback).where(
            Feedback.id == feedback_id, Feedback.response_by_email.is_(None)
        ).values(admin_response=None, updated_at=stamp))
    if result.rowcount != 1:
        db.rollback()
        row = db.get(Feedback, feedback_id)
        owner = (row.response_by_name or row.response_by_email) if row else "another administrator"
        raise HTTPException(403, f"Only {owner} can edit this response.")
    db.commit()
    return {"success": True, "message": "Feedback response saved."}


@router.post("/feedback/{feedback_id}/forward")
def forward_feedback(feedback_id: int, me: CurrentUser = Depends(admin_required),
                     db: Session = Depends(get_db)):
    if me.role != "admin":
        raise HTTPException(403, "Only campus admins can forward feedback.")
    row = db.get(common.MODELS["feedback"], feedback_id)
    if row is None or row.feedback_scope != "campus":
        raise ValidationError("Only campus feedback can be forwarded.")
    row.feedback_scope = "system"
    row.forwarded_to_super_admin = True
    row.forwarded_by = me.email
    row.forwarded_at = common.now()
    row.status = "Forwarded"
    row.updated_at = common.now()
    db.commit()
    return {"success": True, "message": "Feedback forwarded to the Super Admin."}


class ReportDecisionBody(BaseModel):
    decision: str
    note: str = ""


@router.post("/records/{kind}/{row_id}/decision")
def decide_report(kind: str, row_id: int, body: ReportDecisionBody,
                  me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    if kind not in ("reports", "concerns"):
        raise HTTPException(404, "That page was not found.")
    if body.decision not in ("Accepted", "Rejected"):
        raise ValidationError("Choose accept or reject.")
    row = db.get(common.MODELS[kind], row_id)
    if row is None:
        raise ValidationError("Report not found.")
    previous_decision = row.workflow_review
    note = common.clean_text(body.note, "Review note", 500, required=False) or None
    row.workflow_review = body.decision
    row.workflow_review_note = note
    row.workflow_reviewed_by = me.email
    row.workflow_reviewed_at = common.now()
    row.assigned_admin_email = None
    if body.decision == "Rejected":
        row.status = "Rejected"
    elif row.status == "Rejected":
        row.status = "Pending"
    row.updated_at = common.now()
    db.commit()
    message = f"Report {body.decision.lower()} by Super Admin."
    if previous_decision != row.workflow_review:
        notification = gmail_notification_service.notify_report_decision(
            row.reporter_email, kind, row.id, body.decision, note)
        message += gmail_notification_service.notification_notice(notification)
    return {"success": True, "message": message}


class ReportPriorityBody(BaseModel):
    priority: str = "Medium"


@router.post("/records/{kind}/{row_id}/priority")
def set_report_priority(kind: str, row_id: int, body: ReportPriorityBody,
                        me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    if kind not in ("reports", "concerns"):
        raise HTTPException(404, "That page was not found.")
    if body.priority not in ("Urgent", "High", "Medium", "Low"):
        raise ValidationError("Choose Urgent, High, Medium, or Low priority.")
    row = db.get(common.MODELS[kind], row_id)
    if row is None:
        raise ValidationError("Report not found.")
    row.priority = body.priority
    row.updated_at = common.now()
    db.commit()
    _log_admin_action(db, me.email, "report_priority_changed", row.reporter_email,
                      f"{kind.rstrip('s').capitalize()} #{row_id} priority set to {body.priority}.")
    return {"success": True, "message": f"Priority set to {body.priority}."}


@router.post("/reports/{report_id}/assign")
def assign_report(report_id: int, body: ReportAssignmentBody,
                  me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    """Assign a report to one of the server-configured administrators."""
    from app.models import Report
    row = db.get(Report, report_id)
    if row is None:
        raise ValidationError("Report not found.")
    email = (body.assigned_admin_email or "").strip().lower()
    if row.workflow_review != "Accepted":
        raise ValidationError("Accept the report before assigning it.")
    assignee = db.scalars(select(User).where(User.email == email, User.role == "admin")).first()
    if (assignee is None or not assignee.is_active or assignee.deleted_at is not None
            or assignee.approval_status != "Approved"):
        raise ValidationError("That administrator account is inactive and cannot be assigned reports.")
    row.assigned_admin_email = email
    row.updated_at = common.now()
    db.commit()
    return {"success": True, "message": "Report assignment updated."}


@router.delete("/reports/{report_id}")
def delete_report(report_id: int, me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = db.get(common.MODELS["reports"], report_id)
    if row and me.role != "super_admin" and (row.workflow_review != "Accepted"
            or (row.assigned_admin_email or "").lower() != me.email.lower()):
        raise HTTPException(403, "Only the assigned administrator can manage this report.")
    report_service.delete_report(db, report_id)
    return {"success": True, "message": f"Report #{report_id} deleted."}


@router.delete("/concerns/{concern_id}")
def delete_concern(concern_id: int, me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = db.get(common.MODELS["concerns"], concern_id)
    if row and me.role != "super_admin" and (row.workflow_review != "Accepted"
            or (row.assigned_admin_email or "").lower() != me.email.lower()):
        raise HTTPException(403, "Only the assigned administrator can manage this report.")
    concern_service.delete_concern(db, concern_id)
    return {"success": True, "message": f"Concern #{concern_id} deleted."}


@router.post("/reports/{report_id}/verify")
def verify_photo_report(report_id: int, body: VerifyBody, me: CurrentUser = Depends(admin_required),
                        db: Session = Depends(get_db)):
    """An administrator confirms or rejects what the AI found in a photo report."""
    row = db.get(common.MODELS["reports"], report_id)
    if row is None or me.role != "admin" or row.workflow_review != "Accepted" \
            or (row.assigned_admin_email or "").lower() != me.email.lower():
        raise HTTPException(403, "Only the assigned administrator can review this report.")
    photo_report_service.verify(db, me, report_id, body.verification, body.note)
    _log_admin_action(db, me.email, "report_verified", None,
                      f"Report #{report_id} marked {body.verification}.")
    return {"success": True, "message": f"Report #{report_id} marked {body.verification}."}


@router.post("/concerns/{concern_id}/verify")
def verify_photo_concern(concern_id: int, body: VerifyBody, me: CurrentUser = Depends(admin_required),
                         db: Session = Depends(get_db)):
    row = db.get(common.MODELS["concerns"], concern_id)
    if row is None or me.role != "admin" or row.source != "photo" or row.workflow_review != "Accepted" \
            or (row.assigned_admin_email or "").lower() != me.email.lower():
        raise HTTPException(403, "Only the assigned administrator can review this concern.")
    photo_report_service.verify_concern(db, me, concern_id, body.verification, body.note)
    _log_admin_action(db, me.email, "concern_verified", None,
                      f"Concern #{concern_id} marked {body.verification}.")
    return {"success": True, "message": f"Concern #{concern_id} marked {body.verification}."}


# Temporarily disabled: faculty availability report review endpoints.
# @router.get("/faculty")
# def faculty(_me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
#     return {"rows": list(reversed(faculty_service.load_records(db)))}
#
# class FacultyReviewBody(BaseModel):
#     decision: str = ""
#     note: str = ""
#
# @router.post("/faculty/{record_id}/review")
# def review_faculty(record_id: int, body: FacultyReviewBody,
#                    me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
#     decision = body.decision.strip().title()
#     record = faculty_service.get_record(db, record_id)
#     if record is None or not faculty_service.review_record(
#             db, record_id, me.email, decision, body.note):
#         raise ValidationError("This faculty report is no longer awaiting review.")
#     _log_admin_action(db, me.email, "faculty_report_" + decision.lower(),
#                       record.get("instructor_email"),
#                       f"Faculty report #{record_id} {decision.lower()}."
#                       + (f" Note: {body.note.strip()[:350]}" if body.note.strip() else ""))
#     return {"success": True, "message": f"Faculty report {decision.lower()}."}


# --------------------------------------------------------------- users
@router.get("/users")
def users(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    rows = user_service.list_users(db)
    for r in rows:
        r.pop("google_id", None)                 # not needed by the browser
        r.pop("verification_document", None)     # served only by the admin-only file route
        r.pop("verification_cor_document", None)
        r.pop("verification_id_back_document", None)
        r.pop("face_image", None)
        r.pop("face_scan_pdf", None)
        r["has_verification_document"] = bool(r.get("verification_filename"))
        r["has_cor_document"] = bool(r.get("verification_cor_filename"))
        r["has_id_back_document"] = bool(r.get("verification_id_back_filename"))
        r.pop("face_image_filename", None)
        r.pop("face_image_content_type", None)
        r.pop("face_scan_pdf_filename", None)
        r.pop("face_scan_pdf_content_type", None)
        r["is_allowlisted_admin"] = is_admin_email(r["email"])
    return {"rows": rows}


def _registration_file_bytes(row, binary_column, storage_column):
    key = getattr(row, storage_column, None)
    if key:
        from app.services.private_document_service import read_document
        try:
            data = read_document(key)
        except Exception as exc:
            print("PRIVATE REGISTRATION FILE READ ERROR:", repr(exc)[:200])
            data = None
        if data is None:
            raise HTTPException(502, "The private document store is temporarily unavailable.")
        return data
    return getattr(row, binary_column)


@router.get("/users/{user_id}/verification-document")
def user_verification_document(user_id: int, _me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = user_service.get_user(db, user_id)
    if row is None or (not row.verification_document and not row.verification_document_storage_key) or not row.verification_content_type:
        raise HTTPException(404, "Verification document not found.")
    filename = row.verification_filename or "student-verification"
    disposition = "attachment" if row.verification_content_type == "application/pdf" else "inline"
    return Response(_registration_file_bytes(row, "verification_document", "verification_document_storage_key"), media_type=row.verification_content_type,
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"',
                             "Cache-Control": "no-store"})


@router.get("/users/{user_id}/verification-document/cor")
def user_cor_document(user_id: int, _me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = user_service.get_user(db, user_id)
    if row is None or (not row.verification_cor_document and not row.verification_cor_storage_key) or not row.verification_cor_content_type:
        raise HTTPException(404, "COR scan not found.")
    filename = row.verification_cor_filename or "student-cor"
    return Response(_registration_file_bytes(row, "verification_cor_document", "verification_cor_storage_key"), media_type=row.verification_cor_content_type,
                    headers={"Content-Disposition": f'inline; filename="{filename}"',
                             "Cache-Control": "no-store"})


@router.get("/users/{user_id}/verification-document/id-back")
def user_id_back_document(user_id: int, _me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    row = user_service.get_user(db, user_id)
    if row is None or (not row.verification_id_back_document and not row.verification_id_back_storage_key) or not row.verification_id_back_content_type:
        raise HTTPException(404, "ID back scan not found.")
    filename = row.verification_id_back_filename or "student-id-back"
    return Response(_registration_file_bytes(row, "verification_id_back_document", "verification_id_back_storage_key"), media_type=row.verification_id_back_content_type,
                    headers={"Content-Disposition": f'inline; filename="{filename}"',
                             "Cache-Control": "no-store"})


# ------------------------------------- account checks (reports managers)
@router.get("/accounts")
def review_accounts(me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    """First-level check queue: NEMSU and personal-Gmail student/instructor accounts.
    Report managers clear or flag these before the super admin's oversight view."""
    rows = _account_review_rows(db, is_super_admin=me.role == "super_admin")
    return {"rows": rows, "counts": {
        "pending": sum(r["approval_status"] == "Pending"
                        or (r["approval_status"] != "Rejected" and r["review_status"] == "Unreviewed" and r["is_nemsu"]) for r in rows),
        "checked": sum(r["review_status"] == "Checked" for r in rows),
        "flagged": sum(r["review_status"] == "Flagged" for r in rows),
        "rejected": sum(r["approval_status"] == "Rejected" for r in rows),
    }}


def _account_action_refused(message, missing):
    return JSONResponse({"success": False, "message": message, "missing": missing}, status_code=400)


class AccountCheckBody(BaseModel):
    note: str = ""
    flag: bool = False


class AccountRejectBody(BaseModel):
    reason: str = ""


@router.post("/accounts/{user_id}/approve")
def approve_account(user_id: int, me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    target = user_service.get_user(db, user_id)
    if (target is not None and target.approval_status == "Approved"
            and is_nemsu_email(target.email) and target.review_status != "Checked"):
        if (target.face_review_status not in ("Verified", "AI Pose Passed")
                and not (target.face_image or target.face_image_storage_key)):
            return _account_action_refused("Verify the applicant's selfie before completing this review.",
                                           ["Selfie not verified yet"])
        if target.face_image or target.face_image_storage_key:
            target.face_review_status = "Verified"
        if not user_service.check_account(db, user_id, me.email, "Review completed.", False):
            return _account_action_refused("This account could not be reviewed.", ["Account is not eligible for review"])
        _log_admin_action(db, me.email, "account_review_completed", target.email,
                          "Completed review of NEMSU account.")
        return {"success": True, "message": f"Review completed for {target.email}. The account is already active.",
                "approval_status": target.approval_status, "review_status": target.review_status}
    is_super_admin = me.role == "super_admin"
    missing = user_service.account_approval_missing(target, is_super_admin=is_super_admin)
    if target is not None and user_id == me.id:
        missing.append("You cannot approve your own account")
    if missing:
        return _account_action_refused("This account cannot be approved yet.", missing)
    if not user_service.approve_personal_registration(db, user_id, me.email, is_super_admin=is_super_admin):
        return _account_action_refused("This account cannot be approved yet.", ["Account requirements changed. Refresh and review again"])
    _log_admin_action(db, me.email, "account_approved", target.email,
                      f"Approved {target.registration_type} registration.")
    notification = gmail_notification_service.notify_account_decision(
        target.email, target.name, "Approved")
    message = f"{target.email} approved. The account can sign in now."
    message += gmail_notification_service.notification_notice(notification)
    return {"success": True, "message": message, "approval_status": target.approval_status}


@router.post("/accounts/{user_id}/reject")
def reject_account(user_id: int, body: AccountRejectBody = Body(default=AccountRejectBody()), me: CurrentUser = Depends(admin_required),
                   db: Session = Depends(get_db)):
    target = user_service.get_user(db, user_id)
    if target is None:
        return _account_action_refused("This account could not be rejected.", ["Account not found"])
    if user_id == me.id:
        return _account_action_refused("You cannot reject your own account.", ["You cannot reject your own account"])
    reason = (body.reason or "").strip()
    if len(reason) > 300:
        return _account_action_refused("The rejection reason is too long.", ["Reason must be 300 characters or fewer"])
    if target.approval_status != "Pending" or target.deleted_at:
        return _account_action_refused("This account is not awaiting approval.", ["Account is not pending approval"])
    if not user_service.reject_student_registration(db, user_id, me.email, reason):
        return _account_action_refused("This account is not awaiting approval.", ["Account is not pending approval"])
    _log_admin_action(db, me.email, "account_rejected", target.email,
                      "Rejected personal registration." + (f" Reason: {reason}" if reason else " No reason provided."))
    notification = gmail_notification_service.notify_account_decision(
        target.email, target.name, "Rejected", reason)
    message = f"{target.email} was rejected."
    message += gmail_notification_service.notification_notice(notification)
    return {"success": True, "message": message}


@router.post("/accounts/{user_id}/check")
def check_review_account(user_id: int, body: AccountCheckBody, me: CurrentUser = Depends(admin_required),
                         db: Session = Depends(get_db)):
    target = user_service.get_user(db, user_id)
    note = (body.note or "").strip()[:500]
    if body.flag and not note:
        return _account_action_refused("Add a note before flagging this account.", ["Flag note is required"])
    if target is None or not user_service.check_account(db, user_id, me.email, body.note, body.flag):
        return _account_action_refused("That account cannot be checked.", ["Account is not eligible for review"])
    detail = note or ("Reported to the super admin." if body.flag
                      else "First-level check complete.")
    _log_admin_action(db, me.email, "account_flagged" if body.flag else "account_checked", target.email, detail)
    return {"success": True, "review_status": target.review_status,
            "message": (f"{target.email} reported to the super admin." if body.flag
                        else f"{target.email} checked and passed on to the super admin.")}


@router.post("/accounts/{user_id}/delete")
def delete_flagged_account(user_id: int, me: CurrentUser = Depends(super_admin_required),
                           db: Session = Depends(get_db)):
    target = user_service.get_user(db, user_id)
    was_rejected = target is not None and target.approval_status == "Rejected"
    if (user_id == me.id or target is None
            or (target.review_status != "Flagged" and target.approval_status != "Rejected")
            or not user_service.soft_delete_user(db, user_id)):
        raise ValidationError("Only a flagged or rejected registration account can be deleted here.")
    description = "Rejected registration account" if was_rejected else "Flagged account"
    _log_admin_action(db, me.email, "account_deleted", target.email,
                      f"{description} disabled by the super admin.")
    db.commit()
    return {"success": True, "message": f"{description} disabled and scheduled for permanent deletion in 7 days."}


class RoleBody(BaseModel):
    role: str = ""


class ActiveBody(BaseModel):
    active: bool = True
    suspension_type: str = "3_days"


@router.post("/users/{user_id}/role")
def user_role(user_id: int, body: RoleBody, me: CurrentUser = Depends(super_admin_required),
              db: Session = Depends(get_db)):
    if user_id == me.id:
        raise ValidationError("You cannot change your own role.")
    if not user_service.admin_set_role(db, user_id, body.role):
        raise ValidationError("Could not change that role (admins are set in ADMIN_EMAILS).")
    return {"success": True, "message": "Role updated."}


@router.post("/users/{user_id}/active")
def user_active(user_id: int, body: ActiveBody, me: CurrentUser = Depends(super_admin_required),
                db: Session = Depends(get_db)):
    if user_id == me.id:
        raise ValidationError("You cannot deactivate yourself.")
    if not body.active and body.suspension_type not in user_service.SUSPENSION_TYPES:
        raise ValidationError("Choose 3 days, 15 days, 1 month, or permanent ban.")
    target = user_service.get_user(db, user_id)
    if target is None or not user_service.set_active(
            db, user_id, body.active, body.suspension_type):
        raise ValidationError("Could not change that account.")
    if body.active:
        action = "user_activated"
        message = "Account activated."
    elif body.suspension_type == "banned":
        action = "user_banned"
        message = "Account permanently banned."
    else:
        action = "user_suspended"
        message = f"Account suspended until {target.suspension_until.strftime('%Y-%m-%d %I:%M %p')}."
    _log_admin_action(db, me.email, action, target.email, message)
    return {"success": True, "message": message}


@router.delete("/users/{user_id}")
def user_delete(user_id: int, me: CurrentUser = Depends(super_admin_required),
                db: Session = Depends(get_db)):
    if user_id == me.id or not user_service.soft_delete_user(db, user_id):
        raise ValidationError("That account cannot be deleted.")
    return {"success": True, "message": "Account disabled and scheduled for permanent deletion in 7 days."}


@router.get("/system")
def system_overview(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    """System-wide analytics, AI integration health, and privileged action history."""
    from app.model import systemAi
    rows = db.scalars(select(AdminActivityLog).order_by(AdminActivityLog.created_at.desc()).limit(100)).all()
    review_audit = []
    # Temporarily disabled: faculty report review history remains in the database.
    for row in db.scalars(select(Reservation).order_by(Reservation.created_at.desc()).limit(100)).all():
        review_audit.append({"kind": "Reservation", "id": row.id, "submitted_at": row.created_at,
                             "requester": row.requester_name, "handler": row.reviewed_by,
                             "status": row.status, "reviewed_at": row.reviewed_at,
                             "note": row.review_note})
    review_audit.sort(key=lambda item: item["submitted_at"] or datetime.min, reverse=True)
    departments = [{"id": r.id, "name": r.name, "office": r.office}
                   for r in db.scalars(select(CampusDepartment).order_by(CampusDepartment.name)).all()]
    storage = _system_storage(db)
    return {
        "role_counts": [[role, user_service.count_role(db, role)]
                        for role in ("student", "instructor", "admin", "super_admin")],
        "record_counts": [[label, common.count_rows(db, table)] for label, table in (
            ("Reports", "reports"), ("Concerns", "concerns"), ("Reservations", "reservations"),
            ("Feedback", "feedback"))],
        "analytics": chart_service.dashboard_charts(db),
        "ai_providers": systemAi.chain_status(),
        "ai_last_use": systemAi.last_system_use(),
        "storage": storage,
        "departments": departments,
        "activity": [{"id": r.id, "actor_email": r.actor_email, "action": r.action,
                      "target_email": r.target_email, "details": r.details,
                      "created_at": r.created_at.strftime("%Y-%m-%d %I:%M:%S %p")} for r in rows],
        "review_audit": [{**r, "submitted_at": r["submitted_at"].strftime("%Y-%m-%d %I:%M:%S %p") if r["submitted_at"] else "",
                          "reviewed_at": r["reviewed_at"].strftime("%Y-%m-%d %I:%M:%S %p") if r["reviewed_at"] else ""}
                         for r in review_audit],
    }


@router.post("/system/export/estimate")
def system_export_estimate(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    """Estimate full archive size before the super admin starts a data transfer."""
    from app.services.export_service import estimate_export
    try:
        return estimate_export(db)
    except Exception as exc:
        print("SYSTEM EXPORT ESTIMATE ERROR:", repr(exc)[:300])
        raise HTTPException(status_code=503, detail="Could not estimate the export size. Check database connectivity and try again.") from exc


@router.post("/system/export")
def system_export(background_tasks: BackgroundTasks,
                  _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    """Build a full data archive for the super admin to copy to removable media."""
    from app.services.export_service import build_export
    handle, archive_path = tempfile.mkstemp(prefix="nemsai-export-", suffix=".zip")
    import os
    os.close(handle)
    try:
        build_export(db, archive_path)
    except Exception as exc:
        try:
            os.unlink(archive_path)
        except OSError:
            pass
        print("SYSTEM EXPORT ERROR:", repr(exc)[:300])
        raise HTTPException(status_code=503, detail="The export could not include all stored data. Check remote storage connectivity and try again.") from exc
    background_tasks.add_task(os.unlink, archive_path)
    return FileResponse(archive_path, media_type="application/zip",
                        filename="nemsai-full-data-export.zip", background=background_tasks)


@router.post("/system/integrations/health")
def system_integrations_health(_me: CurrentUser = Depends(super_admin_required)):
    """Run read-only reachability/auth checks for configured infrastructure services."""
    import time
    import httpx

    def result(name, status, message, started=None, http_status=None):
        return {"name": name, "status": status, "message": message,
                "latency_ms": round((time.perf_counter() - started) * 1000) if started is not None else None,
                "http_status": http_status, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    services = []
    started = time.perf_counter()
    database_name = "Neon PostgreSQL" if engine.url.host and "neon.tech" in engine.url.host.lower() else (
        "PostgreSQL" if engine.dialect.name == "postgresql" else "SQLite database")
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        services.append(result(database_name, "healthy", "Database query succeeded.", started))
    except Exception:
        services.append(result(database_name, "unavailable", "Could not connect to the database.", started))

    if not config.GROQ_API_KEY:
        services.append(result("Speech-to-text (Groq)", "not_configured",
                               "Groq credentials are not configured; voice dictation is unavailable."))
    else:
        started = time.perf_counter()
        try:
            response = httpx.get("https://api.groq.com/openai/v1/models",
                                 headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"}, timeout=8)
            if response.status_code in (401, 403):
                services.append(result("Speech-to-text (Groq)", "invalid_credentials",
                                       "Groq rejected the configured API key.", started, response.status_code))
            elif response.status_code == 429:
                services.append(result("Speech-to-text (Groq)", "rate_limited",
                                       "Groq rate limit reached; try the health check again later.", started, response.status_code))
            elif response.is_success:
                payload = response.json()
                models = payload.get("data", []) if isinstance(payload, dict) else []
                available_models = {item.get("id") for item in models if isinstance(item, dict)}
                if config.GROQ_STT_MODEL in available_models:
                    services.append(result("Speech-to-text (Groq)", "healthy",
                                           f"Groq accepted the API key and {config.GROQ_STT_MODEL} is available. No audio was sent.",
                                           started, response.status_code))
                else:
                    services.append(result("Speech-to-text (Groq)", "model_unavailable",
                                           f"The configured transcription model ({config.GROQ_STT_MODEL}) is not available to this Groq API key.",
                                           started, response.status_code))
            else:
                services.append(result("Speech-to-text (Groq)", "unavailable",
                                       f"Groq model check failed (HTTP {response.status_code}).", started, response.status_code))
        except (httpx.HTTPError, ValueError):
            services.append(result("Speech-to-text (Groq)", "unavailable",
                                   "Could not reach Groq or read its model list.", started))

    cloudinary_values = (config.CLOUDINARY_CLOUD_NAME, config.CLOUDINARY_API_KEY, config.CLOUDINARY_API_SECRET)
    if not any(cloudinary_values):
        services.append(result("Cloudinary storage", "not_configured", "Cloudinary credentials are not configured."))
    elif not all(cloudinary_values):
        services.append(result("Cloudinary storage", "incomplete", "Cloudinary configuration is incomplete."))
    else:
        started = time.perf_counter()
        try:
            import cloudinary.api
            upload_service._cloudinary()
            ping = cloudinary.api.ping()
            if ping.get("status") == "ok":
                services.append(result("Cloudinary storage", "healthy", "Cloudinary API ping succeeded.", started))
            else:
                services.append(result("Cloudinary storage", "unavailable", "Cloudinary returned an unexpected ping response.", started))
        except Exception as error:
            code = getattr(error, "http_code", None)
            status = "rate_limited" if code == 420 else "unavailable"
            message = f"Cloudinary check failed (HTTP {code})." if code else "Could not reach or authenticate with Cloudinary."
            services.append(result("Cloudinary storage", status, message, started, code))

    brevo_values = (config.BREVO_API_KEY, config.BREVO_SENDER_EMAIL)
    if not any(brevo_values):
        services.append(result("Brevo email", "not_configured", "Brevo credentials are not configured."))
    elif not all(brevo_values):
        services.append(result("Brevo email", "incomplete", "Brevo API key and sender email must both be configured."))
    else:
        started = time.perf_counter()
        try:
            response = httpx.get("https://api.brevo.com/v3/account",
                                 headers={"api-key": config.BREVO_API_KEY, "accept": "application/json"},
                                 timeout=8)
            if response.is_success:
                services.append(result("Brevo email", "healthy", "Brevo API key was accepted; no email was sent.", started, response.status_code))
            else:
                status = "rate_limited" if response.status_code == 429 else "unavailable"
                detail = "Brevo rate limit reached." if status == "rate_limited" else f"Brevo account check failed (HTTP {response.status_code})."
                services.append(result("Brevo email", status, detail, started, response.status_code))
        except httpx.HTTPError:
            services.append(result("Brevo email", "unavailable", "Could not reach Brevo.", started))

    gmail_values = (config.GMAIL_CLIENT_ID, config.GMAIL_CLIENT_SECRET,
                    config.GMAIL_REFRESH_TOKEN, config.GMAIL_SENDER_EMAIL)
    if not any(gmail_values):
        services.append(result("Gmail fallback", "not_configured", "Optional Gmail fallback is not configured."))
    elif not all(gmail_values):
        services.append(result("Gmail fallback", "incomplete", "Gmail OAuth and sender settings are incomplete."))
    else:
        started = time.perf_counter()
        try:
            gmail_notification_service._access_token()
            services.append(result("Gmail fallback", "healthy", "Google accepted the Gmail refresh token; no email was sent.", started))
        except gmail_notification_service.GmailNotificationError as error:
            services.append(result("Gmail fallback", "unavailable", str(error), started))

    google_oauth_values = (config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET)
    if not any(google_oauth_values):
        services.append(result("Google sign-in", "not_configured", "Google OAuth client credentials are not configured."))
    elif not all(google_oauth_values):
        services.append(result("Google sign-in", "incomplete", "Google OAuth client ID and secret must both be configured."))
    else:
        started = time.perf_counter()
        try:
            response = httpx.get("https://accounts.google.com/.well-known/openid-configuration", timeout=8)
            if response.is_success:
                services.append(result("Google sign-in", "healthy",
                                       "Google OAuth service is reachable; client credentials are validated during sign-in.",
                                       started, response.status_code))
            else:
                services.append(result("Google sign-in", "unavailable",
                                       f"Google OAuth discovery check failed (HTTP {response.status_code}).",
                                       started, response.status_code))
        except httpx.HTTPError:
            services.append(result("Google sign-in", "unavailable", "Could not reach Google OAuth.", started))

    return {"services": services}


def _system_storage(db: Session):
    """Report provider capacity and the app's submitted report and image totals."""
    def folder_size(folder):
        if not folder.exists():
            return 0
        total = 0
        for path in folder.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink():
                    total += path.stat().st_size
            except OSError:
                continue
        return total

    uploads = folder_size(config.UPLOAD_DIR)
    reports = folder_size(config.REPORTS_DIR)
    submitted_report_count = (db.scalar(select(func.count(Report.id))) or 0) + \
        (db.scalar(select(func.count(Concern.id))) or 0)
    total_users = db.scalar(select(func.count(User.id)).where(User.deleted_at.is_(None))) or 0
    image_names = set()
    for model in (Report, Concern):
        for column in (model.image_filename, model.resolution_image_filename):
            image_names.update(name for name in db.scalars(
                select(column).where(column.is_not(None))) if name)

    report_image_bytes = None
    if image_names:
        local_sizes = {}
        for name in image_names:
            try:
                local_path = config.UPLOAD_DIR / name
                if local_path.is_file():
                    local_sizes[name] = local_path.stat().st_size
            except OSError:
                pass
        if all((config.CLOUDINARY_CLOUD_NAME, config.CLOUDINARY_API_KEY,
                config.CLOUDINARY_API_SECRET)):
            import time
            cached_images = getattr(_system_storage, "_cloudinary_report_images_cache", None)
            if cached_images and time.monotonic() - cached_images[0] < 300:
                cloudinary_image_sizes = cached_images[1]
            else:
                try:
                    import cloudinary.api
                    upload_service._cloudinary()
                    cloudinary_image_sizes = {}
                    cursor = None
                    while True:
                        options = {"resource_type": "image", "type": "authenticated",
                                   "max_results": 500}
                        if cursor:
                            options["next_cursor"] = cursor
                        page = cloudinary.api.resources(**options)
                        cloudinary_image_sizes.update({
                            item.get("public_id"): int(item.get("bytes") or 0)
                            for item in page.get("resources", []) if item.get("public_id")
                        })
                        cursor = page.get("next_cursor")
                        if not cursor:
                            break
                    _system_storage._cloudinary_report_images_cache = (time.monotonic(), cloudinary_image_sizes)
                except Exception:
                    cloudinary_image_sizes = None
            if cloudinary_image_sizes is not None:
                report_image_bytes = sum(
                    cloudinary_image_sizes.get(name.rsplit(".", 1)[0], local_sizes.get(name, 0))
                    for name in image_names)
        else:
            report_image_bytes = sum(local_sizes.values())
    else:
        report_image_bytes = 0
    cloud_storage_configured = all((config.CLOUDINARY_CLOUD_NAME, config.CLOUDINARY_API_KEY,
                                    config.CLOUDINARY_API_SECRET))
    cloudinary_usage = {"configured": cloud_storage_configured, "used_bytes": None,
                        "limit_bytes": None, "status": "not_configured", "checked_at": None}
    # Cloudinary's Admin API is rate limited. Cache its usage response for five minutes
    # instead of issuing a provider request on every dashboard refresh.
    import time
    cached = getattr(_system_storage, "_cloudinary_usage_cache", None)
    if cloud_storage_configured and cached and time.monotonic() - cached[0] < 300:
        cloudinary_usage = cached[1]
    elif cloud_storage_configured:
        try:
            import cloudinary.api
            upload_service._cloudinary()
            usage = cloudinary.api.usage()
            storage_usage = usage.get("storage") or {}
            used = storage_usage.get("usage")
            limit = storage_usage.get("limit")
            # Some Cloudinary plans return zero for storage usage even when the
            # product environment contains assets. Sum the sizes from the Admin API
            # as a fallback so the dashboard doesn't report a false empty account.
            if not used:
                resource_bytes = 0
                for resource_type in ("image", "video", "raw"):
                    # Our app stores report photos as authenticated assets; query
                    # each delivery type because the Admin API defaults to "upload".
                    for delivery_type in ("upload", "private", "authenticated"):
                        cursor = None
                        while True:
                            options = {"resource_type": resource_type, "type": delivery_type,
                                       "max_results": 500}
                            if cursor:
                                options["next_cursor"] = cursor
                            page = cloudinary.api.resources(**options)
                            resource_bytes += sum(int(item.get("bytes") or 0)
                                                  for item in page.get("resources", []))
                            cursor = page.get("next_cursor")
                            if not cursor:
                                break
                if resource_bytes:
                    used = resource_bytes
            limit = limit or config.CLOUDINARY_STORAGE_LIMIT_BYTES
            cloudinary_usage = {
                "configured": True,
                "used_bytes": int(used) if used is not None else None,
                "limit_bytes": int(limit) if limit not in (None, 0) else None,
                "status": "available" if used is not None else "unavailable",
                "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        except Exception:
            cloudinary_usage = {"configured": True, "used_bytes": None, "limit_bytes": None,
                                "status": "unavailable", "checked_at": None}
        _system_storage._cloudinary_usage_cache = (time.monotonic(), cloudinary_usage)
    database_bytes = None
    registration_db_file_bytes = None
    registration_file_count = 0
    registration_offloaded_count = 0
    try:
        if db.bind.dialect.name == "postgresql":
            database_bytes = int(db.execute(text(
                "SELECT COALESCE(SUM(pg_database_size(datname)), 0) FROM pg_database"
            )).scalar_one())
        elif db.bind.dialect.name == "sqlite":
            db_path = db.bind.url.database
            if db_path and db_path != ":memory:":
                from pathlib import Path
                database_bytes = Path(db_path).stat().st_size
        if db.bind.dialect.name in ("postgresql", "sqlite"):
            byte_length = "pg_column_size" if db.bind.dialect.name == "postgresql" else "length"
            private_columns = ("verification_document", "verification_cor_document",
                               "verification_id_back_document", "face_image", "face_scan_pdf")
            sizes = " + ".join(f"COALESCE({byte_length}({name}), 0)" for name in private_columns)
            key_columns = ("verification_document_storage_key", "verification_cor_storage_key",
                           "verification_id_back_storage_key", "face_image_storage_key",
                           "face_scan_pdf_storage_key")
            count_expr = " + ".join(f"CASE WHEN {name} IS NOT NULL THEN 1 ELSE 0 END" for name in key_columns)
            totals = db.execute(text(
                f"SELECT COALESCE(SUM({sizes}),0), COALESCE(SUM({count_expr}),0) FROM users"
            )).one()
            registration_db_file_bytes = int(totals[0] or 0)
            registration_offloaded_count = int(totals[1] or 0)
            registration_file_count = int(db.execute(text(
                "SELECT COALESCE(SUM(" + " + ".join(
                    f"CASE WHEN {name} IS NOT NULL OR {blob} IS NOT NULL THEN 1 ELSE 0 END"
                    for name, blob in zip(key_columns, private_columns)) + "),0) FROM users"
            )).scalar_one())
    except Exception:
        database_bytes = None
    try:
        disk = shutil.disk_usage(config.UPLOAD_DIR if config.UPLOAD_DIR.exists() else config.BACKEND_DIR)
        disk_total, disk_used, disk_free = disk.total, disk.used, disk.free
    except OSError:
        disk_total = disk_used = disk_free = None
    return {
        "uploads_bytes": uploads,
        "generated_files_bytes": reports,
        "submitted_report_count": submitted_report_count,
        "report_image_count": len(image_names),
        "report_image_bytes": report_image_bytes,
        "report_image_limit_bytes": 1024 ** 3,
        "total_users": total_users,
        "database_bytes": database_bytes,
        "is_neon": bool(engine.url.host and "neon.tech" in engine.url.host.lower()),
        "neon_storage_limit_bytes": config.NEON_STORAGE_LIMIT_BYTES or None,
        "cloudinary_usage": cloudinary_usage,
        "registration_database_file_bytes": registration_db_file_bytes,
        "registration_file_count": registration_file_count,
        "registration_offloaded_file_count": registration_offloaded_count,
        "disk_total_bytes": disk_total,
        "disk_used_bytes": disk_used,
        "disk_free_bytes": disk_free,
        "cloud_storage_configured": cloud_storage_configured,
        "cloud_storage_note": ("New registration evidence and report photos use private Cloudinary storage. Older registration files stay in Neon until migrated and purged; remote usage is not included in local disk totals." if cloud_storage_configured else "Cloudinary is not configured. Registration evidence currently uses database storage; configure Cloudinary and REGISTRATION_STORAGE_REQUIRED=true to prevent new files from using Neon."),
    }


@router.get("/system/admins")
def system_admin_accounts(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.role.in_(("admin", "super_admin")))
                      .order_by(User.role, User.name)).all()
    return {"rows": [{"id": row.id, "name": row.name, "email": row.email,
                       "department": row.department, "role": row.role,
                       "is_allowlisted_admin": is_admin_email(row.email),
                       "deleted_at": row.deleted_at, "is_active": row.is_active,
                       "approval_status": row.approval_status} for row in rows]}


class CreateAdminBody(BaseModel):
    name: str = ""
    email: str = ""
    password: str = ""


@router.post("/system/admins")
def create_admin_account(body: CreateAdminBody, me: CurrentUser = Depends(super_admin_required),
                         db: Session = Depends(get_db)):
    name = common.clean_text(body.name, "Name", 120)
    email = body.email.strip().lower()
    if (len(email) > 255 or any(character.isspace() for character in email)
            or email.count("@") != 1 or not is_nemsu_email(email)):
        raise ValidationError(f"Enter an email address at @{config.ALLOWED_DOMAIN}.")
    if user_service.get_by_email(db, email):
        raise ValidationError("An account already exists for that email.")
    row = User(google_id="admin-provisioned:" + email, name=name, email=email, role="admin",
               approval_status="Approved", registration_type="admin", is_active=True,
               created_at=common.now(), last_login=common.now())
    db.add(row)
    db.flush()
    from app.services import admin_auth_service
    admin_auth_service.set_password(db, email, body.password, commit=False)
    db.add(AdminActivityLog(actor_email=me.email, action="admin_account_created", target_email=email,
                            details="Created report-manager account with password login enabled.", created_at=common.now()))
    db.commit()
    return {"success": True, "message": f"Admin account created for {email}. Password sign-in: {config.ADMIN_LOGIN_URL}"}


@router.delete("/system/admins/{user_id}")
def delete_admin_account(user_id: int, me: CurrentUser = Depends(super_admin_required),
                         db: Session = Depends(get_db)):
    target = user_service.get_user(db, user_id)
    if (target is None or target.role != "admin" or target.id == me.id
            or is_admin_email(target.email)
            or not user_service.soft_delete_admin_account(db, user_id)):
        raise ValidationError("That administrator is protected, missing, or cannot be deleted.")
    db.add(AdminActivityLog(actor_email=me.email, action="admin_account_deleted", target_email=target.email,
                            details="Account disabled; scheduled for deletion after the retention period.",
                            created_at=common.now()))
    db.commit()
    return {"success": True, "message": f"Admin account {target.email} disabled and scheduled for deletion."}


class DepartmentBody(BaseModel):
    name: str = ""
    office: str = ""


@router.post("/system/departments")
def add_department(body: DepartmentBody, me: CurrentUser = Depends(super_admin_required),
                   db: Session = Depends(get_db)):
    name = body.name.strip()[:120]
    office = body.office.strip()[:160] or None
    if len(name) < 2:
        raise ValidationError("Enter a department name.")
    exists = db.scalars(select(CampusDepartment).where(CampusDepartment.name.ilike(name))).first()
    if exists:
        raise ValidationError("That department is already listed.")
    row = CampusDepartment(name=name, office=office)
    db.add(row)
    db.flush()
    db.add(AdminActivityLog(actor_email=me.email, action="department_added", target_email=None,
                            details=f"Added {name}" + (f" ({office})" if office else ""), created_at=common.now()))
    db.commit()
    return {"success": True, "message": "Department added."}


@router.delete("/system/departments/{department_id}")
def delete_department(department_id: int, me: CurrentUser = Depends(super_admin_required),
                      db: Session = Depends(get_db)):
    row = db.get(CampusDepartment, department_id)
    if row is None:
        raise ValidationError("Department not found.")
    name = row.name
    db.delete(row)
    db.add(AdminActivityLog(actor_email=me.email, action="department_removed", details=f"Removed {name}",
                            created_at=common.now()))
    db.commit()
    return {"success": True, "message": "Department removed."}


class ProviderBody(BaseModel):
    enabled: bool = True


@router.post("/system/ai-provider/{provider}/health")
def check_ai_provider_health(provider: str, me: CurrentUser = Depends(super_admin_required)):
    from app.model import systemAi
    if provider not in systemAi.PROVIDER_ORDER:
        raise ValidationError("Unknown AI provider.")
    return systemAi.check_provider_health(provider)


@router.post("/system/ai-provider/{provider}")
def update_ai_provider(provider: str, body: ProviderBody, me: CurrentUser = Depends(super_admin_required),
                       db: Session = Depends(get_db)):
    from app.model import systemAi
    if provider not in systemAi.PROVIDER_ORDER:
        raise ValidationError("Unknown AI provider.")
    setting = db.get(AIProviderSetting, provider)
    if setting is None:
        setting = AIProviderSetting(provider=provider, enabled=body.enabled)
        db.add(setting)
    else:
        setting.enabled = body.enabled
    db.add(AdminActivityLog(actor_email=me.email, action="ai_provider_enabled" if body.enabled else "ai_provider_disabled",
                            details=provider, created_at=common.now()))
    db.commit()
    systemAi.set_provider_enabled(provider, body.enabled)
    return {"success": True, "message": f"{provider} {'enabled' if body.enabled else 'disabled'}."}


@router.get("/help-messages")
@router.get("/registration-help", include_in_schema=False)
def registration_help_inbox(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    return {"rows": registration_help_service.list_messages(db)}


@router.post("/help-messages/{message_id}/resolve")
@router.post("/registration-help/{message_id}/resolve", include_in_schema=False)
def registration_help_resolve(message_id: int, _me: CurrentUser = Depends(super_admin_required),
                              db: Session = Depends(get_db)):
    if not registration_help_service.resolve_message(db, message_id):
        raise ValidationError("That message is missing or already resolved.")
    return {"success": True, "message": "Applicant message marked as resolved."}


# ------------------------------------------------------ rooms / campus
ROOM_FIELDS = [["room_id", "Room ID", True], ["name", "Name", True],
               ["department", "Department", False, "select", []],
               ["building", "Building", False, "select", []],
               ["floor", "Floor", False, "select", ["1st floor", "2nd floor", "3rd floor"]],
               ["room_type", "Type", False, "select", [
                   "Classroom", "Lecture Room", "Lecture Hall", "Seminar Room", "Tutorial Room",
                   "Computer Laboratory", "Science Laboratory", "Biology Laboratory",
                   "Chemistry Laboratory", "Physics Laboratory", "Research Laboratory",
                   "Language Laboratory", "Engineering Laboratory",
                   "Library", "Reading Room", "Study Room",
                   "Faculty Office", "Department Office", "Dean's Office",
                   "Administrative Office", "Registrar's Office", "Guidance/Counseling Office",
                   "Conference Room", "Meeting Room", "Auditorium", "Multi-purpose Hall",
                   "Gymnasium", "Canteen/Cafeteria", "Clinic", "Restroom",
                   "Storage Room", "Supply Room", "Maintenance/Repair Room", "Server Room",
                   "Service Center", "Moot Court", "Other",
               ]],
               ["capacity", "Capacity", False, "select", ["1-10", "11-20", "21-30", "31-40", "40-50", "51-100", "100+" ]],
               ["equipment", "Equipment", False, "multiselect", [
                   "Chairs", "Student Desks", "Teacher's Desk", "Tables", "Podium",
                   "Whiteboard", "Chalkboard", "Projector", "Projector Screen",
                   "Computers", "Laptops", "TV Screen", "Smart Board", "Printer", "Scanner",
                   "Air Conditioning", "Electric Fans", "Sound System", "Speakers", "Microphone",
                   "Wi-Fi Router", "Laboratory Equipment", "Bookshelves", "Storage Cabinets",
                   "Clock", "Curtains/Blinds", "Fire Extinguisher", "First Aid Kit", "None", "Other",
               ]],
               ["status", "Availability", False, "select", ["Available", "In Use", "Under Maintenance", "Not Available"]],
               ["available_days", "Days Available", False, "multiselect", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Other"]],
               ["available_time", "Available Time", False, "select", ["8:00 AM-12:00 PM", "1:00 PM-5:00 PM", "8:00 AM-5:00 PM", "9:00 AM-6:00 PM", "7:00 AM-4:00 PM", "Other"]]]
CAMPUS_FIELDS = [["topic", "Topic", True], ["keywords", "Keywords (use ; between them)", True],
                 ["answer", "Answer", True]]


@router.get("/rooms")
def rooms(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=250),
          search: str = "", department: str = "", building: str = "",
          _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    rows, total = room_service.list_rooms_page(
        db, page, page_size, search[:120], department[:120], building[:120])
    fields = [field.copy() for field in ROOM_FIELDS]
    department_options = room_service.list_department_options(db)
    next(field for field in fields if field[0] == "department")[4] = department_options
    building_options = room_service.list_building_options(db)
    next(field for field in fields if field[0] == "building")[4] = building_options
    return {"title": "Rooms", "fields": fields, "rows": rows,
            "pagination": {"page": page, "page_size": page_size, "total": total,
                           "pages": max(1, (total + page_size - 1) // page_size)},
            "building_options": building_options,
            "department_options": department_options,
            "empty": "No rooms yet. Add the real rooms so the AI never has to guess."}


@router.post("/rooms")
def rooms_add(body: dict, _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    room_service.add_room(db, _strings(body))
    return {"success": True, "message": "Room added."}


@router.post("/rooms/import")
async def rooms_import(file: UploadFile = File(...), _me: CurrentUser = Depends(super_admin_required),
                       db: Session = Depends(get_db)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise ValidationError("Choose a CSV file.")
    raw = await file.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise ValidationError("The CSV file must be 20 MB or smaller.")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if not reader.fieldnames:
            raise ValidationError("The CSV must include a header row.")
        headers = {header.strip().lower().replace(" ", "_"): header for header in reader.fieldnames if header}
        if "name" not in headers:
            raise ValidationError("CSV must include a name column. Room IDs are generated when omitted.")
        records = []
        for row in reader:
            records.append({key: row.get(original) for key, original in headers.items()})
            if len(records) > 25000:
                raise ValidationError("Import no more than 25,000 rooms at a time.")
        imported = room_service.import_rooms(db, records)
    except UnicodeDecodeError as exc:
        raise ValidationError("The CSV must use UTF-8 encoding.") from exc
    except csv.Error as exc:
        raise ValidationError("The CSV format could not be read.") from exc
    return {"success": True, "message": f"Imported {imported} room rows."}


@router.post("/rooms/import-seed")
def rooms_import_seed(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    imported = room_service.replace_rooms_from_csv(db)
    total = room_service.count_rooms(db)
    message = f"Replaced the room directory with {imported} records from campus_data_migrated.csv."
    return {"success": True, "imported": imported, "total": total, "message": message}


@router.put("/rooms/{row_id}")
def rooms_update(row_id: int, body: dict, _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    room_service.update_room(db, row_id, _strings(body))
    return {"success": True, "message": "Room updated."}


@router.delete("/rooms/{row_id}")
def rooms_delete(row_id: int, _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    room_service.delete_room(db, row_id)
    return {"success": True, "message": "Room deleted."}


@router.get("/campus")
def campus(_me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    return {"title": "Campus Information", "fields": CAMPUS_FIELDS,
            "rows": campus_service.list_info(db), "empty": "No campus information yet."}


@router.post("/campus")
def campus_add(body: dict, _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    campus_service.add_info(db, _strings(body))
    return {"success": True, "message": "Campus information added."}


@router.delete("/campus/{row_id}")
def campus_delete(row_id: int, _me: CurrentUser = Depends(super_admin_required), db: Session = Depends(get_db)):
    campus_service.delete_info(db, row_id)
    return {"success": True, "message": "Campus information deleted."}


# ------------------------------------------------------ announcements
ANNOUNCEMENT_FIELDS = [
    ["title", "Title", True],
    ["category", "Category", True, "select", announcement_service.CATEGORIES],
    ["body", "Message (what NEMSAI tells people)", True, "textarea"],
    ["start_date", "Show from (optional)", False, "date"],
    ["end_date", "Show until (optional)", False, "date"],
]


@router.get("/announcements")
def announcements(db: Session = Depends(get_db)):
    return {"title": "Announcements", "fields": ANNOUNCEMENT_FIELDS,
            "rows": announcement_service.list_all(db),
            "empty": "No announcements yet. Post news, events or champions and the AI will tell users."}


@router.post("/announcements")
def announcements_add(body: dict, me: CurrentUser = Depends(admin_required), db: Session = Depends(get_db)):
    announcement = announcement_service.add_announcement(db, _strings(body), me.name, me.role)
    try:
        result = gmail_notification_service.send_announcement_notification(db, announcement)
    except gmail_notification_service.GmailNotificationError as error:
        print("EMAIL ANNOUNCEMENT ERROR:", repr(error))
        if error.recipient_count:
            message = (f"Announcement posted, but email delivery stopped after "
                       f"{error.delivered_count} of {error.recipient_count} recipients.")
        else:
            message = f"Announcement posted, but email could not be sent: {error}"
        return {"success": True, "message": message}

    if result.status == "not_configured":
        message = "Announcement posted, but email notifications are not configured."
    elif result.status == "no_recipients":
        message = "Announcement posted. There are no active approved users to email."
    else:
        message = f"Announcement posted and emailed to {result.recipient_count} active approved users."
    return {"success": True, "message": message}


@router.delete("/announcements/{row_id}")
def announcements_delete(row_id: int, db: Session = Depends(get_db)):
    announcement_service.delete_announcement(db, row_id)
    return {"success": True, "message": "Announcement deleted."}
