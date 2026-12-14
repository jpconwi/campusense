"""Forms, privacy, faculty availability, admin management, charts and the AI chat."""

from datetime import datetime, timedelta
import pytest

from app import config
from app.models import FacultyReport, Report, Room, User
from app.prompts.systemPrompt import OFF_TOPIC_RESPONSE
from app.services import room_service, user_service
from app.services.common import now

TODAY = datetime.now().date().isoformat()
TOMORROW = (datetime.now().date() + timedelta(days=1)).isoformat()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def concern_form(**over):
    data = {"location": "CITE building", "room": "Room 204", "concern_type": "Equipment",
            "description": "The projector is broken.", "concern_date": TODAY}
    data.update(over)
    return data


def test_account_requirements_distinguish_admin_and_super_admin(db):
    user = User(google_id="account-check-test", name="Applicant", email="applicant@gmail.com",
                approval_status="Pending", registration_type="student", student_id="S-1",
                verification_document=b"id", face_image=b"selfie", face_review_status="Verified",
                review_status="Unreviewed")
    db.add(user)
    db.commit()
    assert "First-level check not done" in user_service.account_approval_missing(user)
    assert "First-level check not done" not in user_service.account_approval_missing(user, is_super_admin=True)
    user.review_status = "Flagged"
    db.commit()
    assert "Account was flagged" in user_service.account_approval_missing(user, is_super_admin=True)


# ---------------------------------------------------------------- concerns
def test_concern_with_image(student, student2):
    r = student.post("/api/concerns", data=concern_form(latitude="9.078", longitude="126.198"),
                     files={"image": ("photo.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "Pending" and body["pdf_url"] == f"/api/pdf/concerns/{body['id']}"

    rows = student.get("/api/me/records/concerns").json()["rows"]
    assert len(rows) == 1 and rows[0]["reporter_name"] == "Sam Student"   # from the account
    assert rows[0]["image_filename"]
    assert rows[0]["latitude"] == 9.078 and rows[0]["longitude"] == 126.198
    # the owner sees the PDF + photo, another student does not
    assert student.get(body["pdf_url"]).status_code == 200
    assert student.get(body["pdf_url"]).headers["content-type"] == "application/pdf"
    img = f"/api/uploads/{rows[0]['image_filename']}"
    assert student.get(img).status_code == 200
    assert student2.get(body["pdf_url"]).status_code == 404
    assert student2.get(img).status_code == 404
    assert student2.get("/api/me/records/concerns").json()["rows"] == []


def test_concern_name_cannot_be_forged(student):
    student.post("/api/concerns", data=concern_form(reporter_name="Mallory", reporter_email="m@x.com"))
    row = student.get("/api/me/records/concerns").json()["rows"][0]
    assert row["reporter_name"] == "Sam Student" and row["reporter_email"] == "sam@nemsu.edu.ph"


def test_upload_validation(student):
    fake = student.post("/api/concerns", data=concern_form(),
                        files={"image": ("photo.png", b"this is not an image", "image/png")})
    assert fake.status_code == 400 and "valid image" in fake.json()["error"]
    ext = student.post("/api/concerns", data=concern_form(),
                       files={"image": ("virus.exe", PNG, "image/png")})
    assert ext.status_code == 400 and "PNG, JPG or WEBP" in ext.json()["error"]
    big = student.post("/api/concerns", data=concern_form(),
                       files={"image": ("big.png", PNG + b"0" * (6 * 1024 * 1024), "image/png")})
    assert big.status_code == 413
    assert student.get("/api/me/records/concerns").json()["rows"] == []


def test_required_fields_and_choices(student):
    r = student.post("/api/concerns", data=concern_form(location="", description=""))
    assert r.status_code == 400 and "required" in r.json()["error"]
    r = student.post("/api/concerns", data=concern_form(concern_type="Nonsense"))
    assert r.status_code == 400
    r = student.post("/api/concerns", data=concern_form(concern_date=TOMORROW))
    assert r.status_code == 400 and "future" in r.json()["error"]
    r = student.post("/api/concerns", data=concern_form(latitude="9.078"))
    assert r.status_code == 400 and "both latitude and longitude" in r.json()["error"]
    r = student.post("/api/concerns", data=concern_form(latitude="91", longitude="126.198"))
    assert r.status_code == 400 and "valid map location" in r.json()["error"]
    pinned = student.post("/api/concerns", data=concern_form(
        location="", latitude="9.078", longitude="126.198"))
    assert pinned.status_code == 200 and pinned.json()["location"] == "Pinned location"


def test_report_and_feedback(student, instructor):
    r = student.post("/api/reports", data={"location": "Library", "report_type": "Safety",
                                           "area": "Library, 2nd floor", "description": "Loose cable", "report_date": TODAY,
                                           "latitude": "9.078", "longitude": "126.198"})
    assert r.status_code == 200 and r.json()["status"] == "Pending"
    assert r.json()["latitude"] == 9.078 and r.json()["longitude"] == 126.198
    f = instructor.post("/api/feedback", data={"area": "Library", "feedback_type": "Compliment",
                                               "message": "Great place", "feedback_date": TODAY})
    assert f.status_code == 200 and f.json()["pdf_url"].startswith("/api/pdf/feedback/")
    assert instructor.get(f.json()["pdf_url"]).status_code == 200


def test_report_requires_area_and_shows_it_to_admin(student, admin):
    form = {"location": "Library", "report_type": "Safety",
            "description": "Loose cable", "report_date": TODAY}
    missing_area = student.post("/api/reports", data=form)
    assert missing_area.status_code == 400 and "Area is required" in missing_area.json()["error"]

    submitted = student.post("/api/reports", data={**form, "area": "Library, 2nd floor"})
    assert submitted.status_code == 200
    row = admin.get("/api/admin/records/reports").json()["rows"][0]
    assert row["area"] == "Library, 2nd floor"


def test_assigned_admin_must_upload_resolution_photo_and_reporter_and_super_admin_can_view(
        student, student2, admin, client, db, monkeypatch):
    report_response = student.post("/api/reports", data={
        "location": "Library", "area": "Library", "report_type": "Maintenance",
        "description": "Broken light", "report_date": TODAY,
    })
    assert report_response.status_code == 200
    report_id = report_response.json()["id"]
    report = db.get(Report, report_id)
    report.workflow_review = "Accepted"
    report.assigned_admin_email = "admin@nemsu.edu.ph"
    db.commit()

    status_url = f"/api/admin/records/reports/{report_id}/status"
    denied_resolution = admin.post(status_url, json={"status": "Resolved"})
    assert denied_resolution.status_code == 400
    assert "completion photo" in denied_resolution.json()["error"]

    resolved = admin.post(f"/api/admin/records/reports/{report_id}/resolve",
                          files={"image": ("repair.png", PNG, "image/png")})
    assert resolved.status_code == 200, resolved.text
    row = student.get("/api/me/records/reports").json()["rows"][0]
    assert row["status"] == "Resolved" and row["resolution_image_filename"]
    photo_url = f"/api/uploads/{row['resolution_image_filename']}"
    assert student.get(photo_url).status_code == 200
    assert student2.get(photo_url).status_code == 404

    monkeypatch.setattr(config, "super_admin_emails", lambda: {"super@nemsu.edu.ph"})
    super_admin = client()
    super_admin.google_login("super@nemsu.edu.ph", "Sam Super")
    assert super_admin.get(photo_url).status_code == 200


# ------------------------------------------------------------- reservations
def reservation(**over):
    data = {"facility": "Computer Laboratory", "purpose": "Class", "reservation_date": TOMORROW,
            "start_time": "09:00", "end_time": "11:00"}
    data.update(over)
    return data


def test_reservation_is_pending_and_validated(instructor):
    r = instructor.post("/api/reservations", data=reservation())
    assert r.status_code == 200 and r.json()["status"] == "Pending"
    bad = instructor.post("/api/reservations", data=reservation(start_time="11:00", end_time="09:00"))
    assert bad.status_code == 400 and "after the start" in bad.json()["error"]
    past = instructor.post("/api/reservations", data=reservation(reservation_date="2020-01-01"))
    assert past.status_code == 400


def test_instructors_can_browse_room_directory(instructor, student, db):
    db.add(Room(room_id="CITE-204", name="Computer Laboratory", building="CITE",
                department="Computer Studies", room_type="Laboratory", capacity="31-40",
                equipment="Projector", status="Available"))
    db.commit()

    response = instructor.get("/api/rooms")
    assert response.status_code == 200
    departments = response.json()["department_options"]
    assert {option["value"] for option in departments} >= {
        "COA", "CAS", "CBM", "CET", "CITE", "CTE", "COL", "COM", "GS",
    }
    buildings = response.json()["building_options"]
    assert {option["value"] for option in buildings} >= {
        "ICT Building", "CITE", "CBM", "CAS", "CTE", "College of Law",
        "Midwifery", "College of Medicine", "Administration", "Library", "Gymnasium", "Other",
    }
    assert response.json()["rows"] == [{
        "name": "Computer Laboratory", "building": "CITE",
        "department": "Computer Studies", "room_type": "Laboratory", "capacity": "31-40",
        "equipment": "Projector", "status": "Available",
    }]
    assert "id" not in response.json()["rows"][0]
    assert "room_id" not in response.json()["rows"][0]
    assert student.get("/api/rooms").status_code == 403


def test_students_cannot_reserve(student):
    r = student.post("/api/reservations", data=reservation())
    assert r.status_code == 403 and "instructors" in r.json()["error"].lower()
    assert student.get("/api/me/records/reservations").status_code == 403
    nav = [item["path"] for item in student.get("/api/auth/me").json()["nav"]]
    assert "/reservations" not in nav


def test_chat_tells_students_reservations_are_for_instructors(student):
    answer = student.post("/api/ask", json={"question": "I want to reserve a room"}).json()
    assert answer["type"] != "reservation_form"
    assert "instructor" in answer["answer"].lower()


def test_admin_approval_and_overlap(instructor, instructor2, admin):
    student, student2 = instructor, instructor2
    a = student.post("/api/reservations", data=reservation()).json()["id"]
    b = student2.post("/api/reservations", data=reservation(start_time="10:00", end_time="12:00")).json()["id"]
    assert admin.post(f"/api/admin/records/reservations/{a}/status", json={"status": "Approved"}).status_code == 200
    r = admin.post(f"/api/admin/records/reservations/{b}/status", json={"status": "Approved"})
    assert r.status_code == 400 and "overlaps" in r.json()["error"]
    # new overlapping requests are refused up front, back-to-back is fine
    r = student2.post("/api/reservations", data=reservation(start_time="10:30", end_time="11:30"))
    assert r.status_code == 400 and "already reserved" in r.json()["error"]
    assert student2.post("/api/reservations", data=reservation(start_time="11:00", end_time="12:00")).status_code == 200


# ------------------------------------------------------------ admin manage
def test_admin_dashboard_counts_and_lists(student, admin):
    student.post("/api/concerns", data=concern_form())
    student.post("/api/reports", data={"location": "Gate", "report_type": "Security",
                                       "area": "Main gate", "description": "Door open", "report_date": TODAY})
    d = admin.get("/api/admin/dashboard").json()
    stats = dict((k, v) for k, v in d["stats"])
    assert stats["Pending Concerns"] == 1 and stats["Total Reports"] == 1
    assert stats["Total Students"] == 1
    assert d["charts"]["concern_status"]["total"] == 1                    # chart = real count
    assert d["charts"]["report_status"]["total"] == 1
    assert d["recent_concerns"][0]["reporter_name"] == "Sam Student"

    lst = admin.get("/api/admin/records/concerns").json()
    row = lst["rows"][0]
    assert row["reporter_email"] == "sam@nemsu.edu.ph" and "projector" in row["description"]
    assert row["submitter_role"] == "student"
    assert admin.get("/api/admin/records/concerns?status=Resolved").json()["rows"] == []
    assert admin.get("/api/admin/records/nonsense").status_code == 404


def test_super_admin_total_reports_includes_concerns(student, admin, monkeypatch):
    student.post("/api/concerns", data=concern_form())
    student.post("/api/reports", data={"location": "Gate", "report_type": "Security",
                                       "area": "Main gate", "description": "Door open", "report_date": TODAY})
    monkeypatch.setattr(config, "super_admin_emails", lambda: {"admin@nemsu.edu.ph"})

    dashboard = admin.get("/api/admin/dashboard")
    assert dashboard.status_code == 200
    stats = dict(dashboard.json()["stats"])
    assert stats["Total Reports"] == 2


def test_status_workflow_is_visible_in_chat(student, admin):
    cid = student.post("/api/concerns", data=concern_form()).json()["id"]
    assert "Pending" in student.ask("What is the status of my concern?")["answer"]
    assert admin.post(f"/api/admin/records/concerns/{cid}/status", json={"status": "Under Review"}).status_code == 200
    assert "Under Review" in student.ask("What is the status of my concern?")["answer"]
    admin.post(f"/api/admin/records/concerns/{cid}/status", json={"status": "Resolved"})
    assert "Resolved" in student.ask("What is the status of my concern?")["answer"]
    assert admin.post(f"/api/admin/records/concerns/{cid}/status", json={"status": "Bogus"}).status_code == 400


def test_admin_chat_reads_real_records(student, student2, admin, prompts):
    student.post("/api/reports", data={"location": "Library", "report_type": "Safety",
                                       "area": "Library, 2nd floor", "description": "Loose cable", "report_date": TODAY})
    a = admin.ask("Show pending reports.")["answer"]
    assert "Loose cable" in a and "sam@nemsu.edu.ph" in a
    mine = student.ask("Show pending reports.")["answer"]
    assert "Loose cable" in mine and "sam@nemsu.edu.ph" not in mine         # own only
    assert "Loose cable" not in student2.ask("Show pending reports.")["answer"]
    assert prompts == []                                                     # never the LLM


def test_admin_chat_help_for_report_management(admin, prompts):
    answer = admin.ask("Help me manage reports.")["answer"]
    assert "Admin Dashboard → Manage Reports" in answer
    assert "Pending" in answer and "Resolved" in answer
    assert "Show pending reports" in answer
    assert prompts == []


def test_user_management(student, admin, client, db, monkeypatch):
    monkeypatch.setattr(config, "super_admin_emails", lambda: {"admin@nemsu.edu.ph"})
    users = admin.get("/api/admin/users").json()["rows"]
    assert {u["email"] for u in users} == {"sam@nemsu.edu.ph", "admin@nemsu.edu.ph"}
    assert all("google_id" not in u for u in users)
    sam = next(u for u in users if u["email"] == "sam@nemsu.edu.ph")
    assert admin.post(f"/api/admin/users/{sam['id']}/role", json={"role": "instructor"}).status_code == 200
    assert student.me()["user"]["role"] == "instructor"
    assert admin.post(f"/api/admin/users/{sam['id']}/role", json={"role": "admin"}).status_code == 400
    me = next(u for u in users if u["email"] == "admin@nemsu.edu.ph")
    assert admin.post(f"/api/admin/users/{me['id']}/active", json={"active": False}).status_code == 400
    # deactivate: the open session stops working and a new login is refused
    suspended = admin.post(f"/api/admin/users/{sam['id']}/active", json={
        "active": False, "suspension_type": "3_days",
    })
    assert suspended.status_code == 200
    assert student.post("/api/ask", json={"question": "hi"}).status_code == 401
    again = client()
    r = again.google_login("sam@nemsu.edu.ph")
    account = db.query(User).filter_by(email="sam@nemsu.edu.ph").one()
    until = account.suspension_until.strftime("%Y-%m-%d")
    assert r.headers["location"] == f"/login?error=suspended&until={until}"

    account.suspension_until = now() - timedelta(seconds=1)
    db.commit()
    reactivated = client()
    assert reactivated.google_login("sam@nemsu.edu.ph").headers["location"] == "/"
    db.refresh(account)
    assert account.is_active and account.suspension_type is None

    banned = admin.post(f"/api/admin/users/{sam['id']}/active", json={
        "active": False, "suspension_type": "banned",
    })
    assert banned.status_code == 200 and "permanently banned" in banned.json()["message"]
    banned_login = client().google_login("sam@nemsu.edu.ph")
    assert banned_login.headers["location"] == "/login?error=banned"


def test_rooms_and_campus_admin(admin, student):
    assert admin.post("/api/admin/rooms", json={"room_id": "204", "name": "Room 204",
                                                "building": "CITE", "capacity": 40,
                                                "equipment": "Projector"}).status_code == 200
    assert admin.post("/api/admin/rooms", json={"room_id": "204", "name": "x"}).status_code == 400  # duplicate
    assert admin.post("/api/admin/rooms", json={"room_id": "", "name": "x"}).status_code == 400
    rooms = admin.get("/api/admin/rooms").json()["rows"]
    assert len(rooms) == 1
    # the AI answers room questions from the table, never invents them
    ans = student.ask("Tell me about Room 204")["answer"]
    assert "Room 204" in ans and "Projector" in ans and "Capacity: 40" in ans
    missing_room = student.ask("What about room 000999?")["answer"]
    assert "couldn't find that room" in missing_room.lower()
    assert "000999" not in missing_room
    assert student.me()["facilities"] == ["Room 204"]
    assert admin.delete(f"/api/admin/rooms/{rooms[0]['id']}").status_code == 200

    assert admin.post("/api/admin/campus", json={"topic": "Registrar", "keywords": "registrar office",
                                                 "answer": "The Registrar is in the main building."}).status_code == 200
    assert "main building" in student.ask("Where is the registrar office?")["answer"]
    assert admin.post("/api/admin/campus", json={"topic": "registrar", "keywords": "a", "answer": "b"}).status_code == 400


def test_rooms_accept_multiple_equipment_values(admin):
    equipment = ", ".join(f"Equipment {index}" for index in range(30))
    assert len(equipment) > 200

    response = admin.post("/api/admin/rooms", json={
        "room_id": "equipment-room", "name": "Equipment room", "equipment": equipment,
    })
    assert response.status_code == 200
    assert admin.get("/api/admin/rooms").json()["rows"][0]["equipment"] == equipment


def test_room_count_scope_excludes_nearby_building_mentions():
    rooms = [
        {"building": "CTE Building", "room_type": "Lecture Room"},
        {"building": "CTE Building", "room_type": "Lecture Room"},
        {"building": "AVC Building (beside Educ building)", "room_type": "Office"},
    ]

    assert len(room_service.filter_rooms_for_count(rooms, ["EDUC"])) == 2
    assert len(room_service.filter_rooms_for_count(rooms, ["EDUC", "lecture"])) == 2


def test_educ_room_count_uses_cte_building_alias():
    rooms = (
        [{"building": "CTE Building", "room_type": "Lecture Room"} for _ in range(8)]
        + [{"building": "EDUC Department", "room_type": "Lab"} for _ in range(11)]
    )

    assert len(room_service.filter_rooms_for_count(rooms, ["how many rooms in EDUC"])) == 8
    assert len(room_service.filter_rooms_for_count(rooms, ["College of Teacher Education"])) == 8


def test_room_name_followup_understands_wala_ng_iba(admin, student):
    admin.post("/api/admin/rooms", json={
        "room_id": "FM-203", "name": "FM 203", "building": "CBM Building",
    })

    first = student.ask("is their room name fm?")
    assert "FM 203" in first["answer"]
    followup = student.ask("wala ng iba?", first["session_id"])
    answer = followup["answer"].lower()
    assert "no other" in answer or "wala" in answer


def test_room_name_followup_keeps_previous_building_scope(admin, student):
    admin.post("/api/admin/rooms", json={
        "room_id": "CAS-501", "name": "Room 501", "building": "CAS Building",
    })
    admin.post("/api/admin/rooms", json={
        "room_id": "CBM-101", "name": "CBM Room 101", "building": "CBM Building",
    })

    count = student.ask("how many rooms in CAS?")
    names = student.ask("what room name?", count["session_id"])
    assert "Room 501" in names["answer"]
    assert "CBM Room 101" not in names["answer"]


def test_room_type_options_include_common_school_spaces(admin):
    fields = admin.get("/api/admin/rooms").json()["fields"]
    room_type = next(field for field in fields if field[0] == "room_type")

    assert {
        "Classroom", "Lecture Hall", "Computer Laboratory", "Science Laboratory",
        "Library", "Faculty Office", "Guidance/Counseling Office", "Clinic",
        "Restroom", "Canteen/Cafeteria", "Auditorium", "Gymnasium", "Other",
    }.issubset(set(room_type[4]))


def test_dmns_location_question_shows_dmns_map(student):
    result = student.ask("Where is DMNS located?")
    assert result["type"] == "map"
    assert result["map"]["title"] == "DMNS"
    assert "9.038917,126.214528" in result["map"]["url"]


# ----------------------------------------------------------------- faculty
def add_faculty(db, name, status="Absent", email="", ret="2026-12-31"):
    db.add(FacultyReport(instructor=name, reason="sick", start_date=datetime.now().date(),
                         expected_return=datetime.fromisoformat(ret).date(), status=status,
                         instructor_email=email))
    db.commit()


@pytest.mark.skip(reason="Instructor availability is temporarily disabled for this campus-reporting app.")
def test_availability_from_the_table_not_the_llm(student, db, prompts):
    add_faculty(db, "john patrick conwi")
    a = student.ask("Is Sir JP available today?")["answer"]
    assert "currently unavailable" in a and "2026-12-31" in a
    b = student.ask("When will Sir JP return?")["answer"]
    assert "expected to return on 2026-12-31" in b
    assert "don't have an availability record" in student.ask("Is Sir Nobody available today?")["answer"]
    assert prompts == []


def test_library_availability_question_is_not_a_room_question(student):
    assert "Library" in student.ask("Is the library available?")["answer"]


@pytest.mark.skip(reason="Instructor availability forms and endpoints are temporarily disabled.")
def test_instructor_submits_report(instructor, student, student2, admin, db):
    form = instructor.ask("I cannot work today.")
    assert form["type"] == "faculty_form"
    assert student.ask("I cannot work today.")["type"] == "message"          # students get no form
    r = instructor.post("/api/faculty/submit", data={"reason": "Fever", "start_date": TODAY,
                                                     "expected_return": TOMORROW})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "Absent" and body["pdf_url"].startswith("/api/pdf/faculty/")
    assert (config.REPORTS_DIR / "faculty" / "faculty_report_0001.pdf").exists()
    assert instructor.get(body["pdf_url"]).status_code == 200
    assert admin.get(body["pdf_url"]).status_code == 200
    assert student.get(body["pdf_url"]).status_code == 404                   # other users: no

    # students can now ask about the instructor (name comes from the Google account)
    assert "currently unavailable" in student.ask("Is Sir Ines available today?")["answer"]
    check = student.get("/api/faculty/check?name=Ines").json()
    assert check["available"] is False and check["expected_return"] == TOMORROW

    bad = instructor.post("/api/faculty/submit", data={"reason": "x", "start_date": TOMORROW,
                                                       "expected_return": TODAY})
    assert bad.status_code == 400 and "before" in bad.json()["error"]

    assert len(instructor.get("/api/me/faculty").json()["rows"]) == 1
    assert instructor.post("/api/faculty/available").json()["changed"] == 1
    assert "currently recorded as available" in student.ask("Is Sir Ines available today?")["answer"]
    assert admin.get("/api/admin/faculty").json()["rows"][0]["status"] == "Available"


@pytest.mark.skip(reason="Instructor availability endpoints are temporarily disabled.")
def test_admin_marks_faculty_available(admin, db):
    add_faculty(db, "Someone Else")
    rid = admin.get("/api/admin/faculty").json()["rows"][0]["id"]
    assert admin.post(f"/api/admin/faculty/{rid}/available").status_code == 200
    assert admin.post(f"/api/admin/faculty/{rid}/available").status_code == 400   # already available


# --------------------------------------------------------------- chat / AI
def test_forms_from_chat(student, instructor, admin):
    c = student.ask("The projector in Room 204 is broken.")
    assert c["type"] == "concern_form"
    assert c["prefill"]["room"] == "Room 204" and c["prefill"]["concern_type"] == "Equipment"
    assert instructor.ask("The electric fan is broken")["type"] == "concern_form"
    assert student.ask("I want to give feedback about the library")["type"] == "feedback_form"
    assert student.ask("Can I reserve a laboratory?")["type"] == "message"      # students cannot reserve
    assert instructor.ask("Can I reserve a laboratory?")["type"] == "reservation_form"
    assert admin.ask("Can I reserve a laboratory?")["type"] == "message"     # admins: no student form


def test_campus_info_and_off_topic_never_use_llm(student, prompts):
    assert "Library is near CAS" in student.ask("Where is the library?")["answer"]
    assert "1st Canteen" in student.ask("Which canteen is near the CBM area?")["answer"]
    assert student.ask("What is Python?")["answer"] == OFF_TOPIC_RESPONSE
    # off-topic may only reach the small "what does the person mean?" step, never the full
    # campus prompt, and that step receives no account details
    assert all(p.startswith("You help a university campus chatbot understand") for p in prompts)
    assert not any("sam@nemsu.edu.ph" in p or "Current user role" in p for p in prompts)


def test_llm_gets_only_the_role(student, instructor, admin, prompts):
    assert student.ask("Can students use the gym?")["answer"] == "MODEL ANSWER"
    assert "Current user role: student" in prompts[-1]
    assert "sam@nemsu.edu.ph" not in prompts[-1] and "Sam Student" not in prompts[-1]
    instructor.ask("Can instructors use the gym?")
    assert "Current user role: instructor" in prompts[-1]
    admin.ask("Is the gym open to everyone?")
    assert "Current user role: admin" in prompts[-1]


def test_privacy_in_chat(student, student2):
    assert "can't share private" in student.ask("What is Alex's email address?")["answer"]
    assert "sam@nemsu.edu.ph" in student.ask("What is my email?")["answer"]
    assert "student" in student.ask("What is my role?")["answer"]


def test_home_counts_and_unknown_kind(student):
    student.post("/api/concerns", data=concern_form())
    assert student.get("/api/home").json()["counts"]["concerns"] == 1
    assert student.get("/api/me/records/nonsense").status_code == 404


def test_other_campus_gets_google_map_card(student):
    r = student.ask("Where is Bislig campus?")
    assert r["type"] == "map"
    assert r["map"]["title"] == "NEMSU Bislig Campus"
    assert "output=embed" in r["map"]["embed_url"]
    assert "8.2474349,126.2751908" in r["map"]["url"]
    # Tandag still gets its own map
    t = student.ask("where is nemsu")
    assert t["type"] == "map" and "9.0394399" in t["map"]["url"]


def test_campus_places_get_map_cards(student):
    def ask(q):
        return student.post("/api/ask", json={"question": q}).json()
    r = ask("Where is the library?")
    assert r["type"] == "map" and r["map"]["title"] == "Library"
    assert "output=embed" in r["map"]["embed_url"]
    assert ask("map of the 2nd canteen")["map"]["title"] == "2nd Canteen"
    com = ask("Where is the College of Medicine?")
    assert com["type"] == "map"
    assert com["map"]["title"] == "College of Medicine (COM)"
    assert "9.037998,126.215038" in com["map"]["url"]
    bs_medicine = ask("Where is BS medicine?")
    assert bs_medicine["type"] == "map"
    assert bs_medicine["map"]["title"] == "College of Medicine (COM)"
    assert "9.037998,126.215038" in bs_medicine["map"]["url"]
    assert ask("BS medicine")["type"] != "map"
    assert ask("where is the gate")["type"] == "message"        # asks which gate
    assert ask("what time does the library open")["type"] != "map"


def test_pdf_is_rebuilt_when_the_server_lost_the_file(admin, student):
    """Render wipes the disk on every deploy; the admin must still open the PDF."""
    from app.services import concern_service
    body = student.post("/api/concerns", data=concern_form()).json()
    concern_service.pdf_path(body["id"]).unlink()                 # simulate a redeploy
    r = admin.get(body["pdf_url"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_available_rooms_question_lists_real_rooms(admin, student):
    admin.post("/api/admin/rooms", json={"room_id": "CBM-101", "name": "CBM Room 101",
                                         "building": "CBM Building", "capacity": "40",
                                         "status": "Available", "available_days": "Monday-Friday",
                                         "available_time": "8:00 AM-5:00 PM"})
    r = student.ask("available rooms in cbm")
    assert r["type"] == "message" and "CBM Room 101" in r["answer"]
    assert "CBM-101" not in r["answer"]
    r = student.ask("what are available rooms?")
    assert "CBM Room 101" in r["answer"]
    r = student.ask("what room now available in nemsu?")
    assert "CBM Room 101" in r["answer"]
    assert "CBM-101" not in r["answer"]
    assert "CBM-101" in admin.ask("available rooms in cbm")["answer"]


def test_room_availability_followups_return_matching_room_names(admin, student):
    admin.post("/api/admin/rooms", json={
        "room_id": "CBM-101", "name": "CBM Room 101", "building": "CBM Building",
        "status": "Available", "available_days": "Monday-Friday",
        "available_time": "8:00 AM-5:00 PM",
    })

    count = student.ask("how many rooms are in nemsu?")
    availability = student.ask("is there available?", count["session_id"])
    assert "CBM Room 101" in availability["answer"]
    assert "CBM-101" not in availability["answer"]

    clarified = student.ask("i mean available rooms?", availability["session_id"])
    assert "CBM Room 101" in clarified["answer"]
    names = student.ask("what room name?", clarified["session_id"])
    assert "CBM Room 101" in names["answer"]
    assert "CBM-101" not in names["answer"]


def test_new_instructor_availability_question_does_not_inherit_room_context(student):
    count = student.ask("how many rooms are in nemsu?")
    for question in (
            "does instructor available now?",
            "is there instructor availability in this system?",
            "faculty availability?"):
        answer = student.post("/api/ask", json={
            "question": question,
            "session_id": count["session_id"],
        }).json()["answer"]
        assert "rooms are marked as available" not in answer


def test_available_rooms_reply_does_not_dump_unavailable_inventory(admin, student):
    admin.post("/api/admin/rooms", json={"name": "ICT Office", "building": "ICT Building"})
    answer = student.ask("what room now available in nemsu?")["answer"]
    assert "No rooms are marked as available right now" in answer
    assert "ICT Office" not in answer
    assert "000001" not in answer
    assert "Showing up to 20 matching room records" not in answer


def test_generated_room_ids_are_sequential(admin):
    for name in ("First room", "Second room"):
        response = admin.post("/api/admin/rooms", json={"name": name})
        assert response.status_code == 200
    rooms = admin.get("/api/admin/rooms").json()["rows"]
    assert [room["room_id"] for room in rooms] == ["000001", "000002"]


def test_workbook_room_ids_are_sequential(db):
    from app.services import room_service

    imported = room_service.seed_from_workbook(db)
    rooms = room_service.list_rooms(db)
    assert imported > 1
    assert [room["room_id"] for room in rooms[:3]] == ["000001", "000002", "000003"]
    for index, room in enumerate(db.query(Room).order_by(Room.id).all(), start=1):
        room.room_id = f"DATA-{index:012d}"
    db.commit()
    room_service.seed_from_workbook(db)
    rooms = room_service.list_rooms(db)
    assert [room["room_id"] for room in rooms[:3]] == ["000001", "000002", "000003"]
    assert all(len(room["room_id"]) == 6 and room["room_id"].isdigit() for room in rooms)
    assert room_service.seed_from_workbook(db) == 0


def test_admin_announcements_feed_the_ai(admin, student, monkeypatch):
    from app.services import gmail_notification_service
    monkeypatch.setattr(
        gmail_notification_service, "send_announcement_notification",
        lambda db, announcement: gmail_notification_service.NotificationResult("not_configured", 0))
    assert student.post("/api/admin/announcements", json={}).status_code in (401, 403)
    ok = admin.post("/api/admin/announcements", json={
        "title": "Local MAST starts October 20", "category": "Event",
        "body": "The Local MAST opens on October 20 at the gymnasium. All students are invited."})
    assert ok.status_code == 200, ok.text
    assert "not configured" in ok.json()["message"]
    admin.post("/api/admin/announcements", json={
        "title": "Intramurals Champions", "category": "Champions",
        "body": "CBM won the overall championship this year."})
    admin.post("/api/admin/announcements", json={
        "title": "Old news", "category": "News", "body": "This one already ended.",
        "start_date": "2020-01-01", "end_date": "2020-01-31"})
    assert admin.post("/api/admin/announcements", json={
        "title": "x", "category": "Nope", "body": "y"}).status_code == 400
    # a broad question lists the active ones only
    a = student.ask("Any announcements?")["answer"]
    assert "Local MAST" in a and "Intramurals Champions" in a and "Old news" not in a
    # a category question filters
    c = student.ask("Who are the champions?")["answer"]
    assert "CBM won" in c and "Local MAST" not in c
    # a free question is matched without the language model
    m = student.ask("When does the local mast start?")["answer"]
    assert "October 20" in m
    assert [r["title"] for r in student.get("/api/announcements").json()["rows"]] \
        == ["Intramurals Champions", "Local MAST starts October 20"]


def test_announcement_remains_posted_when_gmail_delivery_fails(admin, monkeypatch):
    from app.services import gmail_notification_service

    def fail_delivery(db, announcement):
        raise gmail_notification_service.GmailNotificationError(
            "Gmail API returned HTTP 403.", delivered_count=2, recipient_count=5)

    monkeypatch.setattr(gmail_notification_service, "send_announcement_notification", fail_delivery)
    response = admin.post("/api/admin/announcements", json={
        "title": "Campus update", "category": "News", "body": "Read this update.",
    })

    assert response.status_code == 200
    assert "stopped after 2 of 5 recipients" in response.json()["message"]
    assert admin.get("/api/admin/announcements").json()["rows"][0]["title"] == "Campus update"


def test_report_submission_sends_only_admin_status_change_email(student, admin, db, monkeypatch):
    from app.services import gmail_notification_service

    sent = []

    def capture_email(recipient, kind, record_id, status):
        sent.append((recipient, kind, record_id, status))
        return gmail_notification_service.NotificationResult("sent", 1)

    monkeypatch.setattr(gmail_notification_service, "notify_record_owner", capture_email)
    response = student.post("/api/reports", data={
        "location": "Library", "area": "Library", "report_type": "Maintenance",
        "description": "Broken light", "report_date": TODAY,
    })
    assert response.status_code == 200
    report_id = response.json()["id"]
    assert sent == []

    report = db.get(Report, report_id)
    report.workflow_review = "Accepted"
    report.assigned_admin_email = "admin@nemsu.edu.ph"
    db.commit()

    changed = admin.post(f"/api/admin/records/reports/{report_id}/status",
                         json={"status": "Under Review"})
    assert changed.status_code == 200
    assert "notification email was sent" in changed.json()["message"]
    unchanged = admin.post(f"/api/admin/records/reports/{report_id}/status",
                           json={"status": "Under Review"})
    assert unchanged.status_code == 200
    assert sent == [
        ("sam@nemsu.edu.ph", "reports", report_id, "Under Review"),
    ]


def test_initial_concern_and_reservation_submissions_do_not_email(student, instructor, monkeypatch):
    from app.services import gmail_notification_service

    sent = []
    monkeypatch.setattr(
        gmail_notification_service, "notify_record_owner",
        lambda *args: sent.append(args))
    assert student.post("/api/concerns", data=concern_form()).status_code == 200
    assert instructor.post("/api/reservations", data=reservation()).status_code == 200
    student.ask("Where is the library?")
    assert sent == []


def test_super_admin_report_decision_emails_even_when_status_is_unchanged(
        student, client, monkeypatch):
    from app.services import gmail_notification_service

    monkeypatch.setattr(config, "super_admin_emails", lambda: {"super@nemsu.edu.ph"})
    super_admin = client()
    super_admin.google_login("super@nemsu.edu.ph", "Sam Super")
    report_response = student.post("/api/reports", data={
        "location": "Library", "area": "Library", "report_type": "Maintenance",
        "description": "Broken light", "report_date": TODAY,
    })
    report_id = report_response.json()["id"]
    sent = []

    def capture_email(*args):
        sent.append(args)
        return gmail_notification_service.NotificationResult("sent", 1)

    monkeypatch.setattr(gmail_notification_service, "notify_report_decision", capture_email)
    decided = super_admin.post(
        f"/api/admin/records/reports/{report_id}/decision", json={"decision": "Accepted"})
    assert decided.status_code == 200
    assert "notification email was sent" in decided.json()["message"]
    repeated = super_admin.post(
        f"/api/admin/records/reports/{report_id}/decision", json={"decision": "Accepted"})
    assert repeated.status_code == 200
    assert sent == [("sam@nemsu.edu.ph", "reports", report_id, "Accepted", None)]


def test_reservation_emails_only_after_approval_or_rejection(instructor, admin, monkeypatch):
    from app.services import gmail_notification_service

    sent = []

    def capture_email(*args):
        sent.append(args)
        return gmail_notification_service.NotificationResult("sent", 1)

    monkeypatch.setattr(gmail_notification_service, "notify_record_owner", capture_email)
    reservation_response = instructor.post("/api/reservations", data=reservation())
    assert reservation_response.status_code == 200
    reservation_id = reservation_response.json()["id"]
    assert sent == []

    approved = admin.post(
        f"/api/admin/records/reservations/{reservation_id}/status", json={"status": "Approved"})
    assert approved.status_code == 200
    cancelled = admin.post(
        f"/api/admin/records/reservations/{reservation_id}/status", json={"status": "Cancelled"})
    assert cancelled.status_code == 200

    rejected_response = instructor.post(
        "/api/reservations", data=reservation(start_time="13:00", end_time="15:00"))
    assert rejected_response.status_code == 200
    rejected_id = rejected_response.json()["id"]
    rejected = admin.post(
        f"/api/admin/records/reservations/{rejected_id}/status", json={"status": "Rejected"})
    assert rejected.status_code == 200
    assert sent == [
        ("ines@nemsu.edu.ph", "reservations", reservation_id, "Approved"),
        ("ines@nemsu.edu.ph", "reservations", rejected_id, "Rejected"),
    ]


def test_feedback_submission_emails_once_but_admin_actions_do_not(student, admin, monkeypatch):
    from app.services import gmail_notification_service

    receipts = []
    status_emails = []

    def capture_receipt(*args):
        receipts.append(args)
        return gmail_notification_service.NotificationResult("sent", 1)

    def capture_status(*args):
        status_emails.append(args)
        return gmail_notification_service.NotificationResult("sent", 1)

    monkeypatch.setattr(gmail_notification_service, "notify_feedback_submission", capture_receipt)
    monkeypatch.setattr(gmail_notification_service, "notify_record_owner", capture_status)
    response = student.post("/api/feedback", data={
        "area": "Library", "feedback_type": "Suggestion",
        "message": "Add more study tables.", "feedback_date": TODAY,
    })
    assert response.status_code == 200
    feedback_id = response.json()["id"]
    assert receipts == [("sam@nemsu.edu.ph", feedback_id, "Library", "Suggestion")]

    status = admin.post(
        f"/api/admin/records/feedback/{feedback_id}/status", json={"status": "Reviewed"})
    assert status.status_code == 200
    reply = admin.post(
        f"/api/admin/feedback/{feedback_id}/response", json={"message": "Thank you for the suggestion."})
    assert reply.status_code == 200
    assert status_emails == []


def test_lost_items_and_plain_concerns_from_chat(student, admin):
    lost = student.ask("i loss my phone")                       # typo of "lost"
    assert lost["type"] == "report_form"
    assert lost["prefill"]["report_type"] == "Lost & Found"
    assert student.ask("nawala akong payong")["type"] == "report_form"
    assert student.ask("i found an id in the library")["type"] == "report_form"
    assert admin.ask("i lost my wallet")["type"] == "message"   # admins: no student form
    assert student.ask("i am lost")["type"] != "report_form"    # no item -> not a lost item

    c = student.ask("i have concern in the cite cr")            # no "report"/"broken" word
    assert c["type"] == "concern_form"
    assert c["prefill"]["location"] == "CITE / ICT area"
    assert c["prefill"]["concern_type"] == "Plumbing"
    assert student.ask("i have concern in cite toilet")["type"] == "concern_form"


# ---------------------------------------------------------- "Other" type text
def test_other_type_needs_typed_text(student):
    base = concern_form(concern_type="Other")
    r = student.post("/api/concerns", data=base)
    assert r.status_code == 400                                   # "Other" with nothing typed
    r = student.post("/api/concerns", data={**base, "concern_type_other": "Broken clock"})
    assert r.status_code == 200
    rows = student.get("/api/me/records/concerns").json()["rows"]
    assert rows[0]["concern_type"] == "Other: Broken clock"

    rep = {"location": "Gate", "report_type": "Other", "report_type_other": "Stray dog",
           "area": "Main gate", "description": "Dog near gate", "report_date": TODAY}
    assert student.post("/api/reports", data=rep).status_code == 200
    fb = {"area": "Library", "feedback_type": "Other", "feedback_type_other": "Question",
          "message": "Hello", "feedback_date": TODAY}
    assert student.post("/api/feedback", data=fb).status_code == 200
    assert student.post("/api/feedback", data={**fb, "feedback_type_other": ""}).status_code == 400


# ------------------------------------------------------------- chat history
def test_chat_history_is_saved_and_reopened_after_logout(student):
    a = student.post("/api/ask", json={"question": "Where is the library?"}).json()
    sid = a["session_id"]
    b = student.post("/api/ask", json={"question": "Which canteen is near the CBM area?",
                                       "session_id": sid}).json()
    assert b["session_id"] == sid                               # same conversation
    chats = student.get("/api/chats").json()
    assert [c["id"] for c in chats["chats"]] == [sid] and chats["keep_days"] == 3
    assert chats["chats"][0]["title"] == "Where is the library?"

    # sign out and in again: the history is still there
    student.post("/api/auth/logout")
    opened = type(student)()
    opened.google_login("sam@nemsu.edu.ph", "Sam Student")
    chat = opened.get(f"/api/chats/{sid}").json()
    assert [m["role"] for m in chat["messages"]] == ["user", "ai", "user", "ai"]
    assert "Library" in chat["messages"][1]["text"]


def test_chat_history_is_private_and_deletable(student, student2):
    sid = student.post("/api/ask", json={"question": "Where is the library?"}).json()["session_id"]
    assert student2.get("/api/chats").json()["chats"] == []
    assert student2.get(f"/api/chats/{sid}").status_code == 400          # not theirs
    assert student2.delete(f"/api/chats/{sid}").status_code == 400
    # a stolen session id just starts a new chat for the other person
    other = student2.post("/api/ask", json={"question": "Hi", "session_id": sid}).json()["session_id"]
    assert other != sid
    assert student.delete(f"/api/chats/{sid}").status_code == 200
    assert student.get("/api/chats").json()["chats"] == []
    student.post("/api/ask", json={"question": "Where is the library?"})
    assert student.delete("/api/chats").status_code == 200
    assert student.get("/api/chats").json()["chats"] == []


def test_old_chats_are_deleted_automatically(student, db):
    from datetime import datetime, timedelta
    from app.models import ChatMessage, ChatSession
    old = student.post("/api/ask", json={"question": "Where is the library?"}).json()["session_id"]
    fresh = student.post("/api/ask", json={"question": "Which canteen is near the CBM area?"}).json()["session_id"]
    stale = datetime.now() - timedelta(days=3, hours=1)
    row = db.get(ChatSession, old)
    row.updated_at = row.created_at = stale
    for m in db.query(ChatMessage).filter(ChatMessage.session_id == old):
        m.created_at = stale
    db.commit()
    ids = [c["id"] for c in student.get("/api/chats").json()["chats"]]
    assert ids == [fresh]                                                # the 3-day-old chat is gone
    db.expire_all()
    assert db.get(ChatSession, old) is None
    assert db.query(ChatMessage).filter(ChatMessage.session_id == old).count() == 0


# ------------------------------------------------------- sentiment analysis
def test_sentiment_analyzer_examples():
    from app.services.sentiment_service import analyze
    assert analyze("The staff were very helpful, thank you!")["label"] == "Positive"
    assert analyze("The projector is broken and the room is dirty.")["label"] == "Negative"
    assert analyze("Not bad")["label"] == "Positive"                       # negation flips
    assert analyze("This is not good")["label"] == "Negative"
    assert analyze("Where is the library?")["label"] == "Neutral"
    assert analyze("Maayo ang library, salamat kaayo")["label"] == "Positive"   # Bisaya
    assert analyze("Sira ang aircon, sobrang init")["label"] == "Negative"      # Tagalog
    assert analyze("Friendly staff but the room is very dirty and noisy")["label"] == "Negative"
    assert analyze("Friendly and helpful staff but slow and dirty rooms, terrible smell")["label"] in ("Mixed", "Negative")
    assert -100 <= analyze("worst terrible awful")["score"] < 0


def test_sentiment_saved_and_admin_only(student, admin):
    fb = {"area": "Library", "feedback_type": "Compliment", "feedback_date": TODAY,
          "message": "The librarian was very helpful, thank you!"}
    assert student.post("/api/feedback", data=fb).status_code == 200
    student.post("/api/feedback", data={**fb, "feedback_type": "Complaint",
                                        "message": "The aircon is broken and the room is dirty."})
    student.post("/api/concerns", data=concern_form(description="The door is not working."))

    rows = admin.get("/api/admin/records/feedback").json()
    by_label = {r["sentiment"] for r in rows["rows"]}
    assert by_label == {"Positive", "Negative"}
    assert ["Sentiment", "sentiment"] in rows["columns"]
    only_neg = admin.get("/api/admin/records/feedback?sentiment=Negative").json()["rows"]
    assert len(only_neg) == 1 and only_neg[0]["sentiment"] == "Negative"

    d = admin.get("/api/admin/dashboard").json()
    assert dict((k, v) for k, v in d["stats"])["Negative Feedback"] == 1
    assert d["charts"]["feedback_sentiment"]["total"] == 2
    assert len(d["negative_feedback"]) == 1

    mine = student.get("/api/me/records/feedback").json()                  # students never see it
    assert all("sentiment" not in r for r in mine["rows"])
    assert ["Sentiment", "sentiment"] not in mine["columns"]


def test_sentiment_backfill_for_old_rows(student, db):
    from app.models import Feedback
    from app.services import sentiment_service
    student.post("/api/feedback", data={"area": "Library", "feedback_type": "Other", "feedback_type_other": "x",
                                        "feedback_date": TODAY, "message": "Terrible, dirty and rude staff"})
    row = db.query(Feedback).first()
    row.sentiment = row.sentiment_score = None
    db.commit()
    sentiment_service.backfill(db)
    db.refresh(row)
    assert row.sentiment == "Negative" and row.sentiment_score < 0


# --------------------------------------------- everyday wording (Bisaya / Tagalog / English)
def test_find_my_phone_opens_the_lost_and_found_form(student):
    for text in ["can you help me find my phone?", "nawala akong cellphone", "asa ang akong wallet",
                 "I can't find my bag", "hinahanap ko ang payong ko"]:
        a = student.ask(text)
        assert a["type"] == "report_form", text
        assert a["prefill"]["report_type"] == "Lost & Found"
    assert student.ask("What is the phone number of the registrar?")["type"] != "report_form"


def test_about_the_assistant_and_local_greetings(student):
    assert "NEMSAI" in student.ask("taga asa ka?")["answer"]
    assert "NEMSAI" in student.ask("what is your name?")["answer"]
    assert "NEMSAI" in student.ask("kumusta")["answer"]
    assert "NEMSAI" in student.ask("maayong buntag")["answer"]


def test_where_is_it_follow_up_uses_the_chat(student, monkeypatch):
    from app.ai import ai_engine
    monkeypatch.setattr(ai_engine, "ask_model", lambda s, q: None)     # no translation: keep the English facts
    sid = student.post("/api/ask", json={"question": "asa ang cite?"}).json()["session_id"]
    a = student.post("/api/ask", json={"question": "asa dapit na?", "session_id": sid}).json()
    assert "ICT area" in a["answer"] and "OFF" not in a["answer"].upper()[:3]
    # with no earlier question there is nothing to refer to
    assert student.ask("asa dapit na?")["answer"] != a["answer"]


# ------------------------------------------------ many languages + occasional emojis
def test_language_detection():
    from app.ai.language import detect
    assert detect("Where is the library?") == "en"
    assert detect("kasabot ka ug tagalog ug bisaya?") == "ceb"
    assert detect("para saan ito nga system?") == "tl"
    assert detect("nawala akong phone") == "ceb"
    assert detect("¿Dónde está la biblioteca?") == "other"
    assert detect("図書館はどこですか") == "other"


def test_speech_recovery_repairs_ambut_nimo():
    from app.ai.language import normalize_speech
    assert normalize_speech("I am bor Nemo") == "ay ambut nimo"


def test_speech_recovery_repairs_nemsu_main():
    from app.ai.language import normalize_speech
    assert normalize_speech("Asa labit ang NEM sumihin") == "asa dapit ang nemsu main"


def test_the_questions_that_used_to_fail(student):
    a = student.ask("kasabot ka ug tagalog ug bisaya?")["answer"]
    assert a.startswith("Oo! Makasabot ko")                                     # in Bisaya
    assert "Ito ang NEMSAI" in student.ask("para saan ito nga system?")["answer"]   # in Tagalog
    assert "Kini ang NEMSAI" in student.ask("para asa ni nga system?")["answer"]    # in Bisaya
    assert "Yes! I understand English" in student.ask("Do you speak Tagalog?")["answer"]
    hours = student.ask("abri run ang nemsu?")["answer"]
    assert "nemsu.edu.ph" in hours and "Wala koy opisyal" in hours                # honest, not invented
    lost = student.ask("nawala akong phone")
    assert lost["type"] == "report_form" and lost["answer"].startswith("Pasensya sa nahitabo")


def test_fixed_replies_follow_the_users_language(student):
    from app.prompts.systemPrompt import OFF_TOPIC_RESPONSE
    assert student.ask("What is Python?")["answer"] == OFF_TOPIC_RESPONSE
    assert student.ask("Unsa ang Python programming language?")["answer"].startswith("Pasensya")
    assert "Kumusta" in student.ask("maayong buntag")["answer"]
    assert "Kumusta" in student.ask("magandang umaga")["answer"]
    assert student.ask("salamat kaayo")["answer"].startswith("Walay sapayan")
    assert "Ang email sa imong account kay" in student.ask("unsa akong email? my email")["answer"]


def test_other_languages_go_through_translation(student, monkeypatch):
    from app.ai import ai_engine
    calls = []

    def fake_model(system_prompt, question):
        calls.append(question)
        if system_prompt.startswith("Translate the user's message"):
            return "Where is the library?"
        if system_prompt.startswith("Translate the following chat reply"):
            return "TRADUCIDO: " + question[:20]
        return "MODEL ANSWER"
    monkeypatch.setattr(ai_engine, "ask_model", fake_model)
    answer = student.ask("¿Dónde está la biblioteca?")["answer"]
    assert answer.startswith("TRADUCIDO:") and len(calls) == 2
    monkeypatch.setattr(ai_engine, "ask_model", lambda s, q: None)           # model down: still answers
    assert student.ask("¿Dónde está la biblioteca?")["answer"]


def test_the_model_is_told_to_use_the_users_language(student):
    from tests.conftest import PROMPTS
    student.ask("Unsa ang imong plano sa campus nemsu?")
    assert any("ALWAYS answer in the language" in p for p in PROMPTS[-1:])


def test_emojis_only_sometimes(student):
    plain = student.ask("hello")["answer"]
    assert not any(ch in plain for ch in "👋😊🙂")                    # a normal message: no emoji
    assert "👋" in student.ask("hello 😊")["answer"] or "😊" in student.ask("hello 😊")["answer"]
    results = [student.ask(f"hello po, thanks haha {i}")["answer"] for i in range(30)]
    with_emoji = [a for a in results if "👋" in a or "😊" in a or "🙂" in a]
    assert 5 < len(with_emoji) < 25                                    # "sometimes", not always
    again = [student.ask(f"hello po, thanks haha {i}")["answer"] for i in range(30)]
    assert results == again                                            # steady, not random flicker


def test_no_emoji_in_serious_replies(student):
    for text in ["What is Python? 😊", "I want to reserve a room haha 😊", "nawala akong phone 😊",
                 "my email please 😊"]:
        a = student.ask(text)
        assert not any(ch in a["answer"] for ch in "😊🙂👋📍"), text
    upset = student.ask("hello this is terrible and awful 😡")["answer"]
    assert "😊" not in upset and "🙂" not in upset


def test_greeting_with_friendly_extras_and_translated_campus_answers(student, monkeypatch):
    from app.ai import ai_engine
    assert "Kumusta" in student.ask("hello po haha 😊")["answer"] or "Hello" in student.ask("hello po haha 😊")["answer"]
    assert "NEMSAI" in student.ask("hi nemsai")["answer"]

    seen = []

    def fake_model(system_prompt, question):
        seen.append((system_prompt[:25], question))
        return "SA BISAYA: " + question[:15]
    monkeypatch.setattr(ai_engine, "ask_model", fake_model)
    answer = student.ask("asa ang library?")["answer"]                  # Bisaya question, English campus data
    assert answer.startswith("SA BISAYA: ") and "Library" in seen[0][1]
    assert student.ask("Where is the library?")["answer"].startswith("The Library")   # English stays as is


def test_help_me_asks_what_help_is_needed(student):
    a = student.ask("help me")
    assert a["answer"].startswith("Sure, I'm happy to help! What help do you need?")
    assert a["suggestions"]
    assert student.ask("tabangi ko")["answer"].startswith("Sige, malipay ko nga motabang! Unsang tabang")
    assert student.ask("patulong po")["answer"].startswith("Sige, masaya akong tumulong! Anong tulong")
    assert student.ask("I need help")["answer"].startswith("Sure, I'm happy")
    assert student.ask("help")["answer"].startswith("Sure, I'm happy")
    # real requests are not swallowed by it
    assert student.ask("can you help me find my phone?")["type"] == "report_form"
    assert student.ask("help me reserve a room")["type"] != "message" or "What help" not in student.ask("help me reserve a room")["answer"]


def test_small_talk_in_bisaya_tagalog_english(student):
    assert student.ask("pede makig amigo?")["answer"].startswith("Sige, pwede ta nga mag-amigo")
    assert student.ask("can we be friends?")["answer"].startswith("Of course, we can be friends")
    assert student.ask("how are you?")["answer"].startswith("I'm doing great")
    assert "😊" in student.ask("hi ❤️😊")["answer"] and "👋" not in student.ask("hi ❤️😊")["answer"]


# ----------------------------------------------- understanding like a person (model-assisted)
def _fake_brain(monkeypatch, rewrite_json=None, chat="Kumusta! Unsay matabang nako nimo?"):
    from app.ai import ai_engine, understand
    seen = []

    def brain(system_prompt, question):
        seen.append((system_prompt, question))
        if system_prompt.startswith("You help a university campus chatbot understand"):
            return rewrite_json
        if system_prompt.startswith("You are NEMSAI, the friendly assistant"):
            return chat
        return "MODEL ANSWER"
    monkeypatch.setattr(ai_engine, "ask_model", brain)
    return seen


def test_emoji_only_message_gets_a_friendly_reply(student):
    a = student.ask("😊😊")["answer"]
    assert a.startswith("Hi there! What can I help you with today?") and "😊" in a
    assert "Sorry" not in a


def test_unknown_wording_is_understood_by_the_model_then_handled_by_the_rules(student, monkeypatch):
    # slang the keyword rules do not know -> the model rewrites it -> the lost & found form opens
    _fake_brain(monkeypatch, '{"kind":"campus","english":"I lost my phone"}')
    a = student.ask("naunsa na ni kay wala nako makita akong selpon sa lawak")
    assert a["type"] == "report_form" and a["prefill"]["report_type"] == "Lost & Found"


def test_campus_question_without_keywords_reaches_the_model_with_both_versions(student, monkeypatch):
    seen = _fake_brain(monkeypatch, '{"kind":"campus","english":"What are the enrollment requirements?"}')
    assert student.ask("unsay kinahanglan para maka-enroll ko nga bag-o")["answer"] == "MODEL ANSWER"
    last = seen[-1][1]
    assert "unsay kinahanglan" in last and "Clear English version: What are the enrollment" in last


def test_smalltalk_gets_a_friendly_reply_and_offtopic_is_still_refused(student, monkeypatch):
    _fake_brain(monkeypatch, '{"kind":"smalltalk","english":"Hello, how are you?"}')
    assert student.ask("musta bro")["answer"] == "Kumusta! Unsay matabang nako nimo?"
    _fake_brain(monkeypatch, '{"kind":"offtopic","english":"Who won the NBA finals?"}')
    assert student.ask("who won the nba finals")["answer"] == OFF_TOPIC_RESPONSE


def test_bayot_question_gets_the_expected_bisaya_reply(student, monkeypatch):
    _fake_brain(monkeypatch, '{"kind":"smalltalk","english":"Are you gay?"}')
    assert student.ask("bayot ka?")["answer"] == "Di ko bayot."


def test_model_down_or_garbage_still_refuses_safely(student, monkeypatch):
    from app.ai import ai_engine
    for broken in (lambda s, q: None, lambda s, q: "not json at all", lambda s, q: '{"kind":"campus"}'):
        monkeypatch.setattr(ai_engine, "ask_model", broken)
        assert student.ask("zxqv blorp")["answer"] == OFF_TOPIC_RESPONSE


def test_follow_up_words_use_the_earlier_questions(student, monkeypatch):
    seen = _fake_brain(monkeypatch, '{"kind":"campus","english":"Where is the canteen near the library?"}')
    sid = student.post("/api/ask", json={"question": "where is the library?"}).json()["session_id"]
    student.post("/api/ask", json={"question": "ug ang kan-anan dapit ana?", "session_id": sid})
    rewrite_calls = [q for s, q in seen if s.startswith("You help a university campus chatbot")]
    assert rewrite_calls and "where is the library?" in rewrite_calls[-1]


def test_bisaya_where_questions_use_the_rules(student, monkeypatch):
    from app.ai import ai_engine
    monkeypatch.setattr(ai_engine, "ask_model", lambda s, q: None)    # no translation: keep the English facts
    a = student.ask("asa dapit ang room sa cite?")
    assert a["type"] == "map" and "ICT area" in a["answer"]
    assert "ICT area" in student.ask("asa ang cite")["answer"]


def test_acknowledgements_are_friendly_not_refused(student):
    assert student.ask("ouh")["answer"].startswith("Sige! Sulti lang")
    for word in ["ok", "sige", "okay", "i see", "ah ok sige"]:
        assert "Sorry, I can only" not in student.ask(word)["answer"]
    assert student.ask("sige")["answer"].startswith("Sige!")


def test_a_model_that_only_repeats_the_question_gets_treated_as_no_answer(student, monkeypatch):
    from app.ai import ai_engine
    monkeypatch.setattr(ai_engine, "ask_model", lambda s, q: "Nasaan ang room sa CITE (College of Information Technology Education)?")
    a = student.ask("what facilities are in the campus building near the gate")
    assert "Nasaan ang room" not in a["answer"]
