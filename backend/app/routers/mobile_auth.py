"""
routers/mobile_auth.py - sign-in AND registration for the Flutter Android app.

The website uses a browser redirect + session cookie. A native app cannot do
that, so it signs in with the Google Android SDK, sends the resulting ID token
here, and gets back a signed bearer token to send as `Authorization: Bearer ...`.

All the NEMSU rules are the SAME code the website uses (_finish_login).
This router has no CSRF dependency on purpose: it sets no cookie and relies on
no ambient credentials - the Google ID token in the body is the credential.

CHANGES vs. the previous version (all additive, web site untouched):
  * POST /api/auth/mobile/google accepts an optional  purpose: "register".
    With it, a personal Gmail that has no account yet gets
    200 {"status": "registration_required", "email", "google_name"} (no token)
    instead of a 403, so the app can show the registration form.
  * POST /api/auth/mobile/register/student     (multipart, mirrors /api/auth/student-registration)
  * POST /api/auth/mobile/register/instructor  (multipart, mirrors /api/auth/instructor-registration)
    Both re-verify the Google ID token (sent as the `id_token` form field) instead of
    reading the cookie session the website uses.
"""

import re
from itsdangerous import BadSignature, URLSafeTimedSerializer

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import config
from app.database import get_db
from app.routers.auth import _finish_login, _make_face_scan_pdf, _read_face_photo
from app.security import MESSAGE_WRONG_ACCOUNT, create_mobile_token, is_admin_email, is_nemsu_email
from app.services import face_login_service, private_document_service, registration_verification_service, user_service
from app.services.common import ValidationError, clean_text
from app.services.google_token import InvalidGoogleToken, verify_google_id_token

router = APIRouter(prefix="/api/auth/mobile", tags=["mobile-auth"])

MAX_SCAN_BYTES = 5 * 1024 * 1024


def _face_challenge_serializer():
    return URLSafeTimedSerializer(config.SECRET_KEY, salt="campusense-mobile-face-login-v1")

# result codes from _finish_login that mean "stop, show this message"
_BLOCKED = {
    "wrong_account": (403, MESSAGE_WRONG_ACCOUNT),
    "deactivated": (403, "This account has been deactivated."),
    "approval_pending": (403, "Your registration is waiting for admin approval. Try signing in again after it is approved."),
    "approval_rejected": (403, "Your registration was not approved. Please contact the NEMSU administrator."),
    "personal_only": (403, "Personal registration requires a verified Gmail account."),
}


class GoogleTokenBody(BaseModel):
    id_token: str = ""
    purpose: str = "login"            # "login" (default) or "register"


async def _verified_claims(id_token):
    if not config.SECRET_KEY or not config.GOOGLE_CLIENT_ID:
        raise HTTPException(503, "Mobile sign-in is not configured on the server.")
    try:
        return await run_in_threadpool(verify_google_id_token, id_token)
    except InvalidGoogleToken:
        raise HTTPException(401, "Google sign-in could not be verified. Please try again.")
    except Exception as error:               # e.g. Google's key server unreachable
        print("MOBILE LOGIN ERROR:", repr(error))
        raise HTTPException(503, "Sign-in is temporarily unavailable. Please try again.")


@router.post("/google")
async def mobile_google_login(body: GoogleTokenBody):
    info = await _verified_claims(body.id_token)
    registering = body.purpose == "register"

    result, user_id, role = await run_in_threadpool(
        _finish_login, info, allow_personal_registration=registering)

    if result == "registration_required":
        return {"status": "registration_required",
                "email": (info.get("email") or "").strip().lower(),
                "google_name": (info.get("name") or "").strip()[:120]}
    if result == "nemsu_registration_required":
        return {"status": "nemsu_registration_required",
                "email": (info.get("email") or "").strip().lower(),
                "google_name": (info.get("name") or "").strip()[:120]}
    if result in ("face_verification_required", "face_enrollment_required"):
        mode = "enroll" if result == "face_enrollment_required" else "verify"
        challenge = _face_challenge_serializer().dumps({"uid": int(user_id), "sub": info["sub"], "mode": mode})
        return {"status": result, "challenge": challenge,
                "message": "Capture a selfie to finish signing in."}
    if result == "banned":
        raise HTTPException(403, "Your account has been permanently banned. Contact NEMSU administration if you believe this is a mistake.")
    if result.startswith("suspended_"):
        raise HTTPException(403, f"Your account is suspended until {result[len('suspended_'):]}.")
    if result in _BLOCKED:
        code, message = _BLOCKED[result]
        raise HTTPException(code, message)

    return {
        "status": "ok",
        "token": create_mobile_token(user_id),
        "token_type": "Bearer",
        "expires_in": config.MOBILE_TOKEN_DAYS * 24 * 3600,
        "role": role,                         # None -> app must show role selection
    }


@router.post("/face-login/verify")
async def mobile_face_login_verify(id_token: str = Form(...), challenge: str = Form(...),
                                   face_photo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Issue a mobile session only after the Google identity and enrolled face both match."""
    try:
        pending = _face_challenge_serializer().loads(challenge, max_age=5 * 60)
    except (BadSignature, TypeError, ValueError):
        raise HTTPException(401, "Your face sign-in expired. Start again with Google.")
    info = await _verified_claims(id_token)
    if pending.get("mode") != "verify":
        raise HTTPException(401, "This face sign-in request is not valid. Start again with Google.")
    if not info.get("sub") or info["sub"] != pending.get("sub"):
        raise HTTPException(401, "The Google account does not match this sign-in request.")
    user = user_service.get_user(db, int(pending.get("uid", 0)))
    if (user is None or user.google_id != info["sub"] or not user.is_active
            or not user.face_login_enabled or not (user.face_login_image or user.face_login_image_storage_key
                                                   or user.face_image or user.face_image_storage_key)):
        raise HTTPException(401, "Face sign-in is unavailable for this account. Start again with Google.")
    try:
        login_face = await _read_face_photo(face_photo)
        if user.face_login_image:
            registered_face = user.face_login_image
        elif user.face_login_image_storage_key:
            registered_face = await run_in_threadpool(
                private_document_service.read_document, user.face_login_image_storage_key)
        else:
            registered_face = user.face_image or await run_in_threadpool(
                private_document_service.read_document, user.face_image_storage_key)
        if not registered_face:
            raise HTTPException(503, "The saved face photo is temporarily unavailable. Contact support.")
        _score, matched = await run_in_threadpool(
            face_login_service.verify, registered_face, login_face["data"])
    except face_login_service.FaceVerificationError as error:
        status_code = 503 if isinstance(error, face_login_service.FaceVerificationUnavailable) else 400
        if status_code == 503:
            print("MOBILE FACE LOGIN MODEL ERROR:", repr(error.__cause__ or error))
        raise HTTPException(status_code, str(error)) from error
    if not matched:
        raise HTTPException(403, "This face doesn't match the account owner. Sign-in was denied.")
    user_service.activate_expired_suspension(db, user)
    if not user.is_active:
        raise HTTPException(403, "This account is not active.")
    user_service.login_user(db, user.google_id, info.get("name") or user.name, user.email, False)
    return {"status": "ok", "token": create_mobile_token(user.id), "token_type": "Bearer",
            "expires_in": config.MOBILE_TOKEN_DAYS * 24 * 3600, "role": user.role}


@router.post("/face-login/enroll")
async def mobile_enroll_admin_face_login(id_token: str = Form(...), challenge: str = Form(...),
                                         consent: str = Form(""), face_photo: UploadFile = File(...),
                                         db: Session = Depends(get_db)):
    try:
        pending = _face_challenge_serializer().loads(challenge, max_age=5 * 60)
    except (BadSignature, TypeError, ValueError):
        raise HTTPException(401, "Admin face setup expired. Start again with Google.")
    if pending.get("mode") != "enroll" or consent.lower() != "true":
        raise HTTPException(400, "Consent and a valid admin enrollment request are required.")
    info = await _verified_claims(id_token)
    if not info.get("sub") or info["sub"] != pending.get("sub"):
        raise HTTPException(401, "The Google account does not match this setup request.")
    user = user_service.get_user(db, int(pending.get("uid", 0)))
    if (user is None or user.google_id != info["sub"] or not user.is_active
            or user.role not in ("admin", "super_admin") or not is_admin_email(user.email)):
        raise HTTPException(401, "Admin face setup is unavailable for this account.")
    if user.face_login_enabled and (user.face_login_image or user.face_login_image_storage_key):
        raise HTTPException(409, "Face sign-in is already enrolled. Start a new Google sign-in.")
    face = await _read_face_photo(face_photo)
    try:
        await run_in_threadpool(face_login_service.validate_face, face["data"])
    except face_login_service.FaceVerificationError as error:
        status_code = 503 if isinstance(error, face_login_service.FaceVerificationUnavailable) else 400
        if status_code == 503:
            print("MOBILE ADMIN FACE ENROLLMENT MODEL ERROR:", repr(error.__cause__ or error))
        raise HTTPException(status_code, str(error)) from error
    storage_key = await run_in_threadpool(
        private_document_service.store_document, face["data"], "admin-face-login.jpg", "image/jpeg")
    if storage_key is None and config.REGISTRATION_STORAGE_REQUIRED:
        raise HTTPException(503, "Private face storage is unavailable. Please try again later.")
    try:
        user.face_login_image = None if storage_key else face["data"]
        user.face_login_image_storage_key = storage_key
        user.face_login_enabled = True
        user.face_login_consent_at = user_service.now()
        db.commit()
    except Exception:
        db.rollback()
        if storage_key:
            await run_in_threadpool(private_document_service.delete_document, storage_key)
        raise HTTPException(503, "Face sign-in could not be saved. Please try again.")
    user_service.login_user(db, user.google_id, user.name, user.email, True)
    return {"status": "ok", "token": create_mobile_token(user.id), "token_type": "Bearer",
            "expires_in": config.MOBILE_TOKEN_DAYS * 24 * 3600, "role": user.role}


# ---------------------------------------------------------------- registration
async def _personal_gmail_identity(id_token):
    """Verified Google identity that is allowed to register (personal Gmail only)."""
    info = await _verified_claims(id_token)
    email = (info.get("email") or "").strip().lower()
    if (not info.get("sub") or not info.get("email_verified")
            or email.count("@") != 1 or email.rsplit("@", 1)[-1] != "gmail.com"):
        raise HTTPException(400, "Registration requires a verified personal Gmail account.")
    return {"google_id": info["sub"], "email": email}


async def _read_scan(upload, label):
    if upload is None or not upload.filename:
        return None
    data = await upload.read(MAX_SCAN_BYTES + 1)
    if len(data) > MAX_SCAN_BYTES:
        raise HTTPException(413, f"The {label} image must be 5 MB or smaller.")
    signatures = (("image/jpeg", data.startswith(b"\xff\xd8\xff")),
                  ("image/png", data.startswith(b"\x89PNG\r\n\x1a\n")),
                  ("image/webp", len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"))
    content_type = next((kind for kind, valid in signatures if valid), None)
    if not content_type:
        raise ValidationError(f"Choose or capture a valid JPG, PNG, or WEBP {label} image.")
    filename = re.sub(r"[^A-Za-z0-9._-]", "_",
                      upload.filename.replace("\\", "/").rsplit("/", 1)[-1])[:200]
    return {"data": data, "content_type": content_type, "filename": filename}


@router.post("/register/extract-student-info")
async def extract_mobile_student_info(id_token: str = Form(...), consent: str = Form(...),
                                      scan_document: UploadFile = File(...)):
    await _personal_gmail_identity(id_token)
    if consent.lower() != "true":
        raise HTTPException(400, "Consent is required before AI can read document fields.")
    scan = await _read_scan(scan_document, "student ID or COR")
    result = await run_in_threadpool(
        registration_verification_service.extract_student_identity,
        (scan["data"], scan["content_type"]))
    return {"success": True, **result,
            "message": "Check the detected values before submitting." if result["full_name"] or result["student_id"]
            else "Could not read the name or student ID clearly. You can enter them manually."}


async def _face_check(face_front):
    """AI framing check on the selfie (the same check as the website's guided face scan)."""
    try:
        result = await run_in_threadpool(registration_verification_service.face_selfie_guidance,
                                         (face_front["data"], face_front["content_type"]))
    except Exception as error:               # AI provider unreachable: an administrator reviews it
        print("MOBILE FACE CHECK ERROR:", repr(error))
        return {"state": "unavailable"}
    return result or {"state": "unavailable"}


@router.post("/register/face-check")
async def mobile_face_check(id_token: str = Form(...), consent: str = Form(""),
                            frame: UploadFile = File(...)):
    """Tell the app right away whether the selfie is framed well enough, so it can be retaken."""
    info = await _verified_claims(id_token)
    if not info.get("sub") or not info.get("email_verified"):
        raise HTTPException(400, "Registration requires a verified Google account.")
    if consent.lower() != "true":
        raise ValidationError("Face scan AI consent is required before camera analysis.")
    face = await _read_face_photo(frame)
    result = await _face_check(face)
    return {**result, "ready": result.get("state") == "ready"}


@router.post("/register/student")
async def mobile_student_registration(
        id_token: str = Form(...), full_name: str = Form(...), student_id: str = Form(...),
        department: str = Form(...),
        school_id_document: UploadFile = File(None),
        school_id_back_document: UploadFile = File(None),
        cor_document: UploadFile = File(None),
        ai_review_consent: str = Form(""),
        face_photo_front: UploadFile = File(None),
        face_photo_consent: str = Form(""),
        face_login_consent: str = Form(""),
        db: Session = Depends(get_db)):
    identity = await _personal_gmail_identity(id_token)
    if face_photo_consent.lower() != "true":
        raise ValidationError("Consent is required to store your selfie for administrator face review.")
    face_front = await _read_face_photo(face_photo_front)
    face_pdf = await run_in_threadpool(_make_face_scan_pdf, face_front)
    face_verified = (await _face_check(face_front)).get("state") == "ready"

    name = clean_text(full_name, "Full name", 120)
    school_id = clean_text(student_id, "School ID", 50)
    unit = clean_text(department, "Department", 120)
    if len(name) < 3:
        raise ValidationError("Enter your full name as shown on your school ID or COR.")
    if len(school_id) < 3:
        raise ValidationError("Enter a valid NEMSU school ID number.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")

    id_scan = await _read_scan(school_id_document, "school ID")
    id_back_scan = await _read_scan(school_id_back_document, "school ID back")
    cor_scan = await _read_scan(cor_document, "COR")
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

    primary = id_scan or cor_scan
    user_service.submit_student_registration(
        db, identity["google_id"], name, identity["email"], school_id,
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

    if auto_approve and face_verified:
        return {"success": True, "approval_status": "Approved",
                "message": "Your documents matched the reference and the selfie framing check passed. Your account is active; you can sign in now."}
    if not auto_approve:
        pending_message = "Your face scan is saved as a PDF. Your ID or COR needs administrator approval before you can sign in."
    else:
        pending_message = "Your documents matched, but automatic selfie framing verification was unavailable. An administrator must review your selfie before approving the account."
    return {"success": True, "approval_status": "Pending", "message": pending_message}


@router.post("/register/nemsu")
async def mobile_nemsu_registration(
        id_token: str = Form(...), full_name: str = Form(...), role: str = Form(...),
        department: str = Form(...),
        face_photo_front: UploadFile = File(None),
        face_login_consent: str = Form(""),
        db: Session = Depends(get_db)):
    """NEMSU students/instructors: register with an optional selfie, then sign in
    right away. The account enters the administrator's first-level check queue."""
    info = await _verified_claims(id_token)
    email = (info.get("email") or "").strip().lower()
    if not info.get("sub") or not info.get("email_verified") or not is_nemsu_email(email):
        raise HTTPException(403, MESSAGE_WRONG_ACCOUNT)
    chosen = role.strip().lower()
    if chosen not in ("student", "instructor"):
        raise ValidationError("Choose Student or Instructor.")
    name = clean_text(full_name, "Full name", 120)
    unit = clean_text(department, "Department", 120)
    if len(name) < 3:
        raise ValidationError("Enter your full name.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")
    front = await _read_face_photo(face_photo_front) if (face_photo_front is not None and face_photo_front.filename) else None
    face_pdf = None
    face_verified = False
    if front:
        face_pdf = await run_in_threadpool(_make_face_scan_pdf, front)
        face_verified = (await _face_check(front)).get("state") == "ready"
    user = user_service.submit_nemsu_registration(
        db, info["sub"], name, email, chosen,
        face_image=front["data"] if front else None,
        face_image_content_type=front["content_type"] if front else None,
        face_image_filename=front["filename"] if front else None,
        face_scan_pdf=face_pdf, face_verified=face_verified, department=unit,
        face_login_consent=face_login_consent.lower() == "true")
    return {"success": True, "approval_status": "Approved",
            "token": create_mobile_token(user.id), "token_type": "Bearer",
            "expires_in": config.MOBILE_TOKEN_DAYS * 24 * 3600, "role": user.role,
            "message": "Your NEMSU account is active. An administrator will review your face scan."}


@router.post("/register/instructor")
async def mobile_instructor_registration(
        id_token: str = Form(...), full_name: str = Form(...),
        instructor_id: str = Form(...), department: str = Form(...),
        face_photo_front: UploadFile = File(None),
        face_photo_consent: str = Form(""),
        face_login_consent: str = Form(""),
        db: Session = Depends(get_db)):
    identity = await _personal_gmail_identity(id_token)
    if face_photo_consent.lower() != "true":
        raise ValidationError("Consent is required to store your selfie for administrator face review.")
    face_front = await _read_face_photo(face_photo_front)
    face_pdf = await run_in_threadpool(_make_face_scan_pdf, face_front)
    face_verified = (await _face_check(face_front)).get("state") == "ready"

    name = clean_text(full_name, "Full name", 120)
    employee_id = clean_text(instructor_id, "Instructor ID number", 50)
    unit = clean_text(department, "Department", 120)
    if len(name) < 3:
        raise ValidationError("Enter your full name.")
    if len(employee_id) < 3:
        raise ValidationError("Enter a valid instructor ID number.")
    if len(unit) < 2:
        raise ValidationError("Enter your department.")

    user_service.submit_instructor_registration(
        db, identity["google_id"], name, identity["email"], employee_id, unit,
        face_image=face_front["data"], face_image_content_type=face_front["content_type"],
        face_image_filename=face_front["filename"], face_scan_pdf=face_pdf,
        face_verified=face_verified, face_login_consent=face_login_consent.lower() == "true")
    return {"success": True,
            "message": "Your instructor registration is pending admin review. You can sign in after it is approved."}
