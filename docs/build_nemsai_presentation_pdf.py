"""Build the NEMSAI presentation guide PDF from its approved talk track."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table,
    TableStyle,
)


OUT = Path(__file__).with_name("NEMSAI_System_Presentation_Script.pdf")
NAVY = colors.HexColor("#14345A")
BLUE = colors.HexColor("#2367B1")
PALE = colors.HexColor("#EDF5FC")
INK = colors.HexColor("#24364B")
MUTED = colors.HexColor("#63758A")
GREEN = colors.HexColor("#24724B")

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(
    name="CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold",
    fontSize=23, leading=27, textColor=NAVY, alignment=TA_CENTER, spaceAfter=9,
))
styles.add(ParagraphStyle(
    name="CoverSub", parent=styles["Normal"], fontName="Helvetica",
    fontSize=11, leading=15, textColor=MUTED, alignment=TA_CENTER,
))
styles.add(ParagraphStyle(
    name="SectionHead", parent=styles["Heading2"], fontName="Helvetica-Bold",
    fontSize=14, leading=17, textColor=NAVY, spaceBefore=2, spaceAfter=7,
))
styles.add(ParagraphStyle(
    name="Talk", parent=styles["BodyText"], fontName="Helvetica",
    fontSize=9.4, leading=13.2, textColor=INK, spaceAfter=6,
))
styles.add(ParagraphStyle(
    name="SmallNote", parent=styles["BodyText"], fontName="Helvetica",
    fontSize=8.2, leading=11, textColor=MUTED, spaceAfter=4,
))
styles.add(ParagraphStyle(
    name="Label", parent=styles["BodyText"], fontName="Helvetica-Bold",
    fontSize=8.5, leading=11, textColor=BLUE, spaceBefore=4, spaceAfter=3,
))
styles.add(ParagraphStyle(
    name="BulletTalk", parent=styles["BodyText"], fontName="Helvetica",
    fontSize=9.1, leading=12.4, textColor=INK, leftIndent=11,
    firstLineIndent=-8, bulletIndent=0, spaceAfter=3,
))


class GuideDoc(BaseDocTemplate):
    def __init__(self, filename):
        width, height = A5
        super().__init__(filename, pagesize=A5, leftMargin=17 * mm,
                         rightMargin=17 * mm, topMargin=18 * mm,
                         bottomMargin=17 * mm, title="NEMSAI System Presentation Script",
                         author="NEMSAI | NEMSU Tandag")
        frame = Frame(self.leftMargin, self.bottomMargin,
                      width - self.leftMargin - self.rightMargin,
                      height - self.topMargin - self.bottomMargin,
                      id="phone-friendly", leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0)
        self.addPageTemplates(PageTemplate(id="guide", frames=frame, onPage=self.decorate))

    def decorate(self, canvas, doc):
        width, height = A5
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, height - 7 * mm, width, 7 * mm, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 7.4)
        canvas.setFillColor(MUTED)
        canvas.drawString(17 * mm, 10 * mm, "NEMSAI  |  PRESENTATION SCRIPT")
        canvas.drawRightString(width - 17 * mm, 10 * mm, f"{doc.page}")
        canvas.restoreState()


def para(text, style="Talk"):
    return Paragraph(text, styles[style])


def section(number, title, say, show=None, connection=None, note=None):
    out = [para(f"{number}  {title}", "SectionHead"),
           para(f"<b>Say:</b> '{say}'")]
    if show:
        out.extend([para("DEMO", "Label"), para(show)])
    if connection:
        out.append(para(f"<b>Connection:</b> {connection}"))
    if note:
        out.append(para(f"<b>Presenter note:</b> {note}", "SmallNote"))
    out.append(Spacer(1, 4))
    return out


story = [Spacer(1, 15 * mm),
         para("NEMSAI", "CoverTitle"),
         para("System Presentation Script", "CoverTitle"),
         para("NEMSU Tandag campus assistant and service-request system", "CoverSub"),
         Spacer(1, 10 * mm)]

cover = Table([[para("A PAGE-BY-PAGE WALKTHROUGH", "Label")],
               [para("A five-to-seven-minute talk track for students, instructors, campus admins, and Super Admins.")]],
              colWidths=[A5[0] - 44 * mm])
cover.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, -1), PALE),
    ("BOX", (0, 0), (-1, -1), .8, colors.HexColor("#C9D9EA")),
    ("LEFTPADDING", (0, 0), (-1, -1), 12),
    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
    ("TOPPADDING", (0, 0), (-1, -1), 10),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
]))
story.extend([cover, Spacer(1, 7 * mm),
              para("HOW TO USE THIS GUIDE", "SectionHead"),
              para("Read the Say paragraphs as your presentation script. Use the Demo cues if you have a test account and sample records. The single-column A5 portrait layout is made to fit-width on an iPhone 12 and remains comfortable to view or print on desktop."),
              para("NEMSAI pages and tools depend on account role. Demonstrate only the pages available to your account. Use sample records and protect personal information.", "SmallNote"),
              Spacer(1, 4 * mm),
              para("PRESENTATION FLOW", "SectionHead"),
              para("Welcome and purpose  >  Student / instructor pages  >  Admin work queues  >  Super Admin tools  >  Connections  >  Campus value")])

story.append(PageBreak())
story += section("1", "Opening and purpose",
    "Good day. I'm presenting NEMSAI, the NEMSU Tandag campus assistant and service-request system. Its purpose is to bring campus information, issue reporting, follow-up, announcements, and administration tools into one connected place. Students and instructors can ask for help or submit a concern, while authorized staff can review requests and follow their progress.",
    show="Sign in, then show the student Home page. Point out that navigation changes with the user's role.")
story += section("2", "Student Home dashboard",
    "Home is the student's starting point. It shows campus announcements and direct links to NEMSAI Assistant, My Reports, Feedback and Suggestions, and Profile. Pending counts help students return to requests that still need attention.",
    show="Show one announcement, then point to My Reports and the assistant shortcut.")
story += section("3", "Notifications",
    "Notifications gathers active announcements from the administration. Students and instructors can check dates, details, and who posted an update without searching through separate messages.",
    connection="The same announcements also appear on Home, giving users more than one way to find updates.")

story.append(PageBreak())
story += section("4", "NEMSAI Assistant",
    "The assistant answers questions using campus and room information maintained in the system. Users can ask about locations, facilities, room records, or how to submit a request. Chat supports typing, voice, maps, and photo-based issue reporting.",
    show="Ask a campus question, then show a room or location answer. If possible, demonstrate a photo submission and review the suggested details.",
    note="Photo analysis is preliminary. It can suggest a category or flag a possible hazard, but an administrator reviews the record and confirms what is actionable.")
story += section("5", "My Reports",
    "My Reports combines a user's submitted concerns and problem reports. Each card shows its category, location, status, and progress. Users can open details, read administrator updates, and access a generated PDF when available.",
    show="Compare a concern and a report. Open one record and point out its progress timeline.",
    connection="Staff update the same record in the admin queue, and users can follow its progress here. The page refreshes automatically while it is open.")

story.append(PageBreak())
story += section("6", "Feedback and Profile",
    "Feedback and Suggestions gives users a structured way to comment on campus services or the NEMSAI application. Profile shows account details and available settings. Eligible students and instructors can manage face sign-in enrollment there.")
story += section("7", "Instructor Reservations",
    "Instructor accounts also have Reservations. Instructors can browse recorded facilities, check listed availability, and submit a reservation request. Administrators review those requests and record their decision.",
    connection="Room information is maintained in administrative campus data tools, providing a shared source for the assistant and room directory.")
story += section("8", "Admin Dashboard",
    "The Admin Dashboard turns incoming work into a clear overview. It shows pending concerns and reports, assigned work, possible photo hazards, status charts, submission trends, and locations. Each attention card opens the matching queue.",
    show="Open the pending concern, pending report, and possible-hazard queues. Point out that a hazard flag is a suggestion for human review.")

story.append(PageBreak())
story += section("9", "Manage Reports: review to resolution",
    "Manage Reports is where authorized staff inspect concern and report details. They can view categories, locations, and photos; review NEMSAI suggestions; set priority; assign work; update status; and send an update to the submitter. Super Admin review actions can accept or reject a record before assignment.",
    show="Open a sample record. Point to its category badge, review controls, assignment or status tools, and progress information.",
    connection="A user submits a record, staff review and assign it, the responsible person completes the work, and the updated status becomes visible to the user.")
story += section("10", "Other administration pages",
    "Account Checks lets staff review registration details and supporting documents. Reservations and Feedback have their own queues. Admins can publish Announcements. Super Admin tools include Users, online-user activity, Help Messages, Campus Data, and System Control.",
    note="Campus Data maintains room records and campus information used by other parts of NEMSAI. System Control covers administrator accounts, connected services, AI integrations, storage and export, service health, and privileged activity.")

story.append(PageBreak())
story += section("11", "How the pages connect",
    "NEMSAI connects four parts of campus service. First, students and instructors find information or submit a request. Second, the request is stored as a structured campus record. Third, administrators review, assign, and update it. Finally, users return to My Reports to see progress. Campus data also feeds the assistant and room directory, while announcements reach users through Home and Notifications.")
flow = Table([[para("CAMPUS INFORMATION", "Label"), para("ASSISTANT / FORMS", "Label")],
              [para("NEXT", "SmallNote"), para("NEXT", "SmallNote")],
              [para("SHARED CAMPUS RECORD", "Label"), para("ADMIN REVIEW + ASSIGNMENT", "Label")],
              [para("NEXT", "SmallNote"), para("NEXT", "SmallNote")],
              [para("USER STATUS AND FOLLOW-UP", "Label"), para("ANNOUNCEMENTS + FEEDBACK", "Label")]],
             colWidths=[(A5[0] - 44 * mm) / 2] * 2)
flow.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, -1), PALE),
    ("BOX", (0, 0), (-1, -1), .7, colors.HexColor("#C9D9EA")),
    ("INNERGRID", (0, 0), (-1, -1), .35, colors.white),
    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
]))
story.extend([para("PAGE CONNECTIONS AT A GLANCE", "Label"), flow, Spacer(1, 8)])
story += section("12", "Why it is useful at NEMSU",
    "NEMSAI gives the NEMSU Tandag community a consistent place to find campus information and raise issues. Structured categories, locations, map pins, and optional photos help staff understand what needs attention. Queues, priorities, and status updates help administrators organize work. Students can see that a request has been received and follow its progress instead of wondering where it went.")

closing = Table([[para("CLOSING LINE", "Label")],
                 [para("The value of NEMSAI is the connection between campus knowledge, community requests, and accountable follow-up. It helps the campus share information, respond to issues, and keep users informed through one system.")]],
                colWidths=[A5[0] - 44 * mm])
closing.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EAF5EF")),
    ("BOX", (0, 0), (-1, -1), .8, colors.HexColor("#B9DCC7")),
    ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 11),
    ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
]))
story.extend([Spacer(1, 5), closing])


if __name__ == "__main__":
    GuideDoc(str(OUT)).build(story)
    print(OUT)
