"""
routers/auth.py - "Continue with Google" (OAuth 2.0 / OpenID Connect), role selection, logout.

Google shows its own sign-in page. This app never sees or stores a Google
password. After Google confirms who the person is, we only keep:
Google account ID, name and email (see services/user_service.py).

Flow:  React "Continue with Google" button  ->  GET /api/auth/google
       -> Google -> GET /api/auth/callback -> redirect back to the React app.
"""

from authlib.integrations.starlette_client import OAuth, OAuthError
import re
import time
import hashlib

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import config
from app.database import SessionLocal, get_db
from app.security import (NAV, authenticated_only, csrf_protect, ensure_csrf_token,
                          get_current_user, is_admin_email, is_nemsu_email, is_super_admin_email,
                          login_required)
from app.services import (gmail_notification_service, registration_help_service, registration_verification_service,
                          face_login_service, private_document_service, room_service, user_service)
from app.services.common import ValidationError, clean_text, now

router = APIRouter(prefix="/api/auth", tags=["auth"], dependencies=[Depends(csrf_protect)])


def _send_registration_email(notification, *args):
    result = notification(*args)
    if result.status != "sent":
        print("REGISTRATION EMAIL NOT SENT:", result.status, result.recipient_count)

oauth = OAuth()
oauth.register(
    name="google",
    client_id=config.GOOGLE_CLIENT_ID,
    client_secret=config.GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


def _registration_department(value, db: Session):
    department = clean_text(value, "Department", 120)
    if department not in {option["value"] for option in room_service.list_department_options(db)}:
        raise ValidationError("Select a department from the list.")
    return department


async def _read_registration_scan(upload: UploadFile, label: str):
    if upload is None or not upload.filename:
        return None
    data = await upload.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, f"The {label} image must be 5 MB or smaller.")
    signatures = (("image/jpeg", data.startswith(b"\xff\xd8\xff")),
                  ("image/png", data.startswith(b"\x89PNG\r\n\x1a\n")),
                  ("image/webp", len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"))
    content_type = next((kind for kind, valid in signatures if valid), None)
    if not content_type:
        raise ValidationError(f"Choose or capture a valid JPG, PNG, or WEBP {label} image.")
    filename = re.sub(r"[^A-Za-z0-9._-]", "_", upload.filename.replace("\\", "/").rsplit("/", 1)[-1])[:200]
    return {"data": data, "content_type": content_type, "filename": filename}


async def _read_face_photo(upload: UploadFile):
    """Validate and re-encode the applicant selfie, removing EXIF/device metadata."""
    if upload is None or not upload.filename:
        raise ValidationError("Capture or choose a selfie for face review.")
    raw = await upload.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "The selfie must be 5 MB or smaller.")
    signatures = (raw.startswith(b"\xff\xd8\xff"), raw.startswith(b"\x89PNG\r\n\x1a\n"),
                  len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
    if not any(signatures):
        raise ValidationError("Choose or capture a valid JPG, PNG, or WEBP selfie.")
    try:
        import io
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600))
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
        return {"data": output.getvalue(), "content_type": "image/jpeg", "filename": "selfie.jpg",
                "source_digest": hashlib.sha256(raw).hexdigest()}
    except Exception as exc:
        raise ValidationError("The selfie image could not be read. Try another photo.") from exc


def _make_face_scan_pdf(front):
    """Create a sanitized, single-page PDF containing the front-facing selfie."""
    import io
    from PIL import Image
    with Image.open(io.BytesIO(front["data"])) as source:
        page = source.convert("RGB").copy()
    output = io.BytesIO()
    page.save(output, format="PDF", resolution=120)
    return output.getvalue()


def _to_login(request: Request, code, until=None):
    """Back to the React login page with a fixed message code and optional suspension date."""
    request.session.clear()
    suffix = f"&until={until}" if until else ""
    return RedirectResponse(f"/login?error={code}{suffix}", status_code=302)


def _has_face_login(user):
    return bool(user and user.face_login_enabled and (
        user.face_login_image or user.face_login_image_storage_key
        or user.face_image or user.face_image_storage_key
    ))


def _landing(role):
    if role is None:
        return "/select-role"
    return "/admin" if role in ("admin", "super_admin") else "/"   # students/instructors land on Home


# --------------------------------------------------------------- who am I
@router.get("/me")
def me(request: Request, user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Called by the React app on every page load: current user + CSRF token."""
    data = {"user": None, "csrf_token": ensure_csrf_token(request), "nav": [], "facilities": []}
    if user is not None:
        data["user"] = user.public()
        if user.role:
            data["nav"] = [{"label": label, "path": path} for label, path in NAV[user.role]]
            data["facilities"] = room_service.facility_names(db)
    return data


# ------------------------------------------------------------------ login
@router.get("/google")
async def google_login(request: Request, purpose: str = "login"):
    if not config.GOOGLE_CLIENT_ID or not config.GOOGLE_CLIENT_SECRET:
        return _to_login(request, "not_configured")
    is_registration = purpose == "register"
    request.session["auth_purpose"] = "personal_registration" if is_registration else "login"
    redirect_uri = f"{config.PUBLIC_URL}/api/auth/callback"
    # hd = hint so Google shows NEMSU accounts first. The REAL check is below.
    params = {"prompt": "select_account"}
    if not is_registration:
        params["hd"] = config.ALLOWED_DOMAIN
    return await oauth.google.authorize_redirect(request, redirect_uri, **params)


def _finish_login(info, allow_personal_registration=False):
    """Server-side NEMSU checks + create/update the account. Returns (result, user_id, role)."""
    email = (info.get("email") or "").strip().lower()
    hosted_domain = (info.get("hd") or "").strip().lower()

    if not info.get("sub") or not info.get("email_verified") or email.count("@") != 1:
        return "wrong_account", None, None

    name = (info.get("name") or email.split("@")[0]).strip()[:120]
    is_nemsu = is_nemsu_email(email)
    is_admin = is_admin_email(email)
    if hosted_domain and hosted_domain != config.ALLOWED_DOMAIN and is_nemsu:
        return "wrong_account", None, None

    if not is_nemsu and not is_admin:
        if allow_personal_registration and email.rsplit("@", 1)[-1] != "gmail.com":
            return "personal_only", None, None
        if not allow_personal_registration:
            return "wrong_account", None, None
        with SessionLocal() as db:
            existing = (user_service.get_by_google_id(db, info["sub"])
                        or user_service.get_by_email(db, email))
            if existing is None:
                return "registration_required", None, None
            if existing.approval_status == "Pending":
                return "approval_pending", None, None
            if existing.approval_status == "Rejected":
                return "approval_rejected", None, None
            user_service.activate_expired_suspension(db, existing)
            if not existing.is_active:
                return user_service.inactive_login_result(existing), None, None
            if _has_face_login(existing):
                return "face_verification_required", existing.id, existing.role
            user = user_service.login_user(db, info["sub"], name, email, False)
            return "ok", user.id, user.role

    with SessionLocal() as db:
        existing = (user_service.get_by_google_id(db, info["sub"])
                    or user_service.get_by_email(db, email))
        # A brand-new NEMSU account must complete the guided face scan first. NEMSU
        # addresses are then auto-activated and queued for the administrator's check.
        if existing is None and is_nemsu and not is_admin:
            return "nemsu_registration_required", None, None
        user_service.activate_expired_suspension(db, existing)
        if existing is not None and not existing.is_active:
            return user_service.inactive_login_result(existing), None, None
        role = ("super_admin" if existing and is_super_admin_email(existing.email) else
                "admin" if existing and is_admin_email(existing.email) else (existing.role if existing else None))
        if is_admin:
            # Admin identities are created/updated only after Google verifies them;
            # then they must enroll a face once and match it on later sign-ins.
            user = user_service.login_user(db, info["sub"], name, email, True)
            role = "super_admin" if is_super_admin_email(user.email) else "admin"
            if not _has_face_login(user):
                return "face_enrollment_required", user.id, role
            return "face_verification_required", user.id, role
        if _has_face_login(existing):
            return "face_verification_required", existing.id, role
        user = user_service.login_user(db, info["sub"], name, email, False)
        role = ("super_admin" if is_super_admin_email(user.email) else
                "admin" if is_admin_email(user.email) else user.role)
        return "ok", user.id, role


@router.get("/callback")
async def callback(request: Request):
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError:
        return _to_login(request, "cancelled")

    info = token.get("userinfo") or {}
    purpose = request.session.pop("auth_purpose", "login")
    is_registration = purpose in ("personal_registration", "student_registration")
    result, user_id, role = await run_in_threadpool(
        _finish_login, info, allow_personal_registration=is_registration)
    if result == "registration_required":
        request.session.clear()
        registration = {
            "google_id": info["sub"], "email": info["email"].strip().lower(),
            "google_name": (info.get("name") or "").strip()[:120],
        }
        request.session["personal_registration"] = registration
        request.session["student_registration"] = registration  # legacy student-form session key
        request.session["personal_registration_started_at"] = int(time.time())
        request.session["student_registration_started_at"] = request.session["personal_registration_started_at"]
        request.session["face_scan_steps"] = []
        return RedirectResponse("/register", status_code=302)
    if result == "nemsu_registration_required":
        request.session.clear()
        request.session["nemsu_registration"] = {
            "google_id": info["sub"], "email": info["email"].strip().lower(),
            "google_name": (info.get("name") or "").strip()[:120],
        }
        request.session["nemsu_registration_started_at"] = int(time.time())
        request.session["face_scan_steps"] = []
        return RedirectResponse("/register/nemsu", status_code=302)
    if result in ("face_verification_required", "face_enrollment_required"):
        request.session.clear()
        request.session["pending_face_login"] = {
            "user_id": user_id, "started_at": int(time.time()), "attempts": 0,
            "mode": "enroll" if result == "face_enrollment_required" else "verify",
        }
        return RedirectResponse("/login?face=" + ("enroll" if result == "face_enrollment_required" else "verify"), status_code=302)
    if result != "ok":
        if result == "banned":
            return _to_login(request, "banned")
        if result.startswith("suspended_"):
            until = result[len("suspended_"):]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", until):
                return _to_login(request, "suspended", until)
            return _to_login(request, "deactivated")
        return _to_login(request, {
            "approval_pending": "approval_pending",
            "approval_rejected": "approval_rejected",
        }.get(result, result))

    request.session.clear()                      # new session after login
    request.session["user_id"] = user_id
    return RedirectResponse(_landing(role), status_code=302)


@router.post("/face-login/enroll")
async def enroll_admin_face_login(request: Request, face_photo: UploadFile = File(...),
                                  consent: str = Form(""), db: Session = Depends(get_db)):
    pending = request.session.get("pending_face_login") or {}
    if (pending.get("mode") != "enroll"
            or time.time() - int(pending.get("started_at", 0)) > 5 * 60):
        request.session.pop("pending_face_login", None)
        raise HTTPException(401, "Admin face setup expired. Sign in again to continue.")
    if consent.lower() != "true":
        raise HTTPException(400, "Consent is required to enroll face sign-in.")
    user = user_service.get_user(db, int(pending.get("user_id", 0)))
    if user is None or not user.is_active or user.role not in ("admin", "super_admin"):
        request.session.pop("pending_face_login", None)
        raise HTTPException(401, "Admin face setup is unavailable. Sign in again.")
    face = await _read_face_photo(face_photo)
    try:
        await run_in_threadpool(face_login_service.validate_face, face["data"])
    except face_login_service.FaceVerificationError as error:
        status_code = 503 if isinstance(error, face_login_service.FaceVerificationUnavailable) else 400
        if status_code == 503:
            print("ADMIN FACE ENROLLMENT MODEL ERROR:", repr(error.__cause__ or error))
        raise HTTPException(status_code, str(error)) from error
    storage_key = await run_in_threadpool(
        private_document_service.store_document, face["data"], "admin-face-login.jpg", "image/jpeg")
    if storage_key is None and config.REGISTRATION_STORAGE_REQUIRED:
        raise HTTPException(503, "Private face storage is unavailable. Please try again later.")
    try:
        user.face_login_image = None if storage_key else face["data"]
        user.face_login_image_storage_key = storage_key
        user.face_login_enabled = True
        user.face_login_consent_at = now()
        db.commit()
    except Exception:
        db.rollback()
        if storage_key:
            await run_in_threadpool(private_document_service.delete_document, storage_key)
        raise HTTPException(503, "Face sign-in could not be saved. Please try again.")
    request.session.clear()
    request.session["user_id"] = user.id
    user_service.login_user(db, user.google_id, user.name, user.email, True)
    return {"success": True, "next": _landing(user.role)}


@router.post("/face-login/verify")
async def verify_face_login(request: Request, face_photo: UploadFile = File(...), db: Session = Depends(get_db)):
    pending = request.session.get("pending_face_login") or {}
    if (not pending or pending.get("mode", "verify") != "verify"
            or time.time() - int(pending.get("started_at", 0)) > 5 * 60):
        request.session.pop("pending_face_login", None)
        raise HTTPException(401, "Your face sign-in expired. Start again with Google.")
    attempts = int(pending.get("attempts", 0))
    if attempts >= 5:
        request.session.pop("pending_face_login", None)
        raise HTTPException(429, "Too many face sign-in attempts. Start again with Google.")
    try:
        login_face = await _read_face_photo(face_photo)
        user = user_service.get_user(db, int(pending["user_id"]))
        if (user is None or not user.is_active or not user.face_login_enabled
                or not (user.face_login_image or user.face_login_image_storage_key
                        or user.face_image or user.face_image_storage_key)):
            request.session.pop("pending_face_login", None)
            raise HTTPException(401, "Face sign-in is unavailable for this account. Start again with Google.")
        if user.face_login_image:
            registered_face = user.face_login_image
        elif user.face_login_image_storage_key:
            registered_face = await run_in_threadpool(
                private_document_service.read_document, user.face_login_image_storage_key)
        else:
            registered_face = user.face_image or await run_in_threadpool(
                private_document_service.read_document, user.face_image_storage_key)
        if not registered_face:
            request.session.pop("pending_face_login", None)
            raise HTTPException(503, "The saved face photo is temporarily unavailable. Contact support.")
        _score, matched = await run_in_threadpool(face_login_service.verify, registered_face, login_face["data"])
    except face_login_service.FaceVerificationError as error:
        status_code = 503 if isinstance(error, face_login_service.FaceVerificationUnavailable) else 400
        if status_code == 503:
            print("FACE LOGIN MODEL ERROR:", repr(error.__cause__ or error))
        else:
            request.session["pending_face_login"] = {**pending, "attempts": attempts + 1}
        raise HTTPException(status_code, str(error)) from error
    if not matched:
        request.session["pending_face_login"] = {**pending, "attempts": attempts + 1}
        raise HTTPException(403, "This face doesn't match the account owner. Sign-in was denied.")
    user_service.activate_expired_suspension(db, user)
    if not user.is_active:
        request.session.pop("pending_face_login", None)
        raise HTTPException(403, user_service.inactive_login_result(user))
    request.session.clear()
    request.session["user_id"] = user.id
    user_service.login_user(db, user.google_id, user.name, user.email, False)
    return {"success": True, "next": _landing(user.role)}


def _face_settings_user(user, db):
    if user.role not in ("student", "instructor"):
        raise HTTPException(403, "Face sign-in settings are only available for student and instructor accounts.")
    row = user_service.get_user(db, user.id)
    if row is None or not row.is_active:
        raise HTTPException(401, "Please sign in again.")
    return row


@router.get("/face-login/profile")
def face_login_profile(user=Depends(login_required), db: Session = Depends(get_db)):
    row = _face_settings_user(user, db)
    return {"enabled": _has_face_login(row)}


@router.post("/face-login/profile/enroll")
async def enroll_profile_face_login(
    face_photo: UploadFile = File(...),
    consent: str = Form(""),
    user=Depends(login_required),
    db: Session = Depends(get_db),
):
    if consent.lower() != "true":
        raise HTTPException(400, "Consent is required to enroll face sign-in.")
    row = _face_settings_user(user, db)
    face = await _read_face_photo(face_photo)
    try:
        await run_in_threadpool(face_login_service.validate_face, face["data"])
    except face_login_service.FaceVerificationError as error:
        status_code = 503 if isinstance(error, face_login_service.FaceVerificationUnavailable) else 400
        if status_code == 503:
            print("PROFILE FACE ENROLLMENT MODEL ERROR:", repr(error.__cause__ or error))
        raise HTTPException(status_code, str(error)) from error
    storage_key = await run_in_threadpool(
        private_document_service.store_document, face["data"], "face-login.jpg", "image/jpeg")
    if storage_key is None and config.REGISTRATION_STORAGE_REQUIRED:
        raise HTTPException(503, "Private face storage is unavailable. Please try again later.")
    old_storage_key = row.face_login_image_storage_key
    try:
        row.face_login_image = None if storage_key else face["data"]
        row.face_login_image_storage_key = storage_key
        row.face_login_enabled = True
        row.face_login_consent_at = user_service.now()
        db.commit()
    except Exception:
        db.rollback()
        if storage_key:
            await run_in_threadpool(private_document_service.delete_document, storage_key)
        raise HTTPException(503, "Face sign-in could not be saved. Please try again.")
    warning = ""
    if old_storage_key and old_storage_key != storage_key:
        try:
            await run_in_threadpool(private_document_service.delete_document, old_storage_key)
        except Exception as error:
            print("PROFILE FACE PHOTO CLEANUP ERROR:", repr(error))
            warning = "Face sign-in is enabled, but the previous face photo could not be removed. Contact support."
    return {"enabled": True, "warning": warning}


@router.delete("/face-login/profile")
async def disable_profile_face_login(user=Depends(login_required), db: Session = Depends(get_db)):
    row = _face_settings_user(user, db)
    old_storage_key = row.face_login_image_storage_key
    try:
        row.face_login_image = None
        row.face_login_image_storage_key = None
        row.face_login_enabled = False
        row.face_login_consent_at = None
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(503, "Face sign-in could not be disabled. Please try again.")
    warning = ""
    if old_storage_key:
        try:
            await run_in_threadpool(private_document_service.delete_document, old_storage_key)
        except Exception as error:
            print("PROFILE FACE PHOTO CLEANUP ERROR:", repr(error))
            warning = "Face sign-in is disabled, but its saved face photo could not be removed. Contact support."
    return {"enabled": False, "warning": warning}


@router.post("/face-guidance")
async def personal_face_guidance(request: Request, frame: UploadFile = File(...),
                                manual: str = Form("false"),
                                consent: str = Form("")):
    identity = request.session.get("personal_registration") or request.session.get("nemsu_registration")
    started = (request.session.get("personal_registration_started_at")
               or request.session.get("nemsu_registration_started_at", 0))
    if not identity or time.time() - int(started) > 15 * 60:
        raise HTTPException(401, "Your registration session expired. Start again with Google.")
    if consent.lower() != "true":
        raise ValidationError("Face scan AI consent is required before camera analysis.")
    steps = list(request.session.get("face_scan_steps") or [])
    scan = await _read_registration_scan(frame, "face scan frame")
    digest = hashlib.sha256(scan["data"]).hexdigest()
    if len(steps) == 1 and steps[0].get("stage") == "front" and steps[0].get("digest") == digest:
        verified = bool(steps[0].get("verified"))
        return {"ready": True, "available": verified, "already_captured": True,
                "instruction": "Selfie already saved. Continue with registration."}
    if manual.lower() == "true":
        request.session["face_scan_steps"] = [{"stage": "front", "verified": False, "digest": digest}]
        return {"ready": True, "available": False,
                "instruction": "Selfie saved for administrator review."}
    result = await run_in_threadpool(registration_verification_service.face_selfie_guidance,
                                     (scan["data"], scan["content_type"]))
    if result.get("state") == "ready":
        request.session["face_scan_steps"] = [{"stage": "front", "verified": True, "digest": digest}]
        return {**result, "ready": True}
    return {**result, "ready": False}


@router.post("/student-registration")
async def student_registration(request: Request, full_name: str = Form(...),
                               student_id: str = Form(...), department: str = Form(...),
                               face_photo_front: UploadFile = File(...),
                               face_photo_consent: str = Form(""),
                               face_login_consent: str = Form(""),
                               school_id_document: UploadFile = File(None),
                               school_id_back_document: UploadFile = File(None),
                               cor_document: UploadFile = File(None),
                               ai_review_consent: str = Form(""),
                               background_tasks: BackgroundTasks = None,
                               db: Session = Depends(get_db)):
    """Submit camera-captured or selected ID/COR images for admin review."""
    identity = request.session.get("student_registration")
    started = request.session.get("student_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        request.session.pop("student_registration", None)
        request.session.pop("student_registration_started_at", None)
        raise HTTPException(401, "Your registration session expired. Start again with personal Gmail.")
    email = identity.get("email", "")
    if email.rsplit("@", 1)[-1].lower() != "gmail.com":
        raise HTTPException(400, "Student registration requires a verified personal Gmail account.")
    if face_photo_consent.lower() != "true":
        raise ValidationError("Consent is required to store your selfie for administrator face review.")
    face_steps = request.session.get("face_scan_steps") or []
    if [s.get("stage") for s in face_steps] != ["front"]:
        raise ValidationError("Capture the front-facing selfie before submitting.")
    face_front = await _read_face_photo(face_photo_front)
    if face_front["source_digest"] != face_steps[0].get("digest"):
        raise ValidationError("The submitted selfie must be the same image captured in the guided scan.")
    face_pdf = _make_face_scan_pdf(face_front)
    face_verified = bool(face_steps[0].get("verified"))

    name = clean_text(full_name, "Full name", 120)
    school_id = clean_text(student_id, "School ID", 50)
    unit = _registration_department(department, db)
    if len(name) < 3:
        raise ValidationError("Enter your full name as shown on your school ID or COR.")
    if len(school_id) < 3:
        raise ValidationError("Enter a valid NEMSU school ID number.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")
    id_scan = await _read_registration_scan(school_id_document, "school ID")
    id_back_scan = await _read_registration_scan(school_id_back_document, "school ID back")
    cor_scan = await _read_registration_scan(cor_document, "COR")
    if not id_scan and not cor_scan:
        raise ValidationError("Capture or choose an image of the ID front or COR. The ID back alone is not enough.")
    if id_scan and not cor_scan and not id_back_scan:
        raise ValidationError("Upload both the front and back of your school ID.")
    if id_scan and cor_scan:
        raise ValidationError("Choose either a school ID or a COR, not both.")
    if cor_scan and id_back_scan:
        raise ValidationError("A COR registration only needs the COR and selfie; remove the ID back.")

    ai_note = "AI visual review not requested; administrator must inspect the documents manually."
    auto_approve = False
    if ai_review_consent.lower() == "true":
        ai_note, auto_approve = await run_in_threadpool(
            registration_verification_service.review_documents,
            (id_scan["data"], id_scan["content_type"]) if id_scan else None,
            (id_back_scan["data"], id_back_scan["content_type"]) if id_back_scan else None,
            (cor_scan["data"], cor_scan["content_type"]) if cor_scan else None,
            name, school_id,
        )
    ai_note = (ai_note or "") + (" AI verified the front-facing selfie framing." if face_verified else
                                  " The selfie was captured, but automatic framing verification was unavailable; administrator review is required.")

    # Keep the existing primary document slot compatible with earlier pending accounts.
    primary = id_scan or cor_scan
    user = user_service.submit_student_registration(
        db, identity["google_id"], name, email, school_id,
        primary["data"], primary["content_type"], primary["filename"],
        document_kind="school_id" if id_scan else "cor",
        cor_document=cor_scan["data"] if id_scan and cor_scan else None,
        cor_content_type=cor_scan["content_type"] if id_scan and cor_scan else None,
        cor_filename=cor_scan["filename"] if id_scan and cor_scan else None,
        id_back_document=id_back_scan["data"] if id_back_scan else None,
        id_back_content_type=id_back_scan["content_type"] if id_back_scan else None,
        id_back_filename=id_back_scan["filename"] if id_back_scan else None,
        ai_note=ai_note, auto_approve=auto_approve,
        face_image=face_front["data"], face_image_content_type=face_front["content_type"],
        face_image_filename=face_front["filename"], face_scan_pdf=face_pdf,
        face_verified=face_verified, department=unit,
        face_login_consent=face_login_consent.lower() == "true")
    request.session.clear()
    if auto_approve and face_verified:
        if background_tasks is not None:
            background_tasks.add_task(_send_registration_email,
                                      gmail_notification_service.notify_account_welcome, email, name)
        return {"success": True, "approval_status": "Approved",
                "message": "Your documents matched the reference and the selfie framing check passed. Your account is active; you can sign in now."}
    if background_tasks is not None:
        background_tasks.add_task(_send_registration_email,
                                  gmail_notification_service.notify_account_pending, email, name)
        background_tasks.add_task(_send_registration_email,
                                  gmail_notification_service.notify_pending_account_review,
                                  name, email, "student", user.id)
    if not auto_approve:
        pending_message = "Your selfie and selected document are saved. An administrator must review and approve your account before you can sign in."
    else:
        pending_message = "Your documents matched, but automatic selfie framing verification was unavailable. An administrator must review your selfie before approving the account."
    return {"success": True, "approval_status": "Pending",
            "message": pending_message}


@router.post("/student-registration/extract")
async def extract_student_registration_fields(request: Request, consent: str = Form(...),
                                              scan_document: UploadFile = File(...)):
    identity = request.session.get("student_registration")
    started = request.session.get("student_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        raise HTTPException(401, "Your registration session expired. Start again with personal Gmail.")
    if identity.get("email", "").rsplit("@", 1)[-1].lower() != "gmail.com":
        raise HTTPException(400, "Student registration requires a verified personal Gmail account.")
    if consent.lower() != "true":
        raise HTTPException(400, "Consent is required before AI can read document fields.")
    scan = await _read_registration_scan(scan_document, "student ID or COR")
    result = await run_in_threadpool(
        registration_verification_service.extract_student_identity,
        (scan["data"], scan["content_type"]))
    return {"success": True, **result,
            "message": "Check the detected values before submitting." if result["full_name"] or result["student_id"]
            else "Could not read the name or student ID clearly. You can enter them manually."}


@router.post("/instructor-registration")
async def instructor_registration(request: Request, full_name: str = Form(...),
                                  instructor_id: str = Form(...), department: str = Form(...),
                                  face_photo_front: UploadFile = File(...),
                                  face_photo_consent: str = Form(""),
                                  face_login_consent: str = Form(""),
                                  background_tasks: BackgroundTasks = None,
                                  db: Session = Depends(get_db)):
    """Submit personal-Gmail instructor details for administrator review."""
    identity = request.session.get("personal_registration")
    started = request.session.get("personal_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        request.session.clear()
        raise HTTPException(401, "Your registration session expired. Start again with personal Gmail.")
    email = identity.get("email", "")
    if email.rsplit("@", 1)[-1].lower() != "gmail.com":
        raise HTTPException(400, "Instructor registration requires a verified personal Gmail account.")
    if face_photo_consent.lower() != "true":
        raise ValidationError("Consent is required to store your selfie for administrator face review.")
    face_steps = request.session.get("face_scan_steps") or []
    if [s.get("stage") for s in face_steps] != ["front"]:
        raise ValidationError("Capture the front-facing selfie before submitting.")
    face_front = await _read_face_photo(face_photo_front)
    if face_front["source_digest"] != face_steps[0].get("digest"):
        raise ValidationError("The submitted selfie must be the same image captured in the guided scan.")
    face_pdf = _make_face_scan_pdf(face_front)
    face_verified = bool(face_steps[0].get("verified"))

    name = clean_text(full_name, "Full name", 120)
    employee_id = clean_text(instructor_id, "Instructor ID number", 50)
    unit = _registration_department(department, db)
    if len(name) < 3:
        raise ValidationError("Enter your full name.")
    if len(employee_id) < 3:
        raise ValidationError("Enter a valid instructor ID number.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")

    user = user_service.submit_instructor_registration(
        db, identity["google_id"], name, email, employee_id, unit,
        face_image=face_front["data"], face_image_content_type=face_front["content_type"],
        face_image_filename=face_front["filename"], face_scan_pdf=face_pdf,
        face_verified=face_verified, face_login_consent=face_login_consent.lower() == "true")
    if background_tasks is not None:
        background_tasks.add_task(_send_registration_email,
                                  gmail_notification_service.notify_account_pending, email, name)
        background_tasks.add_task(_send_registration_email,
                                  gmail_notification_service.notify_pending_account_review,
                                  name, email, "instructor", user.id)
    request.session.clear()
    return {"success": True, "approval_status": "Pending",
            "message": "Your instructor registration is pending admin review. You can sign in after it is approved."}


@router.get("/nemsu-registration")
def nemsu_registration_status(request: Request, db: Session = Depends(get_db)):
    identity = request.session.get("nemsu_registration")
    started = request.session.get("nemsu_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        raise HTTPException(401, "Your registration session expired. Start again with your NEMSU Google account.")
    return {
        "email": identity.get("email", ""),
        "google_name": identity.get("google_name", ""),
        "department_options": room_service.list_department_options(db),
    }


@router.post("/nemsu-registration")
async def nemsu_registration(request: Request, full_name: str = Form(...), role: str = Form(...),
                             department: str = Form(...),
                             face_photo_front: UploadFile = File(...),
                             face_photo_consent: str = Form(""),
                             face_login_consent: str = Form(""),
                             background_tasks: BackgroundTasks = None,
                             db: Session = Depends(get_db)):
    """NEMSU students/instructors: complete the guided face scan, then sign in right
    away. The account still enters the administrator's first-level check queue."""
    identity = request.session.get("nemsu_registration")
    started = request.session.get("nemsu_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        request.session.clear()
        raise HTTPException(401, "Your registration session expired. Start again with your NEMSU Google account.")
    email = identity.get("email", "")
    if not is_nemsu_email(email):
        raise HTTPException(400, "NEMSU registration requires an official NEMSU Google account.")
    chosen = role.strip().lower()
    if chosen not in ("student", "instructor"):
        raise ValidationError("Choose Student or Instructor.")
    if face_photo_consent.lower() != "true":
        raise ValidationError("Consent is required to store your selfie for administrator face review.")
    face_steps = request.session.get("face_scan_steps") or []
    if [s.get("stage") for s in face_steps] != ["front"]:
        raise ValidationError("Capture the front-facing selfie before submitting.")
    face_front = await _read_face_photo(face_photo_front)
    if face_front["source_digest"] != face_steps[0].get("digest"):
        raise ValidationError("The submitted selfie must be the same image captured in the guided scan.")
    face_pdf = _make_face_scan_pdf(face_front)
    face_verified = bool(face_steps[0].get("verified"))

    name = clean_text(full_name, "Full name", 120)
    unit = _registration_department(department, db)
    if len(name) < 3:
        raise ValidationError("Enter your full name.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")
    user = user_service.submit_nemsu_registration(
        db, identity["google_id"], name, email, chosen,
        face_image=face_front["data"], face_image_content_type=face_front["content_type"],
        face_image_filename=face_front["filename"], face_scan_pdf=face_pdf,
        face_verified=face_verified, department=unit,
        face_login_consent=face_login_consent.lower() == "true")
    if background_tasks is not None:
        background_tasks.add_task(_send_registration_email,
                                  gmail_notification_service.notify_account_welcome, email, name)
    request.session.clear()                      # sign the new account in right away
    request.session["user_id"] = user.id
    return {"success": True, "next": _landing(user.role),
            "message": "Your NEMSU account is active. An administrator will review your face scan."}


@router.get("/personal-registration")
def personal_registration_status(request: Request, db: Session = Depends(get_db)):
    identity = request.session.get("personal_registration")
    started = request.session.get("personal_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        raise HTTPException(401, "Your registration session expired. Start again with personal Gmail.")
    return {
        "email": identity.get("email", ""),
        "google_name": identity.get("google_name", ""),
        "department_options": room_service.list_department_options(db),
    }


@router.get("/department-options")
def department_options(db: Session = Depends(get_db)):
    return {"department_options": room_service.list_department_options(db)}


class RegistrationHelpBody(BaseModel):
    name: str = ""
    email: str = ""
    applicant_type: str = ""
    category: str = "Registration"
    message: str = ""


@router.post("/help-messages")
@router.post("/registration-help", include_in_schema=False)
def registration_help(body: RegistrationHelpBody, db: Session = Depends(get_db)):
    registration_help_service.create_message(
        db, body.name, body.email, body.applicant_type, body.category, body.message)
    return {"success": True, "message": "Your message was sent to the NEMSU admin inbox."}


@router.get("/student-registration")
def student_registration_status(request: Request):
    identity = request.session.get("student_registration")
    started = request.session.get("student_registration_started_at", 0)
    if not identity or time.time() - int(started) > 15 * 60:
        raise HTTPException(401, "Your registration session expired. Start again with personal Gmail.")
    return {"email": identity.get("email", "")}


# ---------------------------------------------------------- role selection
class RoleBody(BaseModel):
    role: str = ""
    department: str = ""


@router.post("/role")
def select_role(body: RoleBody, user=Depends(authenticated_only), db: Session = Depends(get_db)):
    if user.role is not None:                    # already chosen (or admin)
        return {"role": user.role, "next": _landing(user.role)}
    if body.role not in ("student", "instructor"):
        raise HTTPException(400, "Please select Student or Instructor.")
    department = _registration_department(body.department, db)
    if not user_service.set_role_first_time(db, user.id, body.role, department):
        raise HTTPException(400, "Please select Student or Instructor.")
    return {"role": body.role, "next": _landing(body.role)}


# ----------------------------------------------------------------- logout
@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"success": True}
