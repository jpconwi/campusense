"""
services/photo_report_service.py - the photo report flow.

  1. analyze()  the student sends a photo (+ optional description). The photo is saved, an unsent
                DRAFT is kept (administrators never see drafts) and the AI checks it.
                The student can answer follow-up questions and check again.
  2. submit()   the draft becomes a normal row in `reports` (source = "photo") that shows up on the
                administrator's dashboard with the photo, the student's own words, the AI notes,
                the category, the location (if given) and the submission details.
  3. verify()   an administrator confirms or rejects the AI findings. Until then they are shown as
                "Unverified".
"""

import json
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import config
from app.models import Concern, PhotoDraft, Report
from app.services import common, image_analysis_service as ias, sentiment_service
from app.services.common import ValidationError, clean_choice_other, clean_date, clean_text, now
from app.services.concern_service import CONCERN_TYPES
from app.services.report_service import REPORT_TYPES
from app.services.pdf_service import ensure_pdf
from app.services.report_service import pdf_path
from app.services.upload_service import delete_image, get_image_path, save_image

VERIFICATION_STATES = ["Unverified", "Confirmed", "Not confirmed"]


def _remove_file(filename):
    delete_image(filename)


def _fields(form):
    """Clean the optional text fields. None = the browser did not send this field (keep old value)."""
    out = {}
    for key, label, size in (("description", "Description", 2000), ("location", "Location", 120),
                             ("noticed_when", "When you noticed it", 120),
                             ("observed_cause", "Cause", 500)):
        if form.get(key) is not None:
            out[key] = clean_text(form.get(key), label, size, required=False)
    return out


def _own_draft(db, user, draft_id):
    draft = db.get(PhotoDraft, draft_id) if draft_id else None
    if draft is None or draft.user_id != user.id:
        raise ValidationError("That photo report was not found. It may have expired - please send the photo again.")
    return draft


def _check(db, draft):
    """Run the AI on the draft and store the result."""
    analysis, provider = ias.analyze(get_image_path(draft.image_filename), draft.description or "",
                                     draft.location or "", draft.noticed_when or "", draft.observed_cause or "")
    draft.analysis = json.dumps(analysis)
    draft.ai_provider = provider
    draft.checks += 1
    draft.updated_at = now()
    db.commit()
    return analysis


def _loaded(draft):
    return json.loads(draft.analysis) if draft.analysis else None


def _response(draft, analysis):
    description = draft.description or ""
    questions = ias.follow_up_questions(analysis, description, draft.location, draft.noticed_when,
                                        draft.observed_cause)
    return {
        "draft_id": draft.id,
        "outcome": ias.outcome(analysis, description),
        "can_submit": ias.can_submit(analysis, description),
        "message": ias.student_message(analysis, description, questions),
        "questions": questions,
        "analysis": ias.public_view(analysis),
        "values": {"description": draft.description or "", "location": draft.location or "",
                   "noticed_when": draft.noticed_when or "", "observed_cause": draft.observed_cause or ""},
        "checks_left": max(0, ias.MAX_CHECKS_PER_DRAFT - draft.checks),
    }


def analyze(db: Session, user, form, image_file, draft_id=None, session_id=None):
    """First check (needs a photo) or a re-check after the student added information (draft_id)."""
    values = _fields(form)
    if draft_id:
        draft = _own_draft(db, user, draft_id)
        if draft.checks >= ias.MAX_CHECKS_PER_DRAFT:
            raise ValidationError("You've checked this photo several times already. "
                                  "Please send the report now, or start a new one.")
    else:
        filename = save_image(image_file)
        if not filename:
            raise ValidationError("Please choose or take a photo first.")
        draft = PhotoDraft(user_id=user.id, image_filename=filename, checks=0,
                           created_at=now(), updated_at=now(), session_id=session_id)
        db.add(draft)
    for key, value in values.items():
        setattr(draft, key, value or None)
    db.commit()
    return _response(draft, _check(db, draft))


def discard(db: Session, user, draft_id):
    draft = _own_draft(db, user, draft_id)
    _remove_file(draft.image_filename)
    db.delete(draft)
    db.commit()


def resume_latest(db: Session, user, session_id=None):
    """Restore the most recent analyzed draft when the chat page is reopened."""
    query = select(PhotoDraft).where(PhotoDraft.user_id == user.id, PhotoDraft.analysis.is_not(None))
    # A stale/orphaned draft can survive older deployments or a failed cleanup. Never
    # reopen a photo that already belongs to a submitted report or concern.
    submitted_report = select(Report.id).where(
        Report.user_id == user.id, Report.source == "photo",
        Report.image_filename == PhotoDraft.image_filename).exists()
    submitted_concern = select(Concern.id).where(
        Concern.user_id == user.id, Concern.source == "photo",
        Concern.image_filename == PhotoDraft.image_filename).exists()
    query = query.where(~submitted_report, ~submitted_concern)
    if session_id:
        query = query.where(PhotoDraft.session_id == session_id)
    draft = db.execute(query.order_by(PhotoDraft.updated_at.desc()).limit(1)).scalar_one_or_none()
    if draft is None:
        return None
    result = _response(draft, _loaded(draft))
    result["image_filename"] = draft.image_filename
    result["session_id"] = draft.session_id
    return result


def submit(db: Session, user, draft_id, form, destination=None):
    draft = _own_draft(db, user, draft_id)
    for key, value in _fields(form).items():
        setattr(draft, key, value or None)
    if not (draft.location or "").strip():
        raise ValidationError("Area / location is required so administrators can find the reported issue.")
    has_pin_input = form.get("latitude") not in (None, "") or form.get("longitude") not in (None, "")
    if draft.location or has_pin_input:
        location, latitude, longitude = common.clean_location_and_coordinates({
            "location": draft.location,
            "latitude": form.get("latitude"),
            "longitude": form.get("longitude"),
        })
    else:
        location = ias.NOT_PROVIDED
        latitude, longitude = None, None
    description = draft.description or ""

    analysis = _loaded(draft)
    stale = analysis is None or analysis.get("description_hash") != ias.description_hash(description)
    if stale and draft.checks < ias.MAX_CHECKS_PER_DRAFT:
        analysis = _check(db, draft)            # the text changed: check the photo against the final text
    elif analysis is None:
        raise ValidationError("Please let me check the photo first.")
    elif stale:
        analysis["description_changed_after_check"] = True

    if not ias.can_submit(analysis, description):
        raise ValidationError("I can't send this yet. Please tell me what you would like to report.")

    state = ias.outcome(analysis, description)
    stamp = now()
    real_text = description.strip()
    mood = sentiment_service.analyze(real_text) if real_text else {"label": "Neutral", "score": 0}
    destination = destination or analysis.get("destination") or "report"
    if destination not in ("concern", "report"):
        raise ValidationError("Choose whether this should be submitted as a concern or a report.")
    room = clean_text(form.get("room"), "Room", 60, required=False)
    report_area = clean_text(form.get("area"), "Area", 120, required=False)
    requested_report_type = (form.get("report_type") or "").strip()
    requested_concern_type = (form.get("concern_type") or "").strip()
    # Keep the AI's recommendation and record the user's final choice separately.
    analysis["user_selected_destination"] = destination
    if destination == "concern":
        concern_type = (clean_choice_other(form, "concern_type", "Concern type", CONCERN_TYPES)
                        if requested_concern_type else
                        {"Equipment": "Equipment", "Cleanliness": "Cleanliness",
                         "Safety": "Safety"}.get(analysis.get("category"), "Building / Structure"))
        concern_date = clean_date(form.get("concern_date"), "Date", allow_future=False) if form.get("concern_date") else stamp.date()
        concern = Concern(
            user_id=user.id, reporter_name=user.name, reporter_email=user.email,
            location=location,
            latitude=latitude, longitude=longitude, room=room, concern_type=concern_type,
            description=real_text or ias.NO_DESCRIPTION, concern_date=concern_date,
            image_filename=draft.image_filename, status="Pending", sentiment=mood["label"],
            sentiment_score=mood["score"], created_at=stamp, updated_at=stamp,
            source="photo", ai_status=analysis.get("status"), ai_analysis=json.dumps(analysis),
            ai_provider=draft.ai_provider, noticed_when=draft.noticed_when,
            observed_cause=draft.observed_cause)
        db.add(concern)
        # Remove every draft row tied to this uploaded file, including stale duplicates.
        db.execute(delete(PhotoDraft).where(PhotoDraft.user_id == user.id,
                                            PhotoDraft.image_filename == draft.image_filename))
        db.commit()
        return common.get_row(db, "concerns", concern.id)

    report_type = (clean_choice_other(form, "report_type", "Report type", REPORT_TYPES)
                   if requested_report_type else
                   (analysis["category"] if state == "issue" else "Other"))
    report_date = clean_date(form.get("report_date"), "Date", allow_future=False) if form.get("report_date") else stamp.date()
    report = Report(
        user_id=user.id, reporter_name=user.name, reporter_email=user.email,
        location=location,
        latitude=latitude, longitude=longitude,
        area=report_area, room=room, report_type=report_type,
        description=real_text or ias.NO_DESCRIPTION, report_date=report_date,
        image_filename=draft.image_filename, status="Pending",
        sentiment=mood["label"], sentiment_score=mood["score"], created_at=stamp, updated_at=stamp,
        source="photo", ai_status=analysis.get("status"), ai_analysis=json.dumps(analysis),
        ai_provider=draft.ai_provider, urgent=bool(analysis.get("urgent")),
        noticed_when=draft.noticed_when, observed_cause=draft.observed_cause, verification="Unverified")
    db.add(report)
    db.execute(delete(PhotoDraft).where(PhotoDraft.user_id == user.id,
                                        PhotoDraft.image_filename == draft.image_filename))
    db.commit()

    row = common.get_row(db, "reports", report.id)
    try:
        ensure_pdf("reports", row, pdf_path(report.id))
    except Exception as error:                  # the PDF is a bonus, never lose the report
        print("PHOTO REPORT PDF ERROR:", repr(error)[:200])
    return row


def purge_old_drafts(db: Session):
    limit = now() - timedelta(hours=config.PHOTO_DRAFT_HOURS)
    old = db.execute(select(PhotoDraft).where(PhotoDraft.updated_at < limit)).scalars().all()
    for draft in old:
        _remove_file(draft.image_filename)
    if old:
        db.execute(delete(PhotoDraft).where(PhotoDraft.id.in_([d.id for d in old])))
        db.commit()
    return len(old)


def purge_old_drafts_safely():
    from app.database import SessionLocal
    try:
        with SessionLocal() as db:
            purge_old_drafts(db)
    except Exception as error:                  # pragma: no cover
        print("PHOTO DRAFT CLEANUP ERROR:", repr(error))


# ---------------------------------------------------------------- administrators
def verify(db: Session, admin, report_id, verification, note=""):
    if verification not in VERIFICATION_STATES:
        raise ValidationError("Invalid verification.")
    row = db.get(Report, report_id)
    if row is None or row.source != "photo":
        raise ValidationError("Photo report not found.")
    row.verification = verification
    row.verification_note = clean_text(note, "Note", 500, required=False) or None
    row.verified_by = admin.email if verification != "Unverified" else None
    row.verified_at = now() if verification != "Unverified" else None
    row.updated_at = now()
    db.commit()


def verify_concern(db: Session, admin, concern_id, verification, note=""):
    if verification not in VERIFICATION_STATES:
        raise ValidationError("Invalid verification.")
    row = db.get(Concern, concern_id)
    if row is None or row.source != "photo":
        raise ValidationError("Photo concern not found.")
    row.verification = verification
    row.verification_note = clean_text(note, "Note", 500, required=False) or None
    row.verified_by = admin.email if verification != "Unverified" else None
    row.verified_at = now() if verification != "Unverified" else None
    row.updated_at = now()
    db.commit()


def for_admin(row):
    """Row dict for the admin pages: the AI JSON becomes a real object under row["ai"]."""
    data = dict(row)
    raw = data.pop("ai_analysis", None)
    try:
        data["ai"] = json.loads(raw) if raw else None
    except ValueError:
        data["ai"] = None
    return data


def for_student(row):
    """Rows shown to the student who sent them: no administrator notes, no raw AI data."""
    return {k: v for k, v in row.items()
            if k not in ("ai_analysis", "verification_note", "verified_by", "verified_at", "ai_provider",
                         "workflow_review", "workflow_review_note", "workflow_reviewed_by",
                         "workflow_reviewed_at", "assigned_admin_email")}
