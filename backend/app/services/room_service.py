"""
services/room_service.py - room information (rooms table).

Room records are loaded from campus_data_migrated.csv at startup and can also be
managed from the super admin dashboard.
"""

import csv
import hashlib
import logging
import re

from sqlalchemy import String, and_, case, cast, delete, func, or_, select
from sqlalchemy.orm import Session

from app.models import CampusDepartment, Reservation, Room, RoomSeedVersion
from app.services.common import ValidationError, clean_text, now, row_to_dict

FIELDS = ["room_id", "name", "building", "floor", "room_type", "capacity", "equipment", "status",
          "available_days", "available_time"]
TANDAG_DEPARTMENTS = [
    ("COA", "College of Accountancy"),
    ("CAS", "College of Arts and Sciences"),
    ("CBM", "College of Business and Management"),
    ("CET", "College of Engineering and Technology"),
    ("CITE", "College of Information Technology Education"),
    ("CTE", "College of Teacher Education"),
    ("COL", "College of Law"),
    ("COM", "College of Medicine"),
    ("GS", "Graduate Studies"),
]


def list_rooms(db: Session):
    rows = db.execute(select(Room).order_by(Room.id)).scalars()
    return [row_to_dict(r) for r in rows]


def list_public_rooms(db: Session):
    """Room directory for instructors; internal room IDs are admin-only."""
    current = now()
    reservations = db.scalars(select(Reservation).where(
        Reservation.status.in_(("Pending", "Approved")),
        Reservation.reservation_date >= current.date(),
    ).order_by(Reservation.reservation_date, Reservation.start_time)).all()
    by_facility = {}
    for reservation in reservations:
        if reservation.reservation_date == current.date() and reservation.end_time <= current.time():
            continue
        key = (reservation.facility or "").strip().casefold()
        by_facility.setdefault(key, []).append({
            "status": reservation.status,
            "date": reservation.reservation_date.isoformat(),
            "start_time": reservation.start_time.strftime("%I:%M %p"),
            "end_time": reservation.end_time.strftime("%I:%M %p"),
        })
    result = []
    for room in list_rooms(db):
        public_room = {key: value for key, value in room.items() if key not in ("id", "room_id")}
        public_room["upcoming_reservations"] = by_facility.get((room.get("name") or "").strip().casefold(), [])
        result.append(public_room)
    return result


def list_department_options(db: Session):
    """Return the Tandag campus departments plus configured and room departments."""
    options = [{"value": code, "label": f"{name} ({code})"}
               for code, name in TANDAG_DEPARTMENTS]
    known = {code.casefold() for code, _ in TANDAG_DEPARTMENTS}
    known.update(name.casefold() for _, name in TANDAG_DEPARTMENTS)
    configured_departments = db.scalars(
        select(CampusDepartment.name).order_by(CampusDepartment.name)
    ).all()
    extra_departments = db.query(Room.department).distinct().all()
    # Legacy room data used these building labels as department names. The
    # canonical department options above already represent the same units.
    duplicate_department_labels = {
        "cite department", "educ department", "graduate school department",
    }
    extras = [name for name in configured_departments
              if name and name.strip().casefold() not in duplicate_department_labels]
    extras.extend(value for value, in extra_departments
                  if value and value.strip().casefold() not in duplicate_department_labels)
    options.extend(
        {"value": value, "label": value}
        for value in sorted(set(extras), key=lambda item: item.casefold())
        if value.casefold() not in known
    )
    return options


def list_building_options(db: Session):
    """Return building labels, excluding labels already listed as departments."""
    from app import config

    path = config.ROOM_SEED_CSV
    if not path.exists():
        return []
    try:
        with path.open("r", newline="", encoding="utf-8-sig") as source:
            buildings = {
                _csv_value(row, "building", "building/department").strip()
                for row in csv.DictReader(source)
                if _csv_value(row, "building", "building/department").strip()
            }
    except (OSError, csv.Error) as exc:
        logging.warning("Could not read room building options from %s: %s", path, exc)
        return []
    buildings.update({"Midwifery", "College of Medicine"})
    department_labels = {
        option["label"].strip().casefold()
        for option in list_department_options(db)
        if option.get("label")
    }
    buildings = {building for building in buildings
                 if building.casefold() not in department_labels
                 and "department" not in building.casefold()}
    return [{"value": value, "label": value}
            for value in sorted(buildings, key=str.casefold)]


def list_rooms_page(db: Session, page=1, page_size=100, search="", department="", building=""):
    query = select(Room)
    if department:
        selected = department.strip().casefold()
        aliases = {selected}
        for code, name in TANDAG_DEPARTMENTS:
            if selected in {code.casefold(), name.casefold()}:
                aliases.update((code.casefold(), name.casefold()))
        # Numbered units (for example CAS1) belong under their base department.
        department_matches = [func.lower(func.trim(Room.department)).in_(aliases)]
        department_matches.extend(
            func.lower(func.trim(Room.department)).like(f"{alias}%")
            for alias in aliases
        )
        # Building is a fallback department label for legacy records only.
        # Once a room has an explicit department, changing it must remove the
        # room from filters for its former building/department label.
        legacy_building_match = and_(
            or_(Room.department.is_(None), func.trim(Room.department) == ""),
            or_(func.lower(func.trim(Room.building)).in_(aliases), *(
                func.lower(func.trim(Room.building)).like(f"{alias}%")
                for alias in aliases
            )),
        )
        department_matches.append(legacy_building_match)
        query = query.where(or_(*department_matches))
    if building:
        selected = building.strip().casefold()
        matching_buildings = {
            value.strip().casefold()
            for value, in db.query(Room.building).distinct().all()
            if value and value.strip().casefold() == selected
        }
        query = query.where(func.lower(func.trim(Room.building)).in_(matching_buildings or {selected}))
    if search:
        term = f"%{search.strip().lower()}%"
        query = query.where(or_(*(func.lower(cast(getattr(Room, field), String)).like(term)
                                  for field in FIELDS)))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Room.id).offset((page - 1) * page_size).limit(page_size)).all()
    return [row_to_dict(row) for row in rows], total


def import_rooms(db: Session, records):
    """Validate a room CSV as a whole, then insert/update rows in one transaction."""
    existing = {row.room_id.lower(): row for row in db.scalars(select(Room)).all()}
    used_ids = set(existing)
    seen = set()
    prepared = []
    for line_number, record in enumerate(records, start=2):
        values = _room_values(record)
        if not values["room_id"]:
            values["room_id"] = _next_room_id(used_ids | seen)
        key = values["room_id"].lower()
        if key in seen:
            raise ValidationError(f"Duplicate room ID on CSV row {line_number}: {values['room_id']}.")
        seen.add(key)
        prepared.append((key, values))
    for key, values in prepared:
        row = existing.get(key)
        if row is None:
            db.add(Room(**values))
        else:
            for field, value in values.items():
                setattr(row, field, value)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise ValidationError("Room import failed. No room changes were saved.")
    return len(prepared)


def count_rooms(db: Session):
    """Return the number of room records saved in the system."""
    return db.scalar(select(func.count(Room.id))) or 0


def _csv_value(record, *names):
    """Read a CSV field while tolerating the source's original column labels."""
    normalized = {str(key).strip().casefold(): value for key, value in record.items() if key}
    return next((str(normalized[name.casefold()] or "").strip()
                 for name in names if name.casefold() in normalized), "")


def _room_seed_values(record):
    building = _csv_value(record, "building", "building/department")
    name = _csv_value(record, "name", "room / area", "room/office", "room/area")
    if len(name) > 80 and "mathematics and natural sciences" in name.casefold():
        name = "DMNS Office - Mathematics and Natural Sciences"
    capacity = _csv_value(record, "capacity", "room capacity").removesuffix(".0")
    department = _csv_value(record, "department")
    if not department and "department" in building.casefold():
        department = building
    return {
        "name": name,
        "building": building,
        "floor": _csv_value(record, "floor"),
        "department": department,
        "room_type": _csv_value(record, "room_type", "room type"),
        "capacity": capacity,
        "equipment": _csv_value(record, "equipment", "equipments/description"),
    }

def seed_from_csv(db: Session):
    """Add missing room locations from the migrated campus room CSV.

    Existing room records are matched by building, floor, and name and are left
    intact, including administrator edits. New records get the next numeric ID.
    """
    from app import config

    path = config.ROOM_SEED_CSV
    if not path.exists():
        return 0

    try:
        with path.open("r", newline="", encoding="utf-8-sig") as source:
            records = list(csv.DictReader(source))
    except (OSError, csv.Error) as exc:
        logging.warning("Could not read room seed CSV %s: %s", path, exc)
        return 0

    existing_rows = db.scalars(select(Room).order_by(Room.id)).all()
    by_place = {
        (row.building.casefold().strip(), row.floor.casefold().strip(), row.name.casefold().strip()): row
        for row in existing_rows
    }
    used_ids = {row.room_id.casefold() for row in existing_rows}
    added = 0

    for line_number, record in enumerate(records, start=2):
        values = _room_values(_room_seed_values(record))
        if not values["name"]:
            logging.warning("Skipping room seed CSV row %s without a room name.", line_number)
            continue
        place = tuple(values[key].casefold().strip() for key in ("building", "floor", "name"))
        if place in by_place:
            continue

        room_id = _next_room_id(used_ids)
        values.update(room_id=room_id, status="", available_days="", available_time="")
        room = Room(**values)
        db.add(room)
        by_place[place] = room
        used_ids.add(room_id.casefold())
        added += 1

    if added:
        db.commit()
    return added


def replace_rooms_from_csv(db: Session):
    """Replace the room directory with the complete, validated CSV dataset."""
    from app import config

    path = config.ROOM_SEED_CSV
    if not path.exists():
        raise ValidationError("The bundled campus_data_migrated.csv room dataset is missing from the backend.")

    try:
        with path.open("r", newline="", encoding="utf-8-sig") as source:
            records = list(csv.DictReader(source))
    except (OSError, csv.Error) as exc:
        raise ValidationError("campus_data_migrated.csv could not be read.") from exc
    if not records:
        raise ValidationError("campus_data_migrated.csv has no room records; the current directory was not changed.")

    prepared = []
    places = set()
    for line_number, record in enumerate(records, start=2):
        values = _room_values(_room_seed_values(record))
        place = tuple(values[key].casefold().strip() for key in ("building", "floor", "name"))
        if place in places:
            raise ValidationError(f"Duplicate room location on campus_data_migrated.csv row {line_number}.")
        places.add(place)
        values["room_id"] = f"{len(prepared) + 1:06d}"
        _validate_availability(values)
        prepared.append(values)

    try:
        db.execute(delete(Room))
        db.add_all(Room(**values) for values in prepared)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ValidationError("Room replacement failed. The existing directory was retained.") from exc
    return len(prepared)


def sync_room_seed(db: Session):
    """Apply each changed room CSV once; preserve admin edits on normal restarts."""
    from app import config

    path = config.ROOM_SEED_CSV
    try:
        fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ValidationError("The bundled campus_data_migrated.csv room dataset is missing or unreadable.") from exc

    state = db.get(RoomSeedVersion, "room_directory")
    if state and state.fingerprint == fingerprint:
        return 0

    replaced = replace_rooms_from_csv(db)
    if state is None:
        db.add(RoomSeedVersion(name="room_directory", fingerprint=fingerprint))
    else:
        state.fingerprint = fingerprint
    db.commit()
    return replaced


def add_room(db: Session, form):
    values = _room_values(form)
    _validate_availability(values)
    if not values["room_id"]:
        values["room_id"] = _next_room_id(
            {room_id.lower() for room_id in db.scalars(select(Room.room_id)).all()})
    exists = db.execute(select(Room.id).where(
        func.lower(Room.room_id) == values["room_id"].lower())).first()
    if exists:
        raise ValidationError("That room ID already exists.")
    db.add(Room(**values))
    db.commit()


def _room_values(form):
    return {
        "room_id": clean_text(form.get("room_id"), "Room ID", 30, required=False),
        "name": clean_text(form.get("name"), "Name", 80),
        "building": clean_text(form.get("building"), "Building", 80, required=False),
        "floor": clean_text(form.get("floor"), "Floor", 40, required=False),
        "department": clean_text(form.get("department"), "Department", 80, required=False),
        "room_type": clean_text(form.get("room_type"), "Room type", 60, required=False),
        "capacity": clean_text(form.get("capacity"), "Capacity", 10, required=False),
        "equipment": clean_text(form.get("equipment"), "Equipment", 500, required=False),
        "status": clean_text(form.get("status"), "Status", 40, required=False),
        "available_days": clean_text(form.get("available_days"), "Days available", 120, required=False),
        "available_time": clean_text(form.get("available_time"), "Available time", 80, required=False),
    }


def _validate_availability(values):
    if (values["status"] or "").casefold() == "available":
        room_type = (values["room_type"] or "").casefold()
        if any(term in room_type for term in ("restroom", "bathroom", "washroom", "comfort room", "toilet")) \
                or re.search(r"\bcr\b", room_type):
            values["available_days"] = "Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday"
            values["available_time"] = "All day"
            return
        if not values["available_days"] or not values["available_time"]:
            raise ValidationError("Enter the days and hours when this room is available.")
    else:
        values["available_days"] = ""
        values["available_time"] = ""


def _next_room_id(used_ids):
    """Create the next zero-padded numeric room ID."""
    numbers = [int(room_id) for room_id in used_ids
               if re.fullmatch(r"\d{6}", room_id)]
    number = max(numbers, default=0) + 1
    while f"{number:06d}".lower() in used_ids:
        number += 1
    return f"{number:06d}"


def update_room(db: Session, row_id, form):
    row = db.get(Room, row_id)
    if row is None:
        raise ValidationError("Room not found.")
    values = _room_values(form)
    values["room_id"] = values["room_id"] or row.room_id
    _validate_availability(values)
    exists = db.execute(select(Room.id).where(
        func.lower(Room.room_id) == values["room_id"].lower(), Room.id != row_id)).first()
    if exists:
        raise ValidationError("That room ID already exists.")
    for key, value in values.items():
        setattr(row, key, value)
    db.commit()


def delete_room(db: Session, row_id):
    row = db.get(Room, row_id)
    if row is not None:
        db.delete(row)
        db.commit()


def facility_names(db: Session):
    """Names for the reservation form suggestions."""
    return [r["name"] or r["room_id"] for r in list_rooms(db)]


def extract_room_code(question):
    """'projector in Room 204 is broken' -> '204'"""
    match = re.search(r"\broom\s*#?\s*([a-z]?\d{1,6}[a-z]?)\b", question.lower())
    return match.group(1).upper() if match else None


def find_room(db: Session, code):
    code = (code or "").strip().lower()
    if not code:
        return None
    row = db.execute(select(Room).where(func.lower(Room.room_id).in_((code, f"room {code}")))).scalar_one_or_none()
    if row is not None:
        return row_to_dict(row)
    candidates = retrieve_rooms(db, code, limit=10)
    return next((r for r in candidates if code in (r.get("name") or "").lower().split()), None)


def find_mentioned_room(db: Session, question):
    """Find a room by its ID or full name when either appears in a message."""
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    for room in retrieve_rooms(db, question, limit=20):
        aliases = [room.get("name", "")]
        room_id = (room.get("room_id") or "").strip()
        if room_id:
            aliases.append(room_id)
        for alias in aliases:
            alias = " ".join(re.sub(r"[^a-z0-9]+", " ", alias.lower()).split())
            if alias and re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", normalized):
                return room
    return None


def is_room_location_question(question):
    """Recognize common location wording, including the typo 'were' for 'where'."""
    q = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    return (any(word in q.split() for word in ("where", "wheres", "were", "wher", "located", "locate", "location",
                                                "find", "found", "asa", "nasaan", "diin", "saan", "dapit","hain"))
            and any(word in q.split() for word in ("room", "classroom", "laboratory", "laboratories",
                                                    "lab", "labs", "this", "that", "it")))


def is_room_details_question(question):
    q = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    tokens = set(q.split())
    has_room_subject = bool(tokens & {"room", "rooms", "classroom", "classrooms", "laboratory", "laboratories", "lab", "labs"})
    asks_detail = bool(tokens & {"capacity", "equipment", "available", "availability", "status", "type",
                                 "details", "information", "department", "college", "unit", "belongs"})
    return has_room_subject and asks_detail


def is_room_information_question(question):
    q = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    tokens = set(q.split())
    has_room_subject = bool(tokens & {"room", "rooms", "classroom", "classrooms", "laboratory", "laboratories", "lab", "labs"})
    has_question_shape = bool(tokens & {"what", "which", "where", "wheres", "were", "how", "do", "does", "is", "are", "can", "have", "has", "available", "availability", "list", "show", "find", "tell"})
    detail_words = {"capacity", "equipment", "status", "type", "building", "projector", "projectors",
                    "computer", "computers", "pc", "pcs", "aircon", "air", "conditioning", "whiteboard",
                    "sound", "screen", "television", "tv", "laboratory", "laboratories", "lab", "labs",
                    "classroom", "classrooms", "cite", "ict", "cbm", "cas", "cte", "near", "gate", "canteen", "library",
                    "department", "departments", "college", "unit", "belongs", "belong"}
    return has_room_subject and has_question_shape and bool(tokens & detail_words)


def is_room_list_question(question):
    q = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    tokens = set(q.split())
    has_room_subject = bool(tokens & {"room", "rooms", "classroom", "classrooms", "laboratory", "laboratories", "lab", "labs"})
    asks_for_set = bool(tokens & {"available", "availability", "vacant", "free", "open", "list", "show", "all", "which", "any", "unoccupied",
                                  "count", "number", "total", "many"})
    specific_detail = bool(tokens & {"projector", "projectors", "computer", "computers", "pc", "pcs", "ac", "air", "aircon", "conditioning", "capacity", "equipment", "status", "type"})
    explicit_list = bool(tokens & {"list", "show", "all"})
    return has_room_subject and asks_for_set and (explicit_list or not specific_detail)


def list_room_preview(db: Session, limit=20):
    return [row_to_dict(row) for row in db.scalars(select(Room).order_by(Room.id).limit(limit)).all()]


_ROOM_RETRIEVAL_STOPWORDS = {
    "a", "about", "all", "an", "and", "are", "at", "can", "classroom",
    "classrooms", "do", "does", "find", "for", "have", "how", "i", "in", "is", "it", "me", "my",
    "of", "on", "or", "our", "please", "room", "rooms", "show", "the", "there", "this", "to",
    "today", "tell", "what", "when", "where", "wheres", "were", "which", "with", "you", "your",
    "mean", "name", "names",
    "capacity", "equipment", "status", "type", "details", "information", "located", "location", "near",
    "asa", "saan", "nasaan", "diin", "dapit", "ang", "sa", "naa", "naay", "ba", "bay", "mga", "nga", "unsa", "unsay",
}
_ROOM_SYNONYMS = {
    "labs": {"lab", "laboratory"}, "lab": {"laboratory"}, "laboratories": {"laboratory", "lab"},
    "restroom": {"restrooms", "comfort", "cr", "toilet", "washroom", "bathroom"},
    "restrooms": {"restroom", "comfort", "cr", "toilet", "washroom", "bathroom"},
    "comfort": {"restroom", "restrooms", "cr", "toilet", "washroom", "bathroom"},
    "cr": {"restroom", "restrooms", "comfort", "toilet", "washroom", "bathroom"},
    "toilet": {"toilets", "restroom", "restrooms", "comfort", "cr", "washroom", "bathroom"},
    "toilets": {"toilet", "restroom", "restrooms", "comfort", "cr", "washroom", "bathroom"},
    "washroom": {"restroom", "restrooms", "comfort", "cr", "toilet", "bathroom"},
    "washrooms": {"restroom", "restrooms", "comfort", "cr", "toilet", "bathroom"},
    "bathroom": {"bathrooms", "restroom", "restrooms", "comfort", "cr", "toilet", "washroom"},
    "bathrooms": {"bathroom", "restroom", "restrooms", "comfort", "cr", "toilet", "washroom"},
    "computers": {"computer", "pcs", "pc"}, "computer": {"computers", "pcs"},
    "projectors": {"projector"}, "projector": {"projectors"}, "ac": {"air conditioning", "aircon"},
    "aircon": {"ac", "air conditioning"}, "air": {"aircon", "ac"},
    "vacant": {"available", "free"}, "free": {"available", "vacant"},
}
_ROOM_SEARCH_FIELDS = ((Room.room_id, 12), (Room.name, 8), (Room.building, 5), (Room.floor, 4),
                       (Room.room_type, 4), (Room.equipment, 4), (Room.status, 2), (Room.capacity, 2),
                       (Room.available_days, 3), (Room.available_time, 3))


def retrieve_rooms(db: Session, question, limit=5):
    """Lexically retrieve a small, ranked set of room records for grounded answers."""
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    terms = []
    for word in normalized.split():
        if word in _ROOM_RETRIEVAL_STOPWORDS or len(word) < 2:
            continue
        terms.append(word)
        terms.extend(_ROOM_SYNONYMS.get(word, ()))
    terms = list(dict.fromkeys(terms))[:12]
    if not terms:
        return []

    matches = []
    score = None
    for term in terms:
        for column, weight in _ROOM_SEARCH_FIELDS:
            condition = column.ilike(f"%{term}%")
            matches.append(condition)
            weighted_hit = case((condition, weight), else_=0)
            score = weighted_hit if score is None else score + weighted_hit
    query = (select(Room).where(or_(*matches)).order_by(score.desc(), Room.id).limit(max(1, min(int(limit), 100))))
    rows = [row_to_dict(row) for row in db.scalars(query).all()]
    if any(word in normalized.split() for word in ("available", "availability", "vacant", "free", "open", "unoccupied")):
        available = [row for row in rows if _is_free(row)]
        if available:
            return available
    return rows


def _room_title(room, include_id=False):
    # Room IDs are internal directory keys and should never appear in chat answers.
    return (room.get("name") or "").strip() or "Room"


def room_location_reply(room, include_id=False):
    name = _room_title(room, include_id)
    building = room.get("building")
    if building:
        floor = room.get("floor")
        floor_text = f" on the **{floor}**" if floor else ""
        return f"**{name}** is in **{building}**{floor_text}."
    return f"I found **{name}**, but its building location hasn't been added yet."


def building_location_reply(db: Session, question):
    """Answer a building location question from the room directory."""
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).split())
    words = set(normalized.split())
    if not words.intersection({"where", "wheres", "were", "located", "locate", "location",
                               "find", "found", "asa", "nasaan", "diin", "saan", "dapit", "hain"}):
        return None

    query = f" {normalized} "
    def matching_records(records):
        matches = []
        for building, department, floor in records:
            building = (building or "").strip()
            if not building:
                continue
            matched_length = 0
            for alias in (building, department or ""):
                alias_words = " ".join(re.sub(r"[^a-z0-9]+", " ", alias.lower()).split())
                if alias_words and f" {alias_words} " in query:
                    matched_length = max(matched_length, len(alias_words.split()))
            if matched_length:
                matches.append((building, department or "", floor, matched_length))
        return matches

    records = db.execute(select(Room.building, Room.department, Room.floor)).all()
    matches = matching_records(records)
    if not matches:
        from app import config
        try:
            with config.ROOM_SEED_CSV.open("r", newline="", encoding="utf-8-sig") as source:
                seed_records = [
                    (values["building"], values["department"], values["floor"])
                    for values in (_room_seed_values(row) for row in csv.DictReader(source))
                ]
        except (OSError, csv.Error) as exc:
            logging.warning("Could not read room seed for building location query: %s", exc)
            return None
        matches = matching_records(seed_records)
    buildings = {}
    for building, department, floor, matched_length in matches:
        record = buildings.setdefault(building, {"department": department or "", "floors": set()})
        record["matched_length"] = max(record.get("matched_length", 0), matched_length)
        if floor:
            record["floors"].add(floor.strip())

    if not buildings:
        return None
    building = max(buildings, key=lambda label: buildings[label]["matched_length"])
    details = buildings[building]
    department = details["department"]
    if department:
        reply = f"The **{department}** is in the **{building}** building."
    else:
        reply = f"**{building}** is a listed campus building."
    floors = sorted(details["floors"], key=lambda floor: (
        int(re.search(r"\d+", floor).group()) if re.search(r"\d+", floor) else 0,
        floor.casefold(),
    ))
    if floors:
        reply += f" The room directory lists rooms on the {', '.join(floors)}."
    return reply


def room_locations_reply(rooms, include_id=False):
    """List locations for matching rooms when a name refers to more than one room."""
    unique = {}
    for room in rooms:
        key = (room.get("room_id") or room.get("name") or "").lower()
        if key:
            unique[key] = room
    rooms = list(unique.values())
    if len(rooms) == 1:
        return room_location_reply(rooms[0], include_id)
    locations = sorted({room.get("building") for room in rooms if room.get("building")})
    if not locations:
        names = ", ".join(f"**{_room_title(room, include_id)}**" for room in rooms)
        return f"I found {names}, but their building locations haven't been added yet."
    location_text = ", ".join(f"**{location}**" for location in locations)
    listing = "\n".join(
        f"- **{_room_title(room, include_id)}**"
        for room in rooms)
    return f"These rooms are listed in {location_text}:\n{listing}"


def room_reply(room, include_id=False):
    name = _room_title(room, include_id)
    parts = [f"**{name}**"]
    for label, key in (("Building", "building"), ("Floor", "floor"), ("Department", "department"), ("Type", "room_type"),
                       ("Capacity", "capacity"), ("Equipment", "equipment"),
                       ("Status", "status"), ("Days available", "available_days"),
                       ("Available time", "available_time")):
        if key in ("available_days", "available_time") and not _is_free(room):
            continue
        if room.get(key) and not (key == "department" and
                                  room.get("department", "").casefold() == room.get("building", "").casefold()):
            parts.append(f"{label}: {room[key]}")
    return "\n".join(parts)


def room_department_reply(room, include_id=False):
    """Answer department questions from the room's recorded fields."""
    label = _room_title(room, include_id)
    name, building = room.get("name"), room.get("building")
    department = room.get("department")
    details = []
    if name:
        details.append(f"listed as **{name}**")
    if building:
        details.append(f"in **{building}**")
    if department:
        details.append(f"assigned to **{department}**")
    if not details:
        return f"I found {label}, but its room record doesn't include a department or building."
    reply = f"{label} is " + " ".join(details) + "."
    if not department:
        reply += " Its department has not been recorded separately."
    return reply


# ------------------------------------------------------------ room lists
_ROOM_STOPWORDS = {
    "what", "are", "is", "the", "available", "availability", "rooms", "room", "classroom",
    "classrooms", "in", "at", "of", "any", "there", "list", "show", "me", "all", "which",
    "vacant", "free", "open", "now", "today", "right", "can", "i", "use", "building", "a",
    "an", "and", "for", "do", "you", "have", "unoccupied", "currently", "tell", "nemsu",
    "mean", "name", "names",
    "campus", "campuses", "university", "overall", "entire", "universitywide",
    "tandag", "please", "to", "on", "my", "our", "need", "looking", "find",
    "but", "has", "it", "does", "still", "how", "many", "count", "number", "total",
    "department", "departments", "college", "colleges", "unit", "units", "for", "their",
    "pila", "kabuok", "daghan", "diay", "naa", "na", "ka", "ang", "sa",
}
_FREE_WORDS = ("avail", "vacant", "free", "open", "unoccupied")


def _is_free(room):
    status = (room.get("status") or "").lower()
    return any(w in status for w in _FREE_WORDS) and "not " not in status \
        and "unavail" not in status


def available_rooms(rooms):
    """Return room records whose status marks them as available."""
    return [room for room in rooms if _is_free(room)]


def room_filter_words(question_words):
    query = " ".join(question_words).lower()
    query = re.sub(r"\b(?:computer\s+science|comp\s+sci|com\s+sci|comscie|compsci|comsci|bscs)\b",
                   " cite ", query)
    words = re.sub(r"[^a-z0-9]+", " ", query).split()
    return [word for word in words if word not in _ROOM_STOPWORDS and (len(word) > 1 or word.isdigit())]


def filter_rooms(rooms, question_words):
    """Filter room rows using the same aliases as room list answers."""
    words = room_filter_words(question_words)
    if not words:
        return list(rooms)
    match_words = set(words)
    for word in words:
        match_words.update(_ROOM_SYNONYMS.get(word, ()))
    match_words = {part for word in match_words for part in word.split()}

    def matches(room):
        identity = " ".join(str(room.get(field) or "") for field in (
            "building", "floor", "department", "name", "room_id", "room_type"))
        identity = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", identity.lower()).split()) + " "
        # Keep a building/room number attached to its location rather than
        # letting it match an unrelated capacity or equipment value.
        if any(word.isdigit() for word in words):
            return all(f" {word} " in identity for word in words)
        text = " ".join(str(room.get(field) or "") for field in (
            "building", "floor", "department", "name", "room_id", "room_type",
            "equipment", "capacity", "status", "available_days", "available_time"))
        text = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split()) + " "
        return any(f" {word} " in text for word in match_words)

    return [room for room in rooms if matches(room)]


def filter_rooms_for_count(rooms, question_words):
    """Prefer a building's own name over incidental mentions of it in another location."""
    rooms = list(rooms)
    query = " ".join(question_words).lower()
    query = re.sub(r"\b(?:college\s+of\s+)?teacher\s+education\b|\beduc\b", " cte ", query)
    words = room_filter_words([query])
    if not words:
        return rooms

    building_names = {}
    for room in rooms:
        building = str(room.get("building") or "")
        normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", building.lower()).split())
        if normalized:
            building_names[normalized] = normalized.split()[0]

    room_type_words = {
        part
        for room in rooms
        for part in re.sub(r"[^a-z0-9]+", " ", str(room.get("room_type") or "").lower()).split()
    }
    building_terms = {
        word for word in words
        if word in building_names.values() and word not in room_type_words
    }
    if not building_terms:
        return filter_rooms(rooms, words)

    matched_buildings = {
        building for building, first_word in building_names.items()
        if first_word in building_terms
    }
    scoped_rooms = [
        room for room in rooms
        if " ".join(re.sub(r"[^a-z0-9]+", " ", str(room.get("building") or "").lower()).split())
        in matched_buildings
    ]
    remaining_words = [word for word in words if word not in building_terms]
    return filter_rooms(scoped_rooms, remaining_words) if remaining_words else scoped_rooms


def _room_line(r, include_id=False):
    department = r.get("department")
    building = r.get("building")
    details = [x for x in (f"department {department}" if department and department.lower() != (building or "").lower() else "",
                           building, r.get("floor"), r.get("room_type"),
                           f"capacity {r['capacity']}" if r.get("capacity") else "",
                           r.get("equipment"),
                           f"available {r.get('available_days')}" if _is_free(r) and r.get("available_days") else "",
                           f"{r.get('available_time')}" if _is_free(r) and r.get("available_time") else "") if x]
    status = r.get("status") or "status not set"
    return f"- **{_room_title(r, include_id)}**: " + \
        ", ".join(details + [status])


def rooms_answer(rooms, question_words, wants_available, include_id=False):
    """Pure function (easy to test): rooms = list of room dicts, question_words = tokens."""
    if not rooms:
        return ("There are no rooms in the campus room list yet. An administrator can add "
                "them in the admin dashboard under Rooms.")
    words = room_filter_words(question_words)
    scope = ""
    if words:
        found = filter_rooms(rooms, words)
        if not found:
            buildings = sorted({r["building"] for r in rooms if r["building"]})
            hint = f" Rooms are recorded for: {', '.join(buildings)}." if buildings else ""
            return f"I don't have any rooms recorded for \"{' '.join(words)}\".{hint}"
        rooms, scope = found, f" in {' '.join(words).upper()}"
    if wants_available:
        free = [r for r in rooms if _is_free(r)]
        if free:
            return f"Available rooms{scope}:\n" + "\n".join(_room_line(r, include_id) for r in free[:20]) + \
                (f"\n...and {len(free) - 20} more." if len(free) > 20 else "")
        return f"No rooms are marked as available{scope} right now."
    return f"Rooms{scope}:\n" + "\n".join(_room_line(r, include_id) for r in rooms[:20]) + \
        (f"\n...and {len(rooms) - 20} more." if len(rooms) > 20 else "")
