"""ai/response.py - builds the JSON answers sent to the chat window."""

from app.prompts.systemPrompt import OFF_TOPIC_RESPONSE  # noqa: F401  (re-exported)

NO_INFO = "I don't have enough campus information to answer that."

def clarify(suggestions=None):
    """Ask the user to rephrase instead of a dead-end 'I don't know'."""
    from app.ai import texts
    text = texts.en("clarify_some" if suggestions else "clarify_none")
    result = {"type": "message", "answer": text}
    if suggestions:
        result["suggestions"] = list(suggestions)
    return result


PRIVATE_REFUSAL = (
    "I can't share private account information such as email addresses, "
    "account IDs, passwords, or other personal details."
)

KIND_TITLES = {
    "concerns": "concerns", "reports": "reports",
    "feedback": "feedback", "reservations": "reservations",
}


def message(answer):
    return {"type": "message", "answer": answer}


def map_card(answer, map_url, embed_url, title="NEMSU Tandag Main Campus"):
    """Shows a Google Map card under the answer in the chat window."""
    return {"type": "map", "answer": answer,
            "map": {"title": title, "url": map_url, "embed_url": embed_url}}


def form(kind, answer, prefill=None):
    """kind: concern_form, report_form, feedback_form, reservation_form.

    faculty_form is temporarily disabled with the instructor-availability feature.
    """
    result = {"type": kind, "answer": answer}
    if prefill:
        result["prefill"] = prefill
    return result


def _short(text, limit=80):
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _line(kind, r, show_person, own=False):
    if kind == "concerns":
        place = r["location"] + (f", {r['room']}" if r.get("room") else "")
        text = f"#{r['id']} {r['concern_type']} — {place}: {_short(r['description'])}"
        person = f"{r['reporter_name']} ({r['reporter_email']})"
    elif kind == "reports":
        place = r["location"] + (f", {r['room']}" if r.get("room") else "")
        text = f"#{r['id']} {r['report_type']} — {place}: {_short(r['description'])}"
        person = f"{r['reporter_name']} ({r['reporter_email']})"
    elif kind == "feedback":
        text = f"#{r['id']} {r['feedback_type']} — {r['area']}: {_short(r['message'])}"
        person = f"{r['name']} ({r['email']})"
    else:
        text = (f"#{r['id']} {r['facility']} — {r['reservation_date']} "
                f"{r['start_time']}-{r['end_time']}: {_short(r['purpose'])}")
        person = f"{r['requester_name']} ({r['requester_email']})"
    parts = [text]
    if show_person:
        parts.append(person)
    parts.append(r["created_at"][:10])
    parts.append(r["status"])
    if own and kind in ("concerns", "reports") and r.get("admin_feedback"):
        label = "Rejection reason" if r["status"] == "Rejected" else "Admin update"
        parts.append(f"{label}: {_short(r['admin_feedback'], 220)}")
    return "- " + " — ".join(parts)


def format_records(kind, rows, total, status, show_person, own=False):
    label = KIND_TITLES[kind]
    status_text = f"{status.lower()} " if status else ""
    scope = "your " if own else ""
    if total == 0:
        return f"There are no {status_text}{label} recorded{' for you' if own else ''}."
    title = f"{scope}{status_text}{label} ({total})"
    header = "**" + title[0].upper() + title[1:] + "**"
    if kind == "reservations":
        entries = []
        for row in rows:
            schedule = (f"{row.get('reservation_date') or 'Date not set'} · "
                        f"{row.get('start_time') or ''}–{row.get('end_time') or ''}")
            fields = [f"**Schedule:** {schedule}"]
            if show_person:
                instructor = row.get("requester_name") or "Unknown instructor"
                if row.get("requester_email"):
                    instructor += f" ({row['requester_email']})"
                fields.append(f"**Instructor:** {instructor}")
            fields.extend((f"**Purpose:** {row.get('purpose') or 'Not provided'}",
                           f"**Status:** {row.get('status') or 'Unknown'}"))
            heading = f"#{row['id']} · {row.get('facility') or 'Room not specified'}"
            entries.append(f"- **{heading}**: " + " · ".join(fields))
        text = header + "\n" + "\n".join(entries)
        if total > len(rows):
            text += f"\n\n…and {total - len(rows)} more. Open the Admin Dashboard to see all reservations."
        return text
    if kind in ("reports", "concerns"):
        entries = []
        for row in rows:
            category_key = "report_type" if kind == "reports" else "concern_type"
            category = row.get(category_key) or ("Report" if kind == "reports" else "Concern")
            location = row.get("location") or "Location not specified"
            if row.get("room"):
                location += f" · {row['room']}"
            description_key = "description"
            fields = [f"**Location:** {location}",
                      f"**Details:** {row.get(description_key) or 'No details provided'}"]
            if show_person:
                person = row.get("reporter_name") or "Unknown submitter"
                if row.get("reporter_email"):
                    person += f" ({row['reporter_email']})"
                fields.append(f"**Submitted by:** {person}")
            submitted = (row.get("created_at") or "")[:10]
            if submitted:
                fields.append(f"**Submitted:** {submitted}")
            fields.append(f"**Status:** {row.get('status') or 'Unknown'}")
            entries.append(f"- **#{row['id']} · {category}**: " + " · ".join(fields))
        text = header + "\n" + "\n".join(entries)
        if total > len(rows):
            text += f"\n\n…and {total - len(rows)} more. Open the Admin Dashboard to see all {label}."
        return text
    lines = [_line(kind, r, show_person, own=own) for r in rows]
    text = header + "\n" + "\n".join(lines)
    if total > len(rows):
        extra = total - len(rows)
        text += f"\n\n…and {extra} more." + (
            " Open the Admin Dashboard to see all of them." if show_person else "")
    return text
