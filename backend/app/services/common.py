"""
services/common.py - helpers shared by the concern/report/feedback/
reservation services: statuses, validation, and generic queries.
"""

import math
import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.models import Concern, Feedback, Report, Reservation, User

# ------------------------------------------------------------ statuses
WORKFLOW_STATUSES = ["Pending", "Under Review", "In Progress", "Resolved", "Rejected"]
FEEDBACK_STATUSES = ["Pending", "Forwarded", "Reviewed"]
RESERVATION_STATUSES = ["Pending", "Approved", "Rejected", "Cancelled"]

TABLE_STATUSES = {
    "concerns": WORKFLOW_STATUSES,
    "reports": WORKFLOW_STATUSES,
    "feedback": FEEDBACK_STATUSES,
    "reservations": RESERVATION_STATUSES,
}

# Fixed table names -> models (SQL is never built from user input)
MODELS = {"concerns": Concern, "reports": Report, "feedback": Feedback, "reservations": Reservation}

# Columns shown in tables: (header, key, private)
# private=True means only admins see the column.
COLUMNS = {
    "concerns": [
        ("ID", "id", False), ("Submitted", "created_at", False),
        ("Name", "reporter_name", True), ("Email", "reporter_email", True),
        ("From", "submitter_role", True),
        ("Department", "submitter_department", True),
        ("Type", "concern_type", False), ("Location", "location", False),
        ("Room", "room", False), ("Description", "description", False),
        ("Assigned department", "assigned_admin_email", True),
        ("Admin update", "admin_feedback", False), ("Status", "status", False),
    ],
    "reports": [
        ("ID", "id", False), ("Submitted", "created_at", False),
        ("Reporter", "reporter_name", True), ("Email", "reporter_email", True),
        ("From", "submitter_role", True),
        ("Department", "submitter_department", True),
        ("Flags", "flags", True),
        ("Type", "report_type", False), ("Location", "location", False),
        ("Area", "area", False), ("Room", "room", False),
        ("Description", "description", False),
        ("Status", "status", False), ("Assigned administrator", "assigned_admin_email", True),
        ("Admin update", "admin_feedback", False),
    ],
    "feedback": [
        ("ID", "id", False), ("Submitted", "created_at", False),
        ("Name", "name", True), ("Email", "email", True),
        ("From", "submitter_role", True),
        ("Area / Feature", "area", False), ("Category", "feedback_scope", False),
        ("Type", "feedback_type", False),
        ("Message", "message", False),
        ("Admin response", "admin_response", False), ("Status", "status", False),
        ("Forwarded by", "forwarded_by", True), ("Forwarded at", "forwarded_at", True),
    ],
    "reservations": [
        ("ID", "id", False), ("Submitted", "created_at", False),
        ("Requester", "requester_name", True), ("Email", "requester_email", True),
        ("From", "submitter_role", True),
        ("Facility", "facility", False), ("Purpose", "purpose", False),
        ("Date", "reservation_date", False), ("Time", "time_range", False),
        ("Additional info", "additional_info", False), ("Status", "status", False),
        ("Reviewed by", "reviewed_by", True), ("Reviewed at", "reviewed_at", True),
        ("Review note", "review_note", True),
    ],
}


class ValidationError(Exception):
    """Raised with a message that is safe to show to the user."""


# ---------------------------------------------------------- validation
def now():
    # Store submission timestamps in campus local time, regardless of the
    # server's configured timezone. Keep the database value naive for the
    # existing DateTime columns, but retain second-level precision.
    return datetime.now(ZoneInfo("Asia/Manila")).replace(tzinfo=None, microsecond=0)


def assigned_report_admin(report_type):
    """Route a report by category, falling back to the first configured admin."""
    admins = sorted(config.admin_emails())
    routes = config.report_admin_routing()
    email = routes.get((report_type or "").strip().lower()) or routes.get("default")
    return email if email in config.admin_emails() else (admins[0] if admins else None)


def now_str():
    return now().strftime("%Y-%m-%d %H:%M:%S")


def clean_text(value, label, max_len=200, required=True):
    value = (value or "").strip()
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)  # control chars
    if required and not value:
        raise ValidationError(f"{label} is required.")
    if len(value) > max_len:
        raise ValidationError(f"{label} must be {max_len} characters or fewer.")
    return value


def clean_coordinates(latitude, longitude):
    latitude = "" if latitude is None else str(latitude).strip()
    longitude = "" if longitude is None else str(longitude).strip()
    if not latitude and not longitude:
        return None, None
    if not latitude or not longitude:
        raise ValidationError("A map pin must include both latitude and longitude.")
    try:
        latitude, longitude = float(latitude), float(longitude)
    except ValueError as error:
        raise ValidationError("Choose a valid map location.") from error
    if (not math.isfinite(latitude) or not math.isfinite(longitude)
            or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
        raise ValidationError("Choose a valid map location.")
    if not inside_nemsu_report_area(latitude, longitude):
        raise ValidationError("Choose a pin inside the NEMSU Tandag campus or Marihatag extension boundary.")
    return latitude, longitude


# Approximate NEMSU Tandag outline supplied by the user. Keep in sync with
# frontend/src/components/campusBoundary.js. Each tuple is (latitude, longitude).
NEMSU_TANDAG_BOUNDARY = (
    (9.03899, 126.21330),
    (9.04079, 126.21610),
    (9.03898, 126.21750),
    (9.03805, 126.21671),
    (9.03718, 126.21424),
)


def inside_nemsu_tandag(latitude, longitude):
    """Return whether coordinates fall inside the campus pin boundary (edge included)."""
    return _inside_boundary(latitude, longitude, NEMSU_TANDAG_BOUNDARY)


# Approximate Marihatag extension area around the user-provided R72V+VFW pin.
# Keep in sync with frontend/src/components/campusBoundary.js.
NEMSU_MARIHATAG_BOUNDARY = (
    (8.80258, 126.29337),
    (8.80248, 126.29366),
    (8.80232, 126.29365),
    (8.80203, 126.29353),
    (8.80190, 126.29349),
    (8.80199, 126.29334),
    (8.80200, 126.29310),
    (8.80229, 126.29308),
    (8.80242, 126.29325),
)


def inside_nemsu_report_area(latitude, longitude):
    """Allow report pins on Tandag Main or its Marihatag extension site."""
    return (_inside_boundary(latitude, longitude, NEMSU_TANDAG_BOUNDARY)
            or _inside_boundary(latitude, longitude, NEMSU_MARIHATAG_BOUNDARY))


def _inside_boundary(latitude, longitude, points):
    """Return whether coordinates fall inside a polygon, including its edge."""
    x, y = longitude, latitude
    inside = False
    for index, (yi, xi) in enumerate(points):
        yj, xj = points[index - 1]
        cross = (x - xi) * (yj - yi) - (y - yi) * (xj - xi)
        on_segment = (abs(cross) < 1e-10
                      and min(xi, xj) - 1e-10 <= x <= max(xi, xj) + 1e-10
                      and min(yi, yj) - 1e-10 <= y <= max(yi, yj) + 1e-10)
        if on_segment:
            return True
        intersects = ((yi > y) != (yj > y)) and x < ((xj - xi) * (y - yi)) / (yj - yi) + xi
        if intersects:
            inside = not inside
    return inside


def clean_location_and_coordinates(form, label="Location"):
    latitude, longitude = clean_coordinates(form.get("latitude"), form.get("longitude"))
    location = clean_text(form.get("location"), label, 120, required=False)
    if not location and latitude is None:
        raise ValidationError(f"{label} is required unless you place a map pin.")
    return location or "Pinned location", latitude, longitude


def clean_choice(value, label, options):
    value = (value or "").strip()
    if value not in options:
        raise ValidationError(f"Please choose a valid {label.lower()}.")
    return value


def clean_choice_other(form, field, label, options):
    """Like clean_choice, but when the user picks "Other" they must type what it is.

    The typed text arrives in form["<field>_other"] and is stored as "Other: <text>"
    (the column is 60 characters, so the text is limited to 50).
    """
    choice = clean_choice(form.get(field), label, options)
    if choice != "Other":
        return choice
    typed = clean_text(form.get(field + "_other"), f"Other {label.lower()}", 50)
    return f"Other: {typed}"


def clean_date(value, label, allow_future=True, allow_past=True):
    """Returns a datetime.date."""
    value = (value or "").strip()
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError(f"{label} must be a valid date.")
    today = datetime.now().date()
    if not allow_future and parsed > today:
        raise ValidationError(f"{label} cannot be in the future.")
    if not allow_past and parsed < today:
        raise ValidationError(f"{label} cannot be in the past.")
    return parsed


def clean_time(value, label):
    """Returns a datetime.time."""
    value = (value or "").strip()
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        raise ValidationError(f"{label} must be a valid time.")


# ------------------------------------------------------- serialisation
def row_to_dict(obj, exclude=()):
    """ORM row -> plain dict. Dates/times become the same text the old app used."""
    data = {}
    for column in obj.__table__.columns:
        if column.key in exclude:
            continue
        value = getattr(obj, column.key)
        if isinstance(value, datetime):
            value = value.strftime("%Y-%m-%d %I:%M:%S %p")
        elif isinstance(value, date):
            value = value.strftime("%Y-%m-%d")
        elif isinstance(value, time):
            value = value.strftime("%I:%M %p")
        data[column.key] = value
    return data


def _add_extras(data):
    if "start_time" in data:
        data["time_range"] = f'{data["start_time"]} - {data["end_time"]}'
    return data


# ------------------------------------------------------ generic queries
def _model(table):
    if table not in MODELS:
        raise ValueError("Unknown table")
    return MODELS[table]


def list_rows(db: Session, table, user_id=None, status=None, limit=None, sentiment=None):
    """Newest first. Optional filter by owner and/or status."""
    model = _model(table)
    query = select(model, User.role, User.department).outerjoin(User, User.id == model.user_id)
    if user_id is not None:
        query = query.where(model.user_id == user_id)
    if status:
        query = query.where(model.status == status)
    if sentiment and hasattr(model, "sentiment"):
        query = query.where(model.sentiment == sentiment)
    query = query.order_by(model.id.desc())
    if limit:
        query = query.limit(int(limit))
    rows = []
    for obj, role, department in db.execute(query).all():
        data = row_to_dict(obj)
        data["submitter_role"] = role
        data["submitter_department"] = department
        rows.append(_add_extras(data))
    return rows


def get_row(db: Session, table, row_id):
    obj = db.get(_model(table), row_id)
    return _add_extras(row_to_dict(obj)) if obj else None


def count_rows(db: Session, table, status=None, user_id=None, sentiment=None):
    model = _model(table)
    query = select(func.count()).select_from(model)
    if status:
        query = query.where(model.status == status)
    if sentiment:
        query = query.where(model.sentiment == sentiment)
    if user_id is not None:
        query = query.where(model.user_id == user_id)
    return db.execute(query).scalar_one()


def update_status(db: Session, table, row_id, status):
    model = _model(table)
    if status not in TABLE_STATUSES[table]:
        raise ValidationError("Invalid status.")
    obj = db.get(model, row_id)
    if obj is None:
        return False
    obj.status = status
    obj.updated_at = now()
    db.commit()
    return True
