"""
services/user_service.py - user accounts (PostgreSQL).

Stored: Google account ID, name, email, role, dates, active flag.
NOT stored here: passwords (admin password hashes live in admin_credentials), OAuth tokens.
"""

import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, load_only

from app import config
from app.models import (ChatMessage, ChatSession, Concern, Feedback, PhotoDraft, Report,
                        Reservation, User)
from app.services.common import ValidationError, clean_text, now

SUSPENSION_TYPES = {"3_days", "15_days", "1_month", "banned"}


def _offload_registration_files(files):
    """Put uploaded evidence in private object storage when configured.

    During rollout, deployments without Cloudinary retain the existing DB-backed
    behavior. Set REGISTRATION_STORAGE_REQUIRED=true to fail closed in production.
    """
    from app.services.private_document_service import store_document
    from app import config
    result = {}
    try:
        pending = [(key, data, filename, content_type) for key, data, filename, content_type in files if data]
        workers = min(4, len(pending))
        if workers:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="registration-upload") as pool:
                uploads = [
                    (key, data, pool.submit(store_document, data, filename, content_type))
                    for key, data, filename, content_type in pending
                ]
                failures = []
                for key, data, future in uploads:
                    try:
                        storage_key = future.result()
                        if storage_key is None and config.REGISTRATION_STORAGE_REQUIRED:
                            failures.append(ValidationError(
                                "Private document storage is not configured. Please try again later."))
                        result[key] = (None if storage_key else data, storage_key)
                    except Exception as exc:
                        failures.append(exc)
                if failures:
                    raise failures[0]
        for key, data, _filename, _content_type in files:
            if not data:
                result[key] = (None, None)
        return result
    except Exception as exc:
        from app.services.private_document_service import delete_document
        for _, storage_key in result.values():
            try:
                delete_document(storage_key)
            except Exception:
                pass
        if isinstance(exc, ValidationError):
            raise
        print("PRIVATE REGISTRATION FILE UPLOAD ERROR:", repr(exc)[:200])
        raise ValidationError("A private registration file could not be saved. Please try again.") from exc


def _cleanup_offloaded_files(stored):
    from app.services.private_document_service import delete_document
    for _, storage_key in stored.values():
        try:
            delete_document(storage_key)
        except Exception as exc:
            print("PRIVATE REGISTRATION FILE CLEANUP ERROR:", repr(exc)[:200])


def get_user(db: Session, user_id):
    return db.get(User, user_id)


def get_by_email(db: Session, email):
    return db.execute(select(User).where(User.email == email)).scalar_one_or_none()


def get_by_google_id(db: Session, google_id):
    return db.execute(select(User).where(User.google_id == google_id)).scalar_one_or_none()


def submit_student_registration(db: Session, google_id, full_name, email, student_id,
                                document, content_type, filename, document_kind="school_id",
                                cor_document=None, cor_content_type=None, cor_filename=None,
                                id_back_document=None, id_back_content_type=None,
                                id_back_filename=None, ai_note=None, auto_approve=False,
                                face_image=None, face_image_content_type=None, face_image_filename=None,
                                face_scan_pdf=None, face_verified=False, department=None,
                                face_login_consent=False):
    """Create a student account; activate only after document and guided-face checks pass."""
    department = clean_text(department, "Department", 120)
    if len(department) < 2:
        raise ValidationError("Enter your department.")
    if get_by_google_id(db, google_id) or get_by_email(db, email):
        raise ValidationError("An account already exists for this Google email. Sign in to check its status.")
    auto_approve = bool(auto_approve and face_verified)
    stored = _offload_registration_files([
        ("verification", document, filename, content_type),
        ("cor", cor_document, cor_filename, cor_content_type),
        ("id_back", id_back_document, id_back_filename, id_back_content_type),
        ("face", face_image, face_image_filename, face_image_content_type),
        ("face_pdf", face_scan_pdf, "face-scan.pdf", "application/pdf"),
    ])
    stamp = now()
    user = User(google_id=google_id, name=full_name, email=email,
                role="student" if auto_approve else None,
                approval_status="Approved" if auto_approve else "Pending",
                registration_type="student", student_id=student_id, department=department,
                verification_document=stored["verification"][0], verification_content_type=content_type,
                verification_filename=filename, verification_document_kind=document_kind,
                verification_document_storage_key=stored["verification"][1],
                verification_cor_document=stored["cor"][0],
                verification_cor_content_type=cor_content_type,
                verification_cor_filename=cor_filename,
                verification_cor_storage_key=stored["cor"][1],
                verification_id_back_document=stored["id_back"][0],
                verification_id_back_content_type=id_back_content_type,
                verification_id_back_filename=id_back_filename,
                verification_id_back_storage_key=stored["id_back"][1],
                face_image=stored["face"][0], face_image_content_type=face_image_content_type,
                face_image_filename=face_image_filename, face_image_storage_key=stored["face"][1],
                face_scan_pdf=stored["face_pdf"][0], face_scan_pdf_storage_key=stored["face_pdf"][1],
                face_scan_pdf_filename="face-scan.pdf" if face_scan_pdf else None,
                face_login_enabled=bool(face_login_consent and face_image),
                face_login_consent_at=stamp if face_login_consent and face_image else None,
                face_review_status="Verified" if face_image else "Pending",
                verification_ai_note=ai_note, is_active=bool(auto_approve),
                created_at=stamp, last_login=stamp)
    db.add(user)
    try:
        db.commit()
    except Exception:
        db.rollback()
        _cleanup_offloaded_files(stored)
        raise ValidationError("This account could not be registered. Please sign in and try again.")
    return user


def submit_nemsu_registration(db: Session, google_id, full_name, email, role,
                              face_image=None, face_image_content_type=None, face_image_filename=None,
                              face_scan_pdf=None, face_verified=False, department=None,
                              face_login_consent=False):
    """Create an auto-activated NEMSU account after the guided face scan. NEMSU
    addresses are trusted, so the account can sign in immediately; it still enters
    the administrator's first-level check queue afterwards."""
    if role not in ("student", "instructor"):
        role = "student"
    department = clean_text(department, "Department", 120)
    if len(department) < 2:
        raise ValidationError("Enter your department.")
    if get_by_google_id(db, google_id) or get_by_email(db, email):
        raise ValidationError("An account already exists for this NEMSU email. Sign in to continue.")
    stamp = now()
    stored = _offload_registration_files([
        ("face", face_image, face_image_filename, face_image_content_type),
        ("face_pdf", face_scan_pdf, "face-scan.pdf", "application/pdf"),
    ])
    user = User(google_id=google_id, name=full_name, email=email, role=role,
                approval_status="Approved", registration_type=role,
                department=department,
                face_image=stored["face"][0], face_image_content_type=face_image_content_type,
                face_image_filename=face_image_filename, face_image_storage_key=stored["face"][1],
                face_scan_pdf=stored["face_pdf"][0], face_scan_pdf_storage_key=stored["face_pdf"][1],
                face_scan_pdf_filename="face-scan.pdf" if face_scan_pdf else None,
                face_login_enabled=bool(face_login_consent and face_image),
                face_login_consent_at=stamp if face_login_consent and face_image else None,
                face_review_status="Verified" if face_image else "Pending",
                review_status="Unreviewed", is_active=True, created_at=stamp, last_login=stamp)
    db.add(user)
    try:
        db.commit()
    except Exception:
        db.rollback()
        _cleanup_offloaded_files(stored)
        raise ValidationError("This account could not be registered. Please sign in and try again.")
    return user


def submit_instructor_registration(db: Session, google_id, full_name, email, instructor_id, department,
                                   face_image=None, face_image_content_type=None, face_image_filename=None,
                                   face_scan_pdf=None, face_verified=False, face_login_consent=False):
    """Create an inactive personal-Gmail instructor application for admin review."""
    department = clean_text(department, "Department", 120)
    if len(department) < 2:
        raise ValidationError("Enter your department.")
    if get_by_google_id(db, google_id) or get_by_email(db, email):
        raise ValidationError("An account already exists for this Google email. Sign in to check its status.")
    stamp = now()
    stored = _offload_registration_files([
        ("face", face_image, face_image_filename, face_image_content_type),
        ("face_pdf", face_scan_pdf, "face-scan.pdf", "application/pdf"),
    ])
    user = User(google_id=google_id, name=full_name, email=email, role=None,
                approval_status="Pending", registration_type="instructor", student_id=instructor_id,
                department=department, face_image=stored["face"][0],
                face_image_content_type=face_image_content_type,
                face_image_filename=face_image_filename, face_image_storage_key=stored["face"][1],
                face_scan_pdf=stored["face_pdf"][0], face_scan_pdf_storage_key=stored["face_pdf"][1],
                face_scan_pdf_filename="face-scan.pdf" if face_scan_pdf else None,
                face_login_enabled=bool(face_login_consent and face_image),
                face_login_consent_at=stamp if face_login_consent and face_image else None,
                face_review_status="Verified" if face_image else "Pending",
                is_active=False, created_at=stamp, last_login=stamp)
    db.add(user)
    try:
        db.commit()
    except Exception:
        db.rollback()
        _cleanup_offloaded_files(stored)
        raise ValidationError("This account could not be registered. Please sign in and try again.")
    return user


def login_user(db: Session, google_id, name, email, is_admin):
    """Create the account on first login, update it on later logins."""
    stamp = now()
    existing = get_by_google_id(db, google_id) or get_by_email(db, email)

    if existing is None:
        user = User(google_id=google_id, name=name, email=email,
                    role=("super_admin" if email.lower() in config.super_admin_emails() else "admin") if is_admin else None,
                    created_at=stamp, last_login=stamp)
        db.add(user)
        db.commit()
        return user

    # The admin allowlist is the only source of the admin role.
    role = existing.role
    if email.lower() in config.super_admin_emails():
        role = "super_admin"
    elif is_admin:
        role = "admin"

    existing.google_id, existing.name, existing.email = google_id, name, email
    existing.role, existing.last_login = role, stamp
    db.commit()
    return existing


def login_admin_password(db: Session, email):
    """Admin signed in with email + password. Reuse the account row if the same
    email already exists (e.g. from Google), otherwise create it."""
    stamp = now()
    existing = get_by_email(db, email)
    if existing is None:
        name = email.split("@")[0].replace(".", " ").title()
        role = "super_admin" if email.lower() in config.super_admin_emails() else "admin"
        user = User(google_id="local-admin:" + email, name=name, email=email, role=role,
                    created_at=stamp, last_login=stamp)
        db.add(user)
        db.commit()
        return user
    existing.role = "super_admin" if email.lower() in config.super_admin_emails() else "admin"
    existing.last_login = stamp
    db.commit()
    return existing


def set_role_first_time(db: Session, user_id, role, department):
    """Save the chosen role only if the user has no role yet."""
    if role not in ("student", "instructor"):
        return False
    department = clean_text(department, "Department", 120)
    if len(department) < 2:
        raise ValidationError("Enter your department.")
    user = db.get(User, user_id)
    if user is None or user.role is not None or user.approval_status != "Approved":
        return False
    user.role = role
    user.department = department
    db.commit()
    return True


def admin_set_role(db: Session, user_id, role):
    if role not in ("student", "instructor"):
        return False
    user = db.get(User, user_id)
    if user is None or user.role in ("admin", "super_admin") or user.approval_status != "Approved" or user.deleted_at:
        return False
    user.role = role
    db.commit()
    return True


def super_admin_set_role(db: Session, user_id, role):
    if role not in ("student", "instructor", "admin", "super_admin"):
        return False
    user = db.get(User, user_id)
    if user is None or user.approval_status != "Approved" or user.deleted_at:
        return False
    if role == "super_admin" and user.email.lower() not in config.super_admin_emails():
        return False
    user.role = role
    user.is_active = True
    db.commit()
    return True


def set_active(db: Session, user_id, active, suspension_type="3_days"):
    user = db.get(User, user_id)
    if user is None or user.role in ("admin", "super_admin") or user.approval_status == "Pending" or user.deleted_at:
        return False
    if active:
        user.is_active = True
        user.suspension_type = None
        user.suspension_until = None
    else:
        if suspension_type not in SUSPENSION_TYPES:
            return False
        stamp = now()
        user.is_active = False
        user.suspension_type = suspension_type
        if suspension_type == "3_days":
            user.suspension_until = stamp + timedelta(days=3)
        elif suspension_type == "15_days":
            user.suspension_until = stamp + timedelta(days=15)
        elif suspension_type == "1_month":
            next_month = stamp.month % 12 + 1
            next_year = stamp.year + (1 if stamp.month == 12 else 0)
            user.suspension_until = stamp.replace(
                year=next_year, month=next_month,
                day=min(stamp.day, calendar.monthrange(next_year, next_month)[1]))
        else:
            user.suspension_until = None
    db.commit()
    return True


def activate_expired_suspension(db: Session, user):
    """Reactivate an account when its timed suspension expires."""
    if (user is None or user.is_active or user.deleted_at
            or user.suspension_type not in ("3_days", "15_days", "1_month")
            or user.suspension_until is None or user.suspension_until > now()):
        return False
    user.is_active = True
    user.suspension_type = None
    user.suspension_until = None
    db.commit()
    return True


def inactive_login_result(user):
    """Return a login error code that tells the user their ban or suspension end date."""
    if user and user.suspension_type == "banned":
        return "banned"
    if user and user.suspension_until:
        return "suspended_" + user.suspension_until.strftime("%Y-%m-%d")
    return "deactivated"


def account_approval_missing(user, is_super_admin=False):
    """List the account requirements that still block approval."""
    if user is None:
        return ["Account not found"]
    return account_approval_missing_values(
        approval_status=user.approval_status, deleted_at=user.deleted_at,
        review_status=user.review_status,
        face_review_status=("Verified" if user.face_image or user.face_image_storage_key
                            else user.face_review_status),
        student_id=user.student_id, registration_type=user.registration_type,
        has_verification_document=bool(
            user.verification_document or user.verification_document_storage_key
            or user.verification_cor_document or user.verification_cor_storage_key
        ), department=user.department,
        is_super_admin=is_super_admin, is_nemsu=user.email.lower().endswith("@nemsu.edu.ph"))


def account_approval_missing_values(*, approval_status, deleted_at, review_status, face_review_status,
                                    student_id, registration_type, has_verification_document,
                                    department, is_super_admin=False, is_nemsu=False):
    missing = []
    if deleted_at:
        missing.append("Account was deleted")
    if approval_status != "Pending":
        missing.append(f"Account is {str(approval_status or 'not pending').lower()}")
    if review_status == "Flagged":
        missing.append("Account was flagged")
    if face_review_status not in ("Verified", "AI Pose Passed", "Not required"):
        missing.append("Selfie not verified yet")
    if not is_nemsu and not student_id:
        missing.append("Student ID missing")
    if registration_type == "instructor":
        if not department:
            missing.append("Department missing")
    elif not is_nemsu and not has_verification_document:
        missing.append("Student ID document missing")
    return missing


def approve_personal_registration(db: Session, user_id, reviewer_email=None, is_super_admin=False):
    user = db.get(User, user_id)
    if account_approval_missing(user, is_super_admin):
        return False
    role = "instructor" if user.registration_type == "instructor" else "student"
    user.approval_status = "Approved"
    user.role = role
    user.is_active = True
    if user.face_image or user.face_image_storage_key:
        user.face_review_status = "Verified"
    _stamp_review(user, reviewer_email)
    db.commit()
    return True


def approve_student_registration(db: Session, user_id, reviewer_email=None):
    """Backward-compatible name for existing call sites."""
    return approve_personal_registration(db, user_id, reviewer_email)


def reject_student_registration(db: Session, user_id, reviewer_email=None, reason=""):
    user = db.get(User, user_id)
    if user is None or user.approval_status != "Pending" or user.deleted_at:
        return False
    user.approval_status = "Rejected"
    user.role = None
    user.is_active = False
    user.rejection_reason = (reason or "").strip()[:300] or None
    _stamp_review(user, reviewer_email)
    db.commit()
    return True


def _stamp_review(user, reviewer_email):
    """Record who last acted on a registration account and when."""
    if reviewer_email:
        user.reviewed_by = reviewer_email
        user.reviewed_at = now()


def check_account(db: Session, user_id, reviewer_email, note="", flag=False):
    """First-level check by a report manager. `flag=True` reports the account to a
    super admin instead of clearing it. Only registration accounts (student or
    instructor) that are not deleted can be checked."""
    user = db.get(User, user_id)
    if (user is None or user.deleted_at
            or user.registration_type not in ("student", "instructor")
            or user.approval_status not in ("Approved", "Pending")):
        return False
    user.review_status = "Flagged" if flag else "Checked"
    user.reviewed_by = reviewer_email
    user.reviewed_at = now()
    user.review_note = (note or "").strip()[:500] or None
    db.commit()
    return True


def soft_delete_user(db: Session, user_id):
    user = db.get(User, user_id)
    if user is None or user.role in ("admin", "super_admin") or user.deleted_at:
        return False
    stamp = now()
    user.is_active = False
    user.approval_status = "Deleted"
    user.deleted_at = stamp
    user.purge_after = stamp + timedelta(days=7)
    db.commit()
    return True


def soft_delete_admin_account(db: Session, user_id):
    """Disable a super-admin-managed report-manager account for scheduled purge."""
    user = db.get(User, user_id)
    if user is None or user.role != "admin" or user.deleted_at:
        return False
    stamp = now()
    user.is_active = False
    user.approval_status = "Deleted"
    user.deleted_at = stamp
    user.purge_after = stamp + timedelta(days=7)
    db.commit()
    return True


def purge_deleted_safely():
    """Permanently remove accounts and their user-owned records after seven days."""
    from app.database import SessionLocal

    try:
        with SessionLocal() as db:
            stamp = now()
            user_ids = list(db.execute(select(User.id).where(
                User.purge_after.is_not(None), User.purge_after <= stamp)).scalars())
            if not user_ids:
                return
            from app.services.private_document_service import delete_document
            file_columns = ("verification_document_storage_key", "verification_cor_storage_key",
                            "verification_id_back_storage_key", "face_image_storage_key",
                            "face_scan_pdf_storage_key")
            for user in db.scalars(select(User).where(User.id.in_(user_ids))).all():
                for column in file_columns:
                    try:
                        delete_document(getattr(user, column))
                    except Exception as exc:
                        print("PRIVATE REGISTRATION FILE DELETE ERROR:", repr(exc)[:200])
            session_ids = select(ChatSession.id).where(ChatSession.user_id.in_(user_ids))
            db.execute(delete(ChatMessage).where(ChatMessage.session_id.in_(session_ids)))
            db.execute(delete(ChatSession).where(ChatSession.user_id.in_(user_ids)))
            db.execute(delete(PhotoDraft).where(PhotoDraft.user_id.in_(user_ids)))
            for model in (Concern, Report, Feedback, Reservation):
                db.execute(delete(model).where(model.user_id.in_(user_ids)))
            db.execute(delete(User).where(User.id.in_(user_ids)))
            db.commit()
    except Exception as exc:
        print("DELETED ACCOUNT PURGE ERROR:", repr(exc)[:200])


def list_users(db: Session):
    from app.services.common import row_to_dict
    private_images = ("verification_document", "verification_cor_document", "verification_id_back_document",
                      "face_image", "face_scan_pdf", "verification_document_storage_key",
                      "verification_cor_storage_key", "verification_id_back_storage_key",
                      "face_image_storage_key", "face_scan_pdf_storage_key")
    columns = [getattr(User, column.key) for column in User.__table__.columns
               if column.key not in private_images]
    users = db.execute(select(User).options(load_only(*columns))
                       .order_by(User.created_at.desc(), User.id.desc())).scalars()
    return [row_to_dict(u, exclude=private_images) for u in users]


def count_role(db: Session, role):
    return db.execute(select(func.count()).select_from(User)
                      .where(User.role == role, User.deleted_at.is_(None))).scalar_one()
