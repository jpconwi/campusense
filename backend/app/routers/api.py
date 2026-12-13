"""routers/api.py - JSON endpoints used by the chat window, the forms and the list pages."""

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict, deque
from typing import Optional

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import config
from app.ai.ai_engine import ask_ai
from app.ai.language import SURIGAONON_HINTS, normalize_speech
from app.database import get_db
from app.models import PhotoDraft, User, UserDailyActivity, UserPresence
from app.security import CurrentUser, csrf_protect, login_required, role_required
from app.services import (announcement_service, chat_history_service, common, concern_service, feedback_service,
                          pdf_service, photo_report_service, report_service, reservation_service, room_service)
from app.services import gmail_notification_service, upload_service

router = APIRouter(prefix="/api", tags=["api"], dependencies=[Depends(csrf_protect)])
ACTIVITY_TIMEZONE = timezone(timedelta(hours=8), "Asia/Manila")


@router.post("/voice/transcribe")
async def transcribe_voice(audio: UploadFile = File(...), language: str = Form("mixed"),
                           user: CurrentUser = Depends(login_required)):
    """Transcribe short Filipino/Bisaya/mixed voice notes without saving the audio locally."""
    if not config.GROQ_API_KEY:
        raise HTTPException(503, "Automatic voice transcription is not configured yet. Please type your message instead.")
    if _too_many(("voice", user.id), limit=15):
        raise HTTPException(429, "Too many voice requests. Please wait a moment and try again.")
    content_type = (audio.content_type or "").split(";", 1)[0].lower()
    extensions = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a",
                  "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}
    extension = extensions.get(content_type)
    if not extension:
        raise HTTPException(415, "This browser's audio format is not supported. Please try another browser.")
    audio_bytes = await audio.read(8 * 1024 * 1024 + 1)
    if not audio_bytes:
        raise HTTPException(400, "No speech audio was recorded. Please try again.")
    if len(audio_bytes) > 8 * 1024 * 1024:
        raise HTTPException(413, "That recording is too long. Please record a shorter message.")

    prompts = {
        "mixed": ("Transcribe verbatim in the spoken language; preserve English/Filipino/Bisaya code-switching. "
                  "Write Filipino and Bisaya using the Latin alphabet. Never provide translations, alternatives, "
                  "or phonetic spellings in Japanese, Korean, Chinese, or another script. If the short spoken "
                  "acknowledgment sounds like 'see-geh', write exactly 'sige'. Do not guess. Surigaonon spellings: "
                  + SURIGAONON_HINTS + "."),
        "fil": "Transcribe in natural Filipino or Tagalog exactly as spoken. Preserve English campus terms and code-switching. Do not translate.",
        "ceb": "Isulat ang gisulti sa natural nga Cebuano/Bisaya. Ibilin ang English campus terms ug code-switching. Ayaw hubara ngadto sa laing pinulongan.",
        "taglish": "Transcribe natural Taglish exactly as spoken, preserving Filipino and English code-switching. Do not translate.",
        "bislish": "Transcribe natural Bislish/Cebuano-English exactly as spoken. Preserve Cebuano and English code-switching. Do not translate.",
    }
    prompt = prompts.get(language, "Transcribe verbatim in the spoken language. Preserve code-switching; do not translate or guess.")
    prompt += " Campus names: NEMSU, Tandag, CITE, Computer Science."
    # Groq's transcription endpoint rejects prompts longer than 896 characters.
    # The complete glossary still feeds language detection; only the speech hint
    # is shortened here to fit the provider's limit.
    if len(prompt) > 896:
        prompt = prompt[:896].rsplit(" ", 1)[0]
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25, connect=5)) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                data={
                    "model": config.GROQ_STT_MODEL,
                    "response_format": "json",
                    "temperature": 0.0,
                    "prompt": prompt,
                },
                files={"file": (f"voice.{extension}", audio_bytes, content_type)},
            )
            response.raise_for_status()
            text = normalize_speech(str(response.json().get("text") or "").strip())
    except httpx.TimeoutException:
        raise HTTPException(504, "Voice transcription took too long. Please try again or type your message.")
    except httpx.HTTPStatusError as error:
        print("VOICE TRANSCRIPTION PROVIDER ERROR:", error.response.status_code, error.response.text[:250])
        raise HTTPException(502, "Voice transcription is temporarily unavailable. Please try again or type your message.")
    except Exception as error:
        print("VOICE TRANSCRIPTION ERROR:", repr(error)[:250])
        raise HTTPException(502, "Voice transcription is temporarily unavailable. Please try again or type your message.")
    if not text:
        raise HTTPException(422, "No speech was recognized. Please try again.")
    return {"text": text[:2000]}


@router.post("/activity/heartbeat")
def activity_heartbeat(user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    """Record foreground use, counting only short gaps between heartbeats as active time."""
    now_aware = datetime.now(timezone.utc).replace(microsecond=0)
    now = now_aware.replace(tzinfo=None)  # persisted timestamps are UTC without a tzinfo
    # Lock the parent row because concurrent first heartbeats have no presence row to lock yet.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    presence = db.get(UserPresence, user.id)
    if presence is None:
        presence = UserPresence(user_id=user.id, last_seen_at=now)
        db.add(presence)
    else:
        previous = presence.last_seen_at
        gap = int((now - previous).total_seconds())
        # Heartbeats run once a minute. A longer gap means the app was backgrounded/offline.
        if 0 < gap <= 120:
            start = previous.replace(tzinfo=timezone.utc).astimezone(ACTIVITY_TIMEZONE)
            end = now_aware.astimezone(ACTIVITY_TIMEZONE)
            while start.date() < end.date():
                midnight = datetime.combine(start.date() + timedelta(days=1), datetime.min.time(), ACTIVITY_TIMEZONE)
                seconds = int((midnight - start).total_seconds())
                _add_activity_seconds(db, user.id, start.date(), seconds)
                start = midnight
            _add_activity_seconds(db, user.id, start.date(), int((end - start).total_seconds()))
        presence.last_seen_at = now
    db.commit()
    return {"success": True, "last_seen_at": now.isoformat()}


@router.post("/activity/offline")
def activity_offline(user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    """Record the last foreground activity when a user signs out."""
    presence = db.get(UserPresence, user.id)
    if presence is not None:
        presence.last_seen_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        db.commit()
    return {"success": True}


def _add_activity_seconds(db: Session, user_id: int, day: date, seconds: int):
    if seconds <= 0:
        return
    row = db.get(UserDailyActivity, (user_id, day))
    if row is None:
        db.add(UserDailyActivity(user_id=user_id, activity_date=day, active_seconds=seconds))
    else:
        row.active_seconds += seconds

USER_KINDS = {
    "concerns": {"title": "My Concerns", "form": "concern", "image": True,
                 "intro": "Report broken equipment or facility problems. You can follow the status here."},
    "reports": {"title": "My Reports", "form": "report", "image": True,
                "intro": "Submit campus reports and follow their status."},
    "feedback": {"title": "My Feedback", "form": "feedback", "image": False,
                 "intro": "Track the status of your campus feedback, suggestions, and technical reports."},
    "reservations": {"title": "Reservations", "form": "reservation", "image": False,
                     "intro": "Request a room or facility. A request stays Pending until an administrator approves it."},
}
PDF_KINDS = ("concerns", "reports", "feedback")

NO_STUDENT_RESERVATION = "Only instructors and faculty can reserve rooms or facilities."


def instructor_for_reservation(user: CurrentUser = Depends(login_required)) -> CurrentUser:
    """Reservations are for instructors / faculty only. Students get a clear message."""
    if user.role != "instructor":
        raise HTTPException(403, NO_STUDENT_RESERVATION)
    return user

# very small rate limit so nobody can drain the AI quota: 20 questions / minute
_recent = defaultdict(deque)


def _too_many(user_id, limit=20, window=60):  # user_id may also be a tuple such as ("photo", 5)
    now = time.time()
    q = _recent[user_id]
    while q and now - q[0] > window:
        q.popleft()
    if not q:
        del _recent[user_id]
        q = _recent[user_id]
    if len(q) >= limit:
        return True
    q.append(now)
    return False


def _ok(row, message, pdf_kind=None, notification=None):
    if notification is not None:
        message += gmail_notification_service.notification_notice(notification)
    data = {"success": True, "message": message, "id": row["id"], "status": row["status"],
            "submitted_at": row.get("created_at", row.get("submitted_at"))}
    if row.get("destination"):
        data["destination"] = row["destination"]
    if pdf_kind:
        data["pdf_url"] = f"/api/pdf/{pdf_kind}/{row['id']}"
    return data


# ------------------------------------------------------------------- chat
class AskBody(BaseModel):
    question: str = ""
    session_id: Optional[int] = None          # the saved chat this question belongs to


@router.post("/ask")
def ask(body: AskBody, user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Question is required.")
    if _too_many(user.id):
        raise HTTPException(429, "Please wait a moment before asking again.")
    try:
        earlier = chat_history_service.recent_questions(db, user.id, body.session_id)
        conversation = chat_history_service.recent_messages(db, user.id, body.session_id)
        answer = ask_ai(db, question, user, earlier=earlier, conversation=conversation)
    except Exception as error:               # never leak details to the browser
        print("AI ERROR:", repr(error))
        raise HTTPException(500, "Something went wrong. Please try again.")
    try:                                      # saving history must never break the chat
        answer["session_id"] = chat_history_service.save_exchange(
            db, user.id, body.session_id, question, answer)
    except Exception as error:
        db.rollback()
        print("CHAT HISTORY ERROR:", repr(error))
    return answer


# ----------------------------------------------------------- chat history
@router.get("/chats")
def chat_list(user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    return {"chats": chat_history_service.list_chats(db, user.id),
            "keep_days": config.CHAT_HISTORY_DAYS}


@router.get("/chats/{chat_id}")
def chat_open(chat_id: int, user: CurrentUser = Depends(login_required),
              db: Session = Depends(get_db)):
    return chat_history_service.get_chat(db, user.id, chat_id)


@router.delete("/chats/{chat_id}")
def chat_delete(chat_id: int, user: CurrentUser = Depends(login_required),
                db: Session = Depends(get_db)):
    chat_history_service.delete_chat(db, user.id, chat_id)
    return {"success": True}


@router.delete("/chats")
def chat_delete_all(user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    chat_history_service.delete_all(db, user.id)
    return {"success": True}


# ------------------------------------------------------------------ forms
@router.post("/concerns")
def submit_concern(
        location: str = Form(""), room: str = Form(""), concern_type: str = Form(""),
        concern_type_other: str = Form(""),
        latitude: str = Form(""), longitude: str = Form(""),
        description: str = Form(""), concern_date: str = Form(""),
        image: Optional[UploadFile] = File(None),
        user: CurrentUser = Depends(role_required("student", "instructor")),
        db: Session = Depends(get_db)):
    form = {"location": location, "room": room, "concern_type": concern_type,
            "concern_type_other": concern_type_other, "latitude": latitude, "longitude": longitude,
            "description": description, "concern_date": concern_date}
    row = concern_service.create_concern(db, user, form, image)
    return _ok(row, "Your concern has been submitted. Its status is Pending.", "concerns")


@router.post("/reports")
def submit_report(
        location: str = Form(""), area: str = Form(""), room: str = Form(""),
        report_type: str = Form(""), report_type_other: str = Form(""),
        latitude: str = Form(""), longitude: str = Form(""),
        description: str = Form(""), report_date: str = Form(""),
        image: Optional[UploadFile] = File(None),
        user: CurrentUser = Depends(role_required("student", "instructor")),
        db: Session = Depends(get_db)):
    form = {"location": location, "area": area, "room": room, "report_type": report_type,
            "report_type_other": report_type_other, "latitude": latitude, "longitude": longitude,
            "description": description, "report_date": report_date}
    row = report_service.create_report(db, user, form, image)
    return _ok(row, "Your report has been submitted. Its status is Pending.", "reports")


@router.post("/feedback")
def submit_feedback(
        area: str = Form(""), feedback_scope: str = Form(""),
        feedback_type: str = Form(""), feedback_type_other: str = Form(""),
        message: str = Form(""), feedback_date: str = Form(""),
        user: CurrentUser = Depends(role_required("student", "instructor")),
        db: Session = Depends(get_db)):
    form = {"area": area, "feedback_scope": feedback_scope, "feedback_type": feedback_type,
            "feedback_type_other": feedback_type_other, "message": message,
            "feedback_date": feedback_date}
    row = feedback_service.create_feedback(db, user, form)
    notification = gmail_notification_service.notify_feedback_submission(
        user.email, row["id"], row["area"], row["feedback_type"])
    destination = "campus administrators" if row["feedback_scope"] == "campus" else "the Super Admin"
    return _ok(row, f"Thank you! Your feedback was sent to {destination}.", "feedback", notification)


@router.post("/reservations")
def submit_reservation(
        facility: str = Form(""), purpose: str = Form(""), reservation_date: str = Form(""),
        start_time: str = Form(""), end_time: str = Form(""), additional_info: str = Form(""),
        user: CurrentUser = Depends(instructor_for_reservation),
        db: Session = Depends(get_db)):
    form = {"facility": facility, "purpose": purpose, "reservation_date": reservation_date,
            "start_time": start_time, "end_time": end_time, "additional_info": additional_info}
    row = reservation_service.create_reservation(db, user, form)
    return _ok(row, "Your reservation request was sent. It is Pending until an "
                    "administrator approves it.")


@router.get("/rooms")
def instructor_rooms(user: CurrentUser = Depends(role_required("instructor")),
                     db: Session = Depends(get_db)):
    """Provide instructors with the campus room directory for reservation requests."""
    return {
        "rows": room_service.list_public_rooms(db),
        "department_options": room_service.list_department_options(db),
        "building_options": room_service.list_building_options(db),
    }


# ------------------------------------------------------------ photo reports
@router.post("/reports/photo/analyze")
def photo_analyze(
        image: Optional[UploadFile] = File(None), draft_id: Optional[int] = Form(None),
        description: Optional[str] = Form(None), location: Optional[str] = Form(None),
        noticed_when: Optional[str] = Form(None), observed_cause: Optional[str] = Form(None),
        session_id: Optional[int] = Form(None), save_chat: bool = Form(True),
        user: CurrentUser = Depends(role_required("student", "instructor")),
        db: Session = Depends(get_db)):
    """Send a photo (and optionally a description) for an AI check. Nothing reaches the
    administrators until the student submits."""
    if _too_many(("photo", user.id), limit=6):
        raise HTTPException(429, "Please wait a moment before checking another photo.")
    form = {"description": description, "location": location, "noticed_when": noticed_when,
            "observed_cause": observed_cause}
    result = photo_report_service.analyze(db, user, form, image if not draft_id else None, draft_id, session_id)
    draft = db.get(PhotoDraft, result["draft_id"])
    if draft:
        result["image_filename"] = draft.image_filename
        result["image_url"] = f"/api/uploads/{draft.image_filename}"
    if not draft_id and save_chat:            # keep the first exchange in the chat history
        try:
            asked = "Photo report" + (f": {description.strip()[:120]}" if (description or "").strip() else "")
            result["session_id"] = chat_history_service.save_exchange(
                db, user.id, session_id, asked, {"answer": result["message"]})
            draft = db.get(PhotoDraft, result["draft_id"])
            if draft:
                draft.session_id = result["session_id"]
                db.commit()
        except Exception as error:
            db.rollback()
            print("CHAT HISTORY ERROR:", repr(error))
    return result


@router.get("/reports/photo/drafts/latest")
def photo_resume(response: Response, session_id: Optional[int] = None,
                 user: CurrentUser = Depends(role_required("student", "instructor")),
                 db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    result = photo_report_service.resume_latest(db, user, session_id)
    if result:
        result["image_url"] = f"/api/uploads/{result['image_filename']}"
    return {"draft": result}


@router.post("/reports/photo/{draft_id}/submit")
def photo_submit(
        draft_id: int, background_tasks: BackgroundTasks,
        description: Optional[str] = Form(None), location: Optional[str] = Form(None),
        noticed_when: Optional[str] = Form(None), observed_cause: Optional[str] = Form(None),
        latitude: Optional[str] = Form(None), longitude: Optional[str] = Form(None),
        area: Optional[str] = Form(None), room: Optional[str] = Form(None),
        report_type: Optional[str] = Form(None), report_type_other: Optional[str] = Form(None),
        report_date: Optional[str] = Form(None), concern_type: Optional[str] = Form(None),
        concern_type_other: Optional[str] = Form(None), concern_date: Optional[str] = Form(None),
        destination: Optional[str] = Form(None),
        user: CurrentUser = Depends(role_required("student", "instructor")),
        db: Session = Depends(get_db)):
    if _too_many(("photo", user.id), limit=6):
        raise HTTPException(429, "Please wait a moment and try again.")
    form = {"description": description, "location": location, "noticed_when": noticed_when,
            "observed_cause": observed_cause, "latitude": latitude, "longitude": longitude,
            "area": area, "room": room, "report_type": report_type,
            "report_type_other": report_type_other, "report_date": report_date,
            "concern_type": concern_type, "concern_type_other": concern_type_other,
            "concern_date": concern_date}
    draft = db.get(PhotoDraft, draft_id)
    session_id = draft.session_id if draft and draft.user_id == user.id else None
    row = photo_report_service.submit(db, user, draft_id, form, destination)
    kind = "concerns" if row.get("source") == "photo" and "concern_type" in row else "reports"
    row["destination"] = "concern" if kind == "concerns" else "report"
    if kind == "reports":
        try:
            analysis = json.loads(row.get("ai_analysis") or "null") or {}
        except (TypeError, ValueError):
            analysis = {}
        row["ai"] = analysis
        if row.get("urgent") or analysis.get("severity") == "high":
            background_tasks.add_task(gmail_notification_service.notify_urgent_report, row)
    message = ("Your concern was sent to the administrators." if kind == "concerns"
               else "Your report was sent to the administrators.") + " Its status is Pending."
    if kind == "reports" and row["urgent"]:
        message += " It was marked for priority review. If anyone is in danger, tell campus security or the nearest staff now."
    if session_id:
        try:                                  # keep the submitted state when this chat is reopened
            chat_history_service.save_exchange(
                db, user.id, session_id, "Photo report submitted", {"answer": message})
        except Exception as error:
            db.rollback()
            print("CHAT HISTORY ERROR:", repr(error))
    return _ok(row, message, kind)


@router.delete("/reports/photo/{draft_id}")
def photo_discard(draft_id: int, user: CurrentUser = Depends(role_required("student", "instructor")),
                  db: Session = Depends(get_db)):
    photo_report_service.discard(db, user, draft_id)
    return {"success": True}


# Temporarily disabled: instructor availability and absence API endpoints.
# @router.post("/faculty/submit")
# def submit_faculty(
#         reason: str = Form(""), start_date: str = Form(""), expected_return: str = Form(""),
#         user: CurrentUser = Depends(role_required("instructor")),
#         db: Session = Depends(get_db)):
#     form = {"reason": reason, "start_date": start_date, "expected_return": expected_return}
#     row = faculty_service.create_faculty_report(db, user, form)
#     return {
#         "success": True,
#         "message": "Your faculty report was submitted and is pending administrator review.",
#         "id": row["display_id"], "instructor": row["instructor"], "status": row["review_status"],
#         "availability_status": row["status"],
#         "submitted_at": row["submitted_at"], "expected_return": row["expected_return"],
#         "pdf_url": f"/api/pdf/faculty/{row['id']}",
#     }
#
# @router.post("/faculty/available")
# def mark_available(user: CurrentUser = Depends(role_required("instructor")),
#                    db: Session = Depends(get_db)):
#     changed = faculty_service.mark_available_for_email(db, user.email)
#     return {"success": True, "changed": changed}
#
# @router.get("/faculty/check")
# def check_faculty(name: str = "", user: CurrentUser = Depends(login_required),
#                   db: Session = Depends(get_db)):
#     """Kept from the original app. Reads the table, never asks the AI."""
#     name = name.strip()
#     if not name:
#         raise HTTPException(400, "Instructor name is required.")
#     records = faculty_service.find_current_records(db, name)
#     if not records:
#         return {"available": None, "message": f"I don't have an availability record for {name}."}
#     row = records[0]
#     absent = (row["status"] or "").lower() == "absent"
#     return {
#         "available": not absent, "instructor": row["instructor"],
#         "expected_return": row["expected_return"] if absent else None,
#         "message": faculty_service.availability_reply(db, name),
#     }


# ------------------------------------------- pages for students/instructors
@router.get("/home")
def home(user: CurrentUser = Depends(login_required), db: Session = Depends(get_db)):
    kinds = [k for k in USER_KINDS if k != "reservations" or user.role == "instructor"]
    return {"counts": {k: common.count_rows(db, k, status="Pending", user_id=user.id)
                       for k in kinds}}


@router.get("/me/records/{kind}")
def my_records(kind: str, user: CurrentUser = Depends(role_required("student", "instructor")),
               db: Session = Depends(get_db)):
    if kind not in USER_KINDS:
        raise HTTPException(404, "That page was not found.")
    if kind == "reservations" and user.role != "instructor":
        raise HTTPException(403, NO_STUDENT_RESERVATION)
    rows = common.list_rows(db, kind, user_id=user.id)
    if kind in ("concerns", "reports"):
        assigned_emails = {row["assigned_admin_email"].lower() for row in rows
                           if row.get("assigned_admin_email")}
        if assigned_emails:
            admin_names = {email.lower(): name for email, name in db.execute(
                select(User.email, User.name).where(User.email.in_(assigned_emails))).all()}
            for row in rows:
                email = row.get("assigned_admin_email")
                if email:
                    row["assigned_admin"] = admin_names.get(email.lower()) or email
    if kind == "feedback":
        for row in rows:
            row.pop("forwarded_by", None)
            row.pop("forwarded_at", None)
    return {
        "kind": kind, "spec": USER_KINDS[kind], "pdf": kind in PDF_KINDS,
        "rows": [photo_report_service.for_student({k: v for k, v in r.items() if not k.startswith("sentiment")})
                 for r in rows],       # sentiment + AI notes: admin-only
        "columns": [[h, k] for h, k, private in common.COLUMNS[kind] if not private],
    }


# Temporarily disabled: instructor's personal availability report list.
# @router.get("/me/faculty")
# def my_faculty(user: CurrentUser = Depends(role_required("instructor")),
#                db: Session = Depends(get_db)):
#     return {"rows": faculty_service.records_for_email(db, user.email)}


@router.get("/announcements")
def active_announcements(user: CurrentUser = Depends(login_required),
                         db: Session = Depends(get_db)):
    """Current announcements for every signed-in user (web and mobile app)."""
    return {"rows": [{k: r[k] for k in ("id", "title", "category", "body", "start_date",
                                         "end_date", "created_by_name", "created_by_role")}
                     for r in announcement_service.list_active(db)]}


# ------------------------------------------------------------------ files
# Temporarily disabled: faculty-report ownership checks and PDF access.
# def _owns_faculty_record(user, record):
#     if user.is_admin:
#         return True
#     if record["instructor_email"]:
#         return record["instructor_email"] == user.email.lower()
#     return faculty_service.normalize_text(record["instructor"]) == \
#         faculty_service.normalize_text(user.name)


@router.get("/pdf/{kind}/{record_id}")
def pdf(kind: str, record_id: str, user: CurrentUser = Depends(login_required),
        db: Session = Depends(get_db)):
    """Only the owner (or an admin) can download a PDF."""
    if not record_id.isdigit():
        raise HTTPException(404, "That page was not found.")
    rid = int(record_id)
    # Temporarily disabled: faculty PDF access. Keep the records and generated files.
    # if kind == "faculty":
    #     record = faculty_service.get_record(db, rid)
    #     if record is None or not _owns_faculty_record(user, record):
    #         raise HTTPException(404, "That page was not found.")
    #     path = faculty_service.pdf_path(record["id"])
    #     pdf_service.ensure_pdf("faculty", record, path)
    # else:
    builders = {"concerns": concern_service.pdf_path,
                "reports": report_service.pdf_path,
                "feedback": feedback_service.pdf_path}
    if kind not in builders:
        raise HTTPException(404, "That page was not found.")
    row = common.get_row(db, kind, rid)
    if row is None or (not user.is_admin and row["user_id"] != user.id):
        raise HTTPException(404, "That page was not found.")
    if user.role == "admin" and kind in ("reports", "concerns") and (
            row.get("workflow_review") != "Accepted"
            or (row.get("assigned_admin_email") or "").lower() != user.email.lower()):
        raise HTTPException(404, "That page was not found.")
    if user.role == "admin" and kind == "feedback" and row.get("feedback_scope") != "campus":
        raise HTTPException(404, "That page was not found.")
    path = builders[kind](row["id"])
    include_ai_estimate = bool(user.role == "super_admin" and kind == "reports" and row.get("source") == "photo")
    if kind == "reports" and row.get("source") == "photo":
        # Owner and admin PDFs are separate so admin-only planning estimates can never
        # leak through a shared cached PDF path.
        suffix = "_admin" if user.role == "super_admin" else "_assigned" if user.role == "admin" else "_user"
        path = path.with_name(f"{path.stem}{suffix}{path.suffix}")
    pdf_service.ensure_pdf(kind, row, path, include_ai_estimate=include_ai_estimate)
    return FileResponse(path, media_type="application/pdf")


_IMAGE_NAME = re.compile(r"^[a-f0-9]{32}\.(png|jpg|webp)$")


@router.get("/uploads/{filename}")
def upload(filename: str, user: CurrentUser = Depends(login_required),
           db: Session = Depends(get_db)):
    """Uploaded images are private: owner or admin only."""
    if _IMAGE_NAME.match(filename):
        for table in ("concerns", "reports"):
            model = common.MODELS[table]
            record = db.scalars(select(model).where(or_(
                model.image_filename == filename,
                model.resolution_image_filename == filename)).limit(1)).first()
            if record is not None:
                allowed_admin = user.role == "super_admin"
                if user.role == "admin":
                    allowed_admin = bool(record and record.workflow_review == "Accepted"
                                         and (record.assigned_admin_email or "").lower() == user.email.lower())
                if allowed_admin or record.user_id == user.id:
                    image_data, content_type = upload_service.get_image(filename)
                    if image_data is not None:
                        return Response(image_data, media_type=content_type,
                                        headers={"Cache-Control": "private, max-age=300"})
                break
        else:
            draft_owner = db.execute(select(PhotoDraft.user_id).where(
                PhotoDraft.image_filename == filename).limit(1)).scalar_one_or_none()
            if draft_owner is not None and draft_owner == user.id:
                image_data, content_type = upload_service.get_image(filename)
                if image_data is not None:
                    return Response(image_data, media_type=content_type,
                                    headers={"Cache-Control": "private, max-age=300"})
    raise HTTPException(404, "That page was not found.")
