"""
models.py - PostgreSQL tables.

users, admin_credentials, concerns, reports, feedback, reservations,
faculty_reports, rooms, campus_info, announcements, knowledge_documents.

(Faculty availability, rooms and campus information used to be CSV files.
They are normal tables now, so every part of the system reads one database.)
"""

from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index,
                        Integer, LargeBinary, String, Text, Time, func)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _now():
    return datetime.now().replace(microsecond=0)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('student','instructor','admin','super_admin')", name="users_role_check"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    google_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    role: Mapped[Optional[str]] = mapped_column(String(20))
    approval_status: Mapped[str] = mapped_column(String(20), default="Approved", nullable=False)
    registration_type: Mapped[Optional[str]] = mapped_column(String(20))
    student_id: Mapped[Optional[str]] = mapped_column(String(50))
    department: Mapped[Optional[str]] = mapped_column(String(120))
    verification_document: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    verification_content_type: Mapped[Optional[str]] = mapped_column(String(100))
    verification_filename: Mapped[Optional[str]] = mapped_column(String(255))
    verification_document_kind: Mapped[Optional[str]] = mapped_column(String(20))
    verification_document_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    verification_cor_document: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    verification_cor_content_type: Mapped[Optional[str]] = mapped_column(String(100))
    verification_cor_filename: Mapped[Optional[str]] = mapped_column(String(255))
    verification_cor_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    verification_id_back_document: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    verification_id_back_content_type: Mapped[Optional[str]] = mapped_column(String(100))
    verification_id_back_filename: Mapped[Optional[str]] = mapped_column(String(255))
    verification_id_back_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    verification_ai_note: Mapped[Optional[str]] = mapped_column(Text)
    face_image: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    face_image_content_type: Mapped[Optional[str]] = mapped_column(String(100))
    face_image_filename: Mapped[Optional[str]] = mapped_column(String(255))
    face_image_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    face_login_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    face_login_consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    face_login_image: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    face_login_image_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    face_scan_pdf: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    face_scan_pdf_filename: Mapped[Optional[str]] = mapped_column(String(255))
    face_scan_pdf_storage_key: Mapped[Optional[str]] = mapped_column(String(500))
    face_review_status: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)
    # First-level account check by a report manager: Unreviewed | Checked | Flagged.
    review_status: Mapped[str] = mapped_column(String(20), default="Unreviewed", nullable=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(255))
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    review_note: Mapped[Optional[str]] = mapped_column(String(500))
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    last_login: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    suspension_type: Mapped[Optional[str]] = mapped_column(String(20))
    suspension_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    purge_after: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)


class UserPresence(Base):
    """Most recent foreground heartbeat for showing a short-lived online state."""
    __tablename__ = "user_presence"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class UserDailyActivity(Base):
    """Foreground usage seconds, accumulated per user and UTC calendar day."""
    __tablename__ = "user_daily_activity"
    __table_args__ = (Index("idx_user_daily_activity_date", "activity_date"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    activity_date: Mapped[date] = mapped_column(Date, primary_key=True)
    active_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class RegistrationHelpMessage(Base):
    """Pre-account help requests from students and instructors having signup trouble."""
    __tablename__ = "registration_help_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    applicant_type: Mapped[str] = mapped_column(String(20), nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="Registration", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="New", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class AdminCredential(Base):
    __tablename__ = "admin_credentials"

    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class AdminActivityLog(Base):
    """Audit trail for privileged account and system-control changes."""
    __tablename__ = "admin_activity_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_email: Mapped[Optional[str]] = mapped_column(String(255))
    details: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False, index=True)


class CampusDepartment(Base):
    __tablename__ = "campus_departments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    office: Mapped[Optional[str]] = mapped_column(String(160))


class AIProviderSetting(Base):
    __tablename__ = "ai_provider_settings"
    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Concern(Base):
    __tablename__ = "concerns"
    __table_args__ = (Index("idx_concerns_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reporter_name: Mapped[str] = mapped_column(String(200), nullable=False)
    reporter_email: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    room: Mapped[Optional[str]] = mapped_column(String(60))
    concern_type: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    concern_date: Mapped[date] = mapped_column(Date, nullable=False)
    image_filename: Mapped[Optional[str]] = mapped_column(String(100))
    resolution_image_filename: Mapped[Optional[str]] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default="Pending", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="Medium", nullable=False)
    sentiment: Mapped[Optional[str]] = mapped_column(String(10))        # Positive / Neutral / Negative / Mixed
    sentiment_score: Mapped[Optional[int]] = mapped_column(Integer)      # -100 .. 100
    source: Mapped[str] = mapped_column(String(10), default="form", nullable=False)
    ai_status: Mapped[Optional[str]] = mapped_column(String(15))
    ai_analysis: Mapped[Optional[str]] = mapped_column(Text)
    ai_provider: Mapped[Optional[str]] = mapped_column(String(80))
    verification: Mapped[Optional[str]] = mapped_column(String(20), default="Unverified")
    verification_note: Mapped[Optional[str]] = mapped_column(String(500))
    verified_by: Mapped[Optional[str]] = mapped_column(String(255))
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    noticed_when: Mapped[Optional[str]] = mapped_column(String(120))
    observed_cause: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    assigned_admin_email: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    admin_feedback: Mapped[Optional[str]] = mapped_column(Text)
    workflow_review: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)
    workflow_review_note: Mapped[Optional[str]] = mapped_column(String(500))
    workflow_reviewed_by: Mapped[Optional[str]] = mapped_column(String(255))
    workflow_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (Index("idx_reports_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    reporter_name: Mapped[str] = mapped_column(String(200), nullable=False)
    reporter_email: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    area: Mapped[Optional[str]] = mapped_column(String(120))
    room: Mapped[Optional[str]] = mapped_column(String(60))
    report_type: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    report_date: Mapped[date] = mapped_column(Date, nullable=False)
    image_filename: Mapped[Optional[str]] = mapped_column(String(100))
    resolution_image_filename: Mapped[Optional[str]] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default="Pending", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="Medium", nullable=False)
    sentiment: Mapped[Optional[str]] = mapped_column(String(10))        # Positive / Neutral / Negative / Mixed
    sentiment_score: Mapped[Optional[int]] = mapped_column(Integer)      # -100 .. 100
    # --- photo reports (AI-assisted). Plain form reports leave these empty / default.
    source: Mapped[str] = mapped_column(String(10), default="form", nullable=False)   # form | photo
    ai_status: Mapped[Optional[str]] = mapped_column(String(15))      # analyzed | unavailable
    ai_analysis: Mapped[Optional[str]] = mapped_column(Text)          # JSON, UNVERIFIED model output
    ai_provider: Mapped[Optional[str]] = mapped_column(String(80))
    urgent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)       # possible hazard
    noticed_when: Mapped[Optional[str]] = mapped_column(String(120))
    observed_cause: Mapped[Optional[str]] = mapped_column(String(500))
    assigned_admin_email: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    admin_feedback: Mapped[Optional[str]] = mapped_column(Text)
    verification: Mapped[Optional[str]] = mapped_column(String(20))   # Unverified | Confirmed | Not confirmed
    verification_note: Mapped[Optional[str]] = mapped_column(String(500))
    verified_by: Mapped[Optional[str]] = mapped_column(String(255))
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    workflow_review: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)
    workflow_review_note: Mapped[Optional[str]] = mapped_column(String(500))
    workflow_reviewed_by: Mapped[Optional[str]] = mapped_column(String(255))
    workflow_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (Index("idx_feedback_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str] = mapped_column(String(120), nullable=False)
    feedback_type: Mapped[str] = mapped_column(String(60), nullable=False)
    feedback_scope: Mapped[str] = mapped_column(String(20), default="campus", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    feedback_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="Pending", nullable=False)
    admin_response: Mapped[Optional[str]] = mapped_column(Text)
    response_by_email: Mapped[Optional[str]] = mapped_column(String(255))
    response_by_name: Mapped[Optional[str]] = mapped_column(String(200))
    response_by_role: Mapped[Optional[str]] = mapped_column(String(20))
    response_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    forwarded_to_super_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    forwarded_by: Mapped[Optional[str]] = mapped_column(String(255))
    forwarded_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    sentiment: Mapped[Optional[str]] = mapped_column(String(10))        # Positive / Neutral / Negative / Mixed
    sentiment_score: Mapped[Optional[int]] = mapped_column(Integer)      # -100 .. 100
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        Index("idx_reservations_user", "user_id"),
        Index("idx_reservations_slot", "facility", "reservation_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    requester_name: Mapped[str] = mapped_column(String(200), nullable=False)
    requester_email: Mapped[str] = mapped_column(String(255), nullable=False)
    facility: Mapped[str] = mapped_column(String(120), nullable=False)
    purpose: Mapped[str] = mapped_column(String(300), nullable=False)
    reservation_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    additional_info: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="Pending", nullable=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(255))
    reviewed_by_name: Mapped[Optional[str]] = mapped_column(String(200))
    reviewed_by_role: Mapped[Optional[str]] = mapped_column(String(20))
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    review_note: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class FacultyReport(Base):
    """Instructor absence reports. The AI answers availability questions from this table."""
    __tablename__ = "faculty_reports"
    __table_args__ = (Index("idx_faculty_email", "instructor_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instructor: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_return: Mapped[date] = mapped_column(Date, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="Absent", nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), default="Approved", nullable=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(255))
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    review_note: Mapped[Optional[str]] = mapped_column(String(500))
    instructor_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    building: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    floor: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    department: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    room_type: Mapped[str] = mapped_column(String(60), default="", nullable=False)
    capacity: Mapped[str] = mapped_column(String(10), default="", nullable=False)
    equipment: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    available_days: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    available_time: Mapped[str] = mapped_column(String(80), default="", nullable=False)


class RoomSeedVersion(Base):
    """Fingerprint of the room CSV last applied to the room directory."""
    __tablename__ = "room_seed_versions"

    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class CampusInfo(Base):
    """Question/answer facts the AI uses before it ever calls the language model."""
    __tablename__ = "campus_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic: Mapped[str] = mapped_column(String(80), nullable=False)
    keywords: Mapped[str] = mapped_column(String(500), nullable=False)
    answer: Mapped[str] = mapped_column(String(2000), nullable=False)


class Announcement(Base):
    """News the admin feeds to the AI: announcements, events, champions, updates."""
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(30), default="Announcement", nullable=False)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)   # show from
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)     # show until
    created_by_name: Mapped[str] = mapped_column(String(200), default="Administration", nullable=False)
    created_by_role: Mapped[str] = mapped_column(String(20), default="admin", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class KnowledgeDocument(Base):
    """Legacy website-crawled document retained for admin inspection only.

    Chatbot retrieval excludes this table; NEMSU-specific answers use supplied campus datasets.
    `source_url` is unique so historical imports did not store the same URL twice.
    """
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_url: Mapped[str] = mapped_column(String(2000), nullable=False, unique=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    author: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now,
                                                 nullable=False)


# Topics are unique ignoring upper/lower case.
Index("uq_campus_topic_lower", func.lower(CampusInfo.topic), unique=True)

class ChatSession(Base):
    """One saved conversation with NEMSAI. Deleted automatically after CHAT_HISTORY_DAYS."""
    __tablename__ = "chat_sessions"
    __table_args__ = (Index("idx_chat_sessions_user", "user_id", "updated_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("idx_chat_messages_session", "session_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False)          # "user" or "ai"
    text: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[Optional[str]] = mapped_column(Text)                   # JSON: type, map, suggestions
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)


class PhotoDraft(Base):
    """A photo the student sent for an AI check but has not submitted yet. Never shown to
    administrators. Deleted when submitted, discarded or after PHOTO_DRAFT_HOURS."""
    __tablename__ = "photo_drafts"
    __table_args__ = (Index("idx_photo_drafts_user", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    image_filename: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    location: Mapped[Optional[str]] = mapped_column(String(120))
    noticed_when: Mapped[Optional[str]] = mapped_column(String(120))
    observed_cause: Mapped[Optional[str]] = mapped_column(String(500))
    analysis: Mapped[Optional[str]] = mapped_column(Text)             # JSON result of the last check
    ai_provider: Mapped[Optional[str]] = mapped_column(String(80))
    session_id: Mapped[Optional[int]] = mapped_column(ForeignKey("chat_sessions.id", ondelete="SET NULL"))
    checks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, nullable=False)
