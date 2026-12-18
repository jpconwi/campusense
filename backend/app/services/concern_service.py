"""services/concern_service.py - facility / equipment concerns."""

from sqlalchemy.orm import Session

from app import config
from app.models import Concern
from app.services import common
from app.services.common import clean_choice_other, clean_date, clean_text, now
from app.services import sentiment_service
from app.services.pdf_service import generate_pdf
from app.services.upload_service import delete_image, save_image

CONCERN_TYPES = [
    "Waste / Cleanliness", "Lighting / Electrical", "Water Supply / Plumbing",
    "Restroom / Toilet", "Furniture (chairs, desks, tables)",
    "Classroom Equipment (boards, projectors)", "Laboratory Equipment",
    "Computer / Network / Wi-Fi", "Air Conditioning / Ventilation",
    "Building / Structural Damage", "Roof / Ceiling / Leak",
    "Doors / Locks / Windows", "Parking / Traffic", "Roads / Walkways",
    "Grounds / Landscaping", "Accessibility",
    "Pest Control", "Safety / Fire Protection", "Security",
    "Library Services / Equipment", "Cafeteria / Food Services",
    "Sports / Recreation Facilities", "Noise / Disturbance", "Health / First Aid",
    "Signage / Wayfinding", "Campus Events / Activities", "Academic Services",
    "Flood / Weather Disaster", "Other",
]


def pdf_path(concern_id):
    return config.REPORTS_DIR / "concerns" / f"concern_{int(concern_id):04d}.pdf"


def create_concern(db: Session, user, form, image_file):
    """Name and email always come from the logged-in account."""
    location, latitude, longitude = common.clean_location_and_coordinates(form, "Location / Area")
    room = clean_text(form.get("room"), "Room", 60, required=False)
    concern_type = clean_choice_other(form, "concern_type", "Concern type", CONCERN_TYPES)
    description = clean_text(form.get("description"), "Description", 2000)
    concern_date = clean_date(form.get("concern_date"), "Date", allow_future=False)
    image = save_image(image_file)

    mood = sentiment_service.analyze(description)
    stamp = now()
    row = Concern(user_id=user.id, reporter_name=user.name, reporter_email=user.email,
                  location=location, latitude=latitude, longitude=longitude,
                  room=room, concern_type=concern_type,
                  description=description, concern_date=concern_date, image_filename=image,
                  status="Pending", sentiment=mood["label"], sentiment_score=mood["score"],
                  created_at=stamp, updated_at=stamp)
    db.add(row)
    db.commit()

    generate_pdf(pdf_path(row.id), "Campus Concern Report", [
        ("Concern ID", row.id), ("Name", user.name), ("Email", user.email),
        ("Location", location), ("Room", room or "-"), ("Concern Type", concern_type),
        ("Description", description), ("Date", concern_date.isoformat()),
        ("Submitted At", stamp.strftime("%Y-%m-%d %H:%M:%S")), ("Status", "Pending"),
    ])
    return common.get_row(db, "concerns", row.id)


def delete_concern(db: Session, concern_id):
    """Permanently delete a concern and its generated files (admin action)."""
    row = db.get(Concern, concern_id)
    if row is None:
        raise common.ValidationError("Concern not found.")
    image_filename = row.image_filename
    resolution_image_filename = row.resolution_image_filename
    generated_pdf = pdf_path(concern_id)
    db.delete(row)
    db.commit()
    delete_image(image_filename)
    if resolution_image_filename != image_filename:
        delete_image(resolution_image_filename)
    try:
        generated_pdf.unlink(missing_ok=True)
    except OSError:
        pass
