import { Fragment, lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, apiUrl, slug } from "../api.js";
import { useAuth } from "../auth.jsx";
import { EmptyState, Icon, Loading, PATHS, SearchBox } from "../components/Ui.jsx";
import MapPinLink from "../components/MapPinLink.jsx";

const LONG_TEXT = ["description", "message", "purpose", "additional_info"];
const ReportLocationMap = lazy(() => import("../components/ReportLocationMap.jsx"));
const formatUserType = (value) => String(value || "").replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

function SaveSuccessModal({ title, titleId, message, returnFocusRef, onClose }) {
  const doneButton = useRef(null);
  useEffect(() => { doneButton.current?.focus(); }, []);

  function close() {
    onClose();
    returnFocusRef.current?.focus();
  }

  return <div className="status-save-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget) close();
  }} onKeyDown={(event) => {
    if (event.key === "Escape") close();
    if (event.key === "Tab") {
      event.preventDefault();
      doneButton.current?.focus();
    }
  }}>
    <section className="status-save-modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <svg className="status-save-check" viewBox="0 0 52 52" aria-hidden="true">
        <circle cx="26" cy="26" r="23" />
        <path d="m14 27 8 8 16-18" />
      </svg>
      <h3 id={titleId}>{title}</h3>
      <p>{message}</p>
      <button ref={doneButton} className="btn small" type="button" onClick={close}>Done</button>
    </section>
  </div>;
}

function StatusForm({ kind, row, statuses, onChanged, locked = false, lockMessage = "" }) {
  const { setFlash } = useAuth();
  const [value, setValue] = useState(row.status);
  const [resolutionPhoto, setResolutionPhoto] = useState(null);
  const [requiresResolutionPhoto, setRequiresResolutionPhoto] = useState(row.status !== "Resolved");
  const [savedStatus, setSavedStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const cameraInput = useRef(null);
  const uploadInput = useRef(null);
  const saveButton = useRef(null);
  useEffect(() => {
    setValue(row.status);
    setRequiresResolutionPhoto(row.status !== "Resolved");
  }, [row.status]);

  async function save(e) {
    e.preventDefault();
    if (locked) return;
    const formElement = e.currentTarget;
    let needsPhoto = false;
    if (value === row.status && !resolutionPhoto) {
      setFlash({ text: "The report already has this status.", kind: "info" });
      return;
    }
    needsPhoto = ["reports", "concerns"].includes(kind) && value === "Resolved"
      && (requiresResolutionPhoto || Boolean(resolutionPhoto));
    if (needsPhoto && !resolutionPhoto) {
      setFlash({ text: "Take or select a completion photo before resolving this report.", kind: "error" });
      return;
    }
    setSavedStatus("");
    setSaving(true);
    try {
      let r;
      if (needsPhoto) {
        const form = new FormData();
        form.append("image", resolutionPhoto);
        r = await api(`/api/admin/records/${kind}/${row.id}/resolve`, { method: "POST", form });
      } else {
        r = await api(`/api/admin/records/${kind}/${row.id}/status`, { method: "POST", json: { status: value } });
      }
      if (needsPhoto && (r.status !== "Resolved" || !r.resolution_image_filename)) {
        throw new Error("The server did not confirm that the report was resolved with its completion photo. Refresh and try again.");
      }
      setFlash({ text: r.message, kind: "info" });
      setSavedStatus(r.message || `Status changed to ${value}.`);
      if (needsPhoto) {
        setResolutionPhoto(null);
        formElement.elements.image.value = "";
        formElement.elements.upload_image.value = "";
      }
      onChanged();
    } catch (err) {
      setFlash({ text: err.message, kind: "error" });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
    <form className="inline" onSubmit={save}>
      <select id={`status-${kind}-${row.id}`} aria-label="New status" value={value} disabled={saving || locked} onChange={(e) => {
        setValue(e.target.value);
        setRequiresResolutionPhoto(e.target.value === "Resolved" && (row.status !== "Resolved" || value !== "Resolved"));
        if (e.target.value !== "Resolved") setResolutionPhoto(null);
      }}>
        {statuses.map((s) => <option key={s}>{s}</option>)}
      </select>{" "}
      {["reports", "concerns"].includes(kind) && value === "Resolved" && <>
        <label className="muted" htmlFor={`resolution-photo-${kind}-${row.id}`}>
          Evidence photo {requiresResolutionPhoto ? "(required)" : "(optional replacement)"}
        </label>
        <div className="resolution-photo-picker">
          <div className="resolution-photo-options">
            <button type="button" className="btn small ghost" disabled={saving || locked} onClick={() => cameraInput.current?.click()}>Take a photo</button>
            <button type="button" className="btn small ghost" disabled={saving || locked} onClick={() => uploadInput.current?.click()}>Upload a photo</button>
          </div>
          <input ref={cameraInput} id={`resolution-camera-${kind}-${row.id}`} name="image" type="file" accept="image/*"
            capture="environment" hidden onChange={(e) => setResolutionPhoto(e.target.files?.[0] || null)} />
          <input ref={uploadInput} id={`resolution-photo-${kind}-${row.id}`} name="upload_image" type="file" accept="image/*"
            hidden onChange={(e) => setResolutionPhoto(e.target.files?.[0] || null)} />
          {resolutionPhoto && <small className="resolution-photo-name">Selected: {resolutionPhoto.name}</small>}
        </div>
      </>}
      <button ref={saveButton} className="btn small" type="submit" disabled={saving || locked || (value === row.status && !resolutionPhoto)}>
        {saving ? "Saving…" : "Save"}
      </button>
    </form>
    {locked && lockMessage && <small className="reservation-status-lock">{lockMessage}</small>}
    {savedStatus && <SaveSuccessModal title="Status saved" titleId={`status-save-title-${kind}-${row.id}`}
      message={savedStatus} returnFocusRef={saveButton} onClose={() => setSavedStatus("")} />}
    </>
  );
}

function AssignmentForm({ row, kind, assignees, onChanged }) {
  const { setFlash } = useAuth();
  const [value, setValue] = useState(row.assigned_admin_email || "");
  useEffect(() => setValue(row.assigned_admin_email || ""), [row.assigned_admin_email]);
  async function save(e) {
    e.preventDefault();
    try {
      const r = await api(`/api/admin/records/${kind}/${row.id}/assign`, {
        method: "POST", json: { assigned_admin_email: value || null },
      });
      setFlash({ text: r.message, kind: "info" });
    } catch (err) {
      setFlash({ text: err.message, kind: "error" });
    }
    onChanged();
  }
  return (
    <form className="inline" onSubmit={save} style={{ marginTop: 6 }}>
      <input aria-label={`Assign report ${row.id} to a department or administrator`} list={`assignees-${kind}-${row.id}`}
        value={value} onChange={(e) => setValue(e.target.value)} placeholder="Department or admin email" />
      <datalist id={`assignees-${kind}-${row.id}`}>
        {assignees.map((email) => <option key={email} value={email} />)}
      </datalist>
      {row.assigned_admin_email && <button className="btn small ghost" type="button" onClick={() => setValue("")}>Clear</button>}
      <button className="btn small" type="submit" disabled={value === (row.assigned_admin_email || "")}>Assign</button>
    </form>
  );
}

function AdminUpdateForm({ row, kind, onChanged }) {
  const { setFlash } = useAuth();
  const [message, setMessage] = useState("");
  const [sent, setSent] = useState("");
  const [saving, setSaving] = useState(false);
  const messageInput = useRef(null);
  useEffect(() => setMessage(""), [row.id]);
  async function save(event) {
    event.preventDefault();
    const trimmedMessage = message.trim();
    if (!trimmedMessage) {
      setFlash({ text: "Enter an update before sending it to the reporter.", kind: "error" });
      return;
    }
    setSaving(true);
    try {
      const result = await api(`/api/admin/records/${kind}/${row.id}/feedback`, {
        method: "POST", json: { message: trimmedMessage },
      });
      setFlash({ text: result.message, kind: "info" });
      setMessage("");
      setSent("Your update to the reporter has been sent.");
      onChanged();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
    finally { setSaving(false); }
  }
  return <>
    <form className="admin-update-form" onSubmit={save}>
      <label htmlFor={`admin-update-${kind}-${row.id}`}>Update for reporter</label>
      <textarea ref={messageInput} id={`admin-update-${kind}-${row.id}`} rows={3} maxLength={2000} value={message}
        onChange={(event) => setMessage(event.target.value)} placeholder="Share a status update or resolution details." />
      <button className="btn small" type="submit" disabled={saving || !message.trim()}>
        {saving ? "Sending…" : "Send update"}
      </button>
      {!message.trim() && !saving && <small className="admin-update-hint">Enter an update to enable sending.</small>}
    </form>
    {sent && <SaveSuccessModal title="Update sent to reporter" titleId={`update-sent-title-${kind}-${row.id}`}
      message={sent} returnFocusRef={messageInput} onClose={() => setSent("")} />}
  </>;
}

function FeedbackAdminTools({ row, onChanged }) {
  const { user, setFlash } = useAuth();
  const [message, setMessage] = useState(row.admin_response || "");
  const ownsResponse = !row.response_by_email || row.response_by_email.toLowerCase() === user?.email?.toLowerCase();
  const responseOwnerRole = row.response_by_role === "super_admin" ? "Super Admin"
    : row.response_by_role === "admin" ? "Admin" : "administrator";
  useEffect(() => setMessage(row.admin_response || ""), [row.admin_response]);
  async function save(event) {
    event.preventDefault();
    try {
      const result = await api(`/api/admin/feedback/${row.id}/response`, {
        method: "POST", json: { message },
      });
      setFlash({ text: result.message, kind: "info" }); onChanged();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }
  async function forward() {
    if (!window.confirm("Forward this feedback to the Super Admin for system review?")) return;
    try {
      const result = await api(`/api/admin/feedback/${row.id}/forward`, { method: "POST", json: {} });
      setFlash({ text: result.message, kind: "info" }); onChanged();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }
  return <div className="feedback-admin-tools">
    <form className="feedback-response-form" onSubmit={save}>
      <label htmlFor={`feedback-response-${row.id}`}>Response to student or faculty</label>
      <textarea id={`feedback-response-${row.id}`} rows={3} maxLength={2000} value={message}
        disabled={!ownsResponse}
        onChange={(event) => setMessage(event.target.value)} placeholder="Write a response or follow-up." />
      <button className="btn small" type="submit" disabled={!ownsResponse || !message.trim()}>Save response</button>
    </form>
    {row.response_by_email && <p className="feedback-response-owner">
      Responded by <strong>{row.response_by_name || row.response_by_email}</strong> ({responseOwnerRole})
      {row.response_at ? ` · ${new Date(row.response_at).toLocaleString()}` : ""}
      {!ownsResponse && <span> · Only this reviewer can edit the response.</span>}
    </p>}
    {user?.role === "admin" && row.feedback_scope === "campus" && <button className="btn small ghost" type="button" onClick={forward}>
      Forward to Super Admin
    </button>}
  </div>;
}

function adminActivityLabel(admin) {
  if (!admin.account_active) return "Admin account inactive";
  if (admin.online) return "Active now";
  if (!admin.last_active_at) return "No activity recorded";
  const elapsed = Math.max(0, Date.now() - new Date(admin.last_active_at).getTime());
  const minutes = Math.floor(elapsed / 60_000);
  if (minutes < 1) return "Last active less than a minute ago";
  if (minutes < 60) return `Last active ${minutes} ${minutes === 1 ? "minute" : "minutes"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `Last active ${hours} ${hours === 1 ? "hour" : "hours"} ago`;
  const days = Math.floor(hours / 24);
  return `Last active ${days} ${days === 1 ? "day" : "days"} ago`;
}

function AdminPicker({ id, admins, value, onChange, disabled = false }) {
  const [open, setOpen] = useState(false);
  const selected = admins.find((admin) => admin.email === value);
  return <div className="admin-picker">
    <button id={id} className="admin-picker-trigger" type="button" aria-haspopup="listbox" aria-expanded={open} disabled={disabled}
      onClick={() => setOpen((current) => !current)}>
      {selected ? <><i className={`admin-picker-dot${selected.online ? " is-online" : ""}`} />{selected.name}</> : "Choose an administrator"}
      <span aria-hidden="true">⌄</span>
    </button>
    {open && <div className="admin-picker-options" role="listbox" aria-label="Available administrators">
      {admins.length ? admins.map((admin) => <button key={admin.id} type="button" role="option"
        aria-selected={admin.email === value} disabled={disabled || !admin.account_active}
        className="admin-picker-option" onClick={() => { onChange(admin.email); setOpen(false); }}>
        <i className={`admin-picker-dot${admin.online ? " is-online" : ""}`} />
        <span className="admin-picker-person"><strong>{admin.name}</strong><small>{admin.email}</small></span>
        <span className="admin-picker-activity">{adminActivityLabel(admin)}</span>
      </button>) : <p className="muted admin-picker-empty">No configured admin accounts were found.</p>}
    </div>}
    {selected && <small className="admin-picker-selected-activity">{adminActivityLabel(selected)}</small>}
  </div>;
}

function ReviewWorkflow({ row, kind, assignees, onChanged }) {
  const { setFlash } = useAuth();
  const [note, setNote] = useState(row.workflow_review_note || "");
  const [assignee, setAssignee] = useState(row.assigned_admin_email || "");
  const [priority, setPriority] = useState(row.priority || "Medium");
  const [prioritySaved, setPrioritySaved] = useState("");
  const [savingPriority, setSavingPriority] = useState(false);
  const prioritySaveButton = useRef(null);
  const [assignmentSaved, setAssignmentSaved] = useState("");
  const [savingAssignment, setSavingAssignment] = useState(false);
  const assignmentButton = useRef(null);
  useEffect(() => setPriority(row.priority || "Medium"), [row.priority]);
  const canAssign = assignees.some((admin) => admin.email === assignee && admin.account_active);
  async function savePriority() {
    setSavingPriority(true);
    setPrioritySaved("");
    try {
      const result = await api(`/api/admin/records/${kind}/${row.id}/priority`, {
        method: "POST", json: { priority },
      });
      setFlash({ text: result.message, kind: "info" });
      setPrioritySaved(result.message || `Priority set to ${priority}.`);
      onChanged();
    } catch (error) {
      setFlash({ text: error.message, kind: "error" });
    } finally {
      setSavingPriority(false);
    }
  }
  async function decide(decision) {
    try {
      const result = await api(`/api/admin/records/${kind}/${row.id}/decision`, {
        method: "POST", json: { decision, note },
      });
      setFlash({ text: result.message, kind: "info" }); onChanged();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }
  async function assign(event) {
    event.preventDefault();
    setSavingAssignment(true);
    setAssignmentSaved("");
    try {
      const result = await api(`/api/admin/records/${kind}/${row.id}/assign`, {
        method: "POST", json: { assigned_admin_email: assignee },
      });
      setFlash({ text: result.message, kind: "info" });
      setAssignmentSaved(result.message || `Assigned to ${assignee}.`);
      onChanged();
    } catch (error) {
      setFlash({ text: error.message, kind: "error" });
    } finally {
      setSavingAssignment(false);
    }
  }
  return <>
  <section className="report-review-workflow">
    <h4>Report actions</h4>
    <p><b>Review status:</b> {row.workflow_review || "Pending"}</p>
    <div className="report-priority-control">
      <label htmlFor={`priority-${kind}-${row.id}`}>Set work priority</label>
      <select id={`priority-${kind}-${row.id}`} value={priority} disabled={savingPriority} onChange={(event) => setPriority(event.target.value)}>
        {["Urgent", "High", "Medium", "Low"].map((level) => <option key={level}>{level}</option>)}
      </select>
      <button ref={prioritySaveButton} className="btn small" type="button"
        disabled={savingPriority || priority === (row.priority || "Medium")} onClick={savePriority}>
        {savingPriority ? "Saving…" : "Save priority"}
      </button>
    </div>
    {row.workflow_reviewed_by && <p className="muted">Reviewed by {row.workflow_reviewed_by}{row.workflow_reviewed_at ? ` on ${row.workflow_reviewed_at}` : ""}</p>}
    {row.workflow_review_note && <p>{row.workflow_review_note}</p>}
    {row.workflow_review === "Pending" ? <>
      <label htmlFor={`review-note-${kind}-${row.id}`}>Review note (optional)</label>
      <textarea id={`review-note-${kind}-${row.id}`} rows={2} maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
      <div className="report-review-actions">
        <button className="btn small" type="button" onClick={() => decide("Accepted")}>Accept report</button>
        <button className="btn small danger" type="button" onClick={() => decide("Rejected")}>Reject report</button>
      </div>
    </> : row.workflow_review === "Accepted" && <form className="admin-assignment-form" onSubmit={assign}>
      <label htmlFor={`assign-review-${kind}-${row.id}`}>Assign to administrator</label>
      <AdminPicker id={`assign-review-${kind}-${row.id}`} admins={assignees} value={assignee} onChange={setAssignee}
        disabled={savingAssignment} />
      <button ref={assignmentButton} className="btn small" type="submit" disabled={!canAssign || savingAssignment}>
        {savingAssignment ? "Assigning…" : "Assign"}
      </button>
    </form>}
  </section>
  {prioritySaved && <SaveSuccessModal title="Priority saved" titleId={`priority-save-title-${kind}-${row.id}`}
    message={prioritySaved} returnFocusRef={prioritySaveButton} onClose={() => setPrioritySaved("")} />}
  {assignmentSaved && <SaveSuccessModal title="Administrator assigned" titleId={`assignment-save-title-${kind}-${row.id}`}
    message={assignmentSaved} returnFocusRef={assignmentButton} onClose={() => setAssignmentSaved("")} />}
  </>;
}

function DeleteRecordButton({ row, onChanged }) {
  const { setFlash } = useAuth();
  const [busy, setBusy] = useState(false);
  const recordKind = row.record_kind === "concern" ? "concerns" : "reports";
  const label = row.record_kind === "concern" ? "concern" : "report";
  async function remove() {
    if (!window.confirm(`Permanently delete ${label} #${row.id}? Its photo and generated PDF will also be deleted.`)) return;
    setBusy(true);
    try {
      const result = await api(`/api/admin/${recordKind}/${row.id}`, { method: "DELETE" });
      setFlash({ text: result.message, kind: "info" });
      onChanged();
    } catch (err) {
      setFlash({ text: err.message, kind: "error" });
    } finally {
      setBusy(false);
    }
  }
  return <button className="btn small danger" type="button" disabled={busy} onClick={remove}>
    {busy ? "Deleting..." : `Delete ${label}`}
  </button>;
}

/** "2026-10-29 11:26:02" -> date on one line, time (smaller) below it. */
function DateCell({ value }) {
  const [date, ...time] = String(value || "").split(" ");
  return <span>{date}{time.length > 0 && <><br /><small className="muted">{time.join(" ")}</small></>}</span>;
}

function reportCategoryTone(category) {
  const value = String(category || "").toLowerCase();
  if (/building\s*\/\s*structure|structural/.test(value)) return "care";
  if (/compliment|clean|food|landscap|pest/.test(value)) return "care";
  if (/complaint|safety|security|fire|hazard/.test(value)) return "safety";
  if (/maintenance|equipment|electrical|plumbing/.test(value)) return "maintenance";
  return "general";
}

function RecordCard({ row, columns, kind, spec, statuses, assignees = [], onChanged }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const { user } = useAuth();
  useEffect(() => {
    if (!detailsOpen) return undefined;
    const closeOnEscape = (event) => { if (event.key === "Escape") setDetailsOpen(false); };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [detailsOpen]);
  const scopeLabels = { campus: "Campus services", system: "NEMSAI / application", technical: "Technical issue" };
  const reference = row.record_kind === "concern" ? `NEMSAI-C-${String(row.id).padStart(4, "0")}`
    : kind === "feedback" ? `FB-${String(row.id).padStart(4, "0")}` : `NEMSAI-${String(row.id).padStart(4, "0")}`;
  const nameKey = ["reporter_name", "name", "requester_name"].find((key) => row[key] !== undefined);
  const emailKey = ["reporter_email", "email", "requester_email"].find((key) => row[key] !== undefined);
  const details = columns.filter(([, key]) => !["id", "created_at", "status", "assigned_admin_email",
    nameKey, emailKey, "submitter_role", "submitter_department"].includes(key) && row[key]);
  const isReservation = kind === "reservations";
  const reservationLocked = isReservation && Boolean(row.reviewed_by)
    && row.reviewed_by.toLowerCase() !== user?.email?.toLowerCase();
  const isFeedback = kind === "feedback";
  const feedbackStatusLocked = isFeedback && Boolean(row.response_by_email)
    && row.response_by_email.toLowerCase() !== user?.email?.toLowerCase();
  const isConcern = row.record_kind === "concern" || kind === "concerns";
  const category = row.concern_type || row.report_type || (isFeedback ? row.feedback_type : "");
  const categoryTone = reportCategoryTone(category);
  const reviewDetails = isReservation ? details.filter(([, key]) => ["reviewed_by", "reviewed_at", "review_note"].includes(key)) : [];
  const requestDetails = isReservation ? details.filter(([, key]) => !["reviewed_by", "reviewed_at", "review_note"].includes(key)) : details;
  const extraReservationDetails = requestDetails.filter(([, key]) => !["facility", "reservation_date", "time_range"].includes(key));
  return <article className={`record-card${row.record_kind === "concern" ? " report-concern-card" : ""}${isReservation ? " reservation-record-card" : ""}${isFeedback ? " feedback-record-card" : ""}`}>
    <div className="record-card-head">
      <div>{!isReservation && <span className={`badge record-kind-badge ${isFeedback ? "record-kind-feedback" : isConcern ? "record-kind-concern" : "record-kind-problem"}`}>{isFeedback ? "Feedback" : isConcern ? "Concern" : "Problem"}</span>}<strong>{reference}</strong>{category && <span className={`badge report-category-badge report-category-${categoryTone}`}>{category}</span>}<DateCell value={row.created_at} /></div>
      <span className={"badge s-" + slug(row.status)}>{row.status}</span>
    </div>
    {isFeedback && <div className="feedback-card-preview">
      <strong>{row[nameKey] || "Unknown sender"}</strong>
      <span>{shortText(row.message || "No message provided.", 140)}</span>
      <button className="btn small ghost" type="button" onClick={() => setDetailsOpen(true)}>View feedback</button>
    </div>}
    {isReservation && <div className="reservation-card-quick">
      <div><b>Room</b><span>{row.facility || "Not specified"}</span></div>
      <div><b>Date and time</b><span>{row.reservation_date || "Date not set"}{row.time_range ? ` · ${row.time_range}` : ""}</span></div>
    </div>}
    {isReservation && <button className="btn small ghost reservation-card-toggle" type="button"
      onClick={() => setDetailsOpen(true)}>View details</button>}
    {!isReservation && !isFeedback && <>
    <div className="record-card-person">
      <strong>{row[nameKey] || "Unknown sender"}</strong>
      {row[emailKey] && <a href={`mailto:${row[emailKey]}`}>{row[emailKey]}</a>}
      {row.submitter_role && <small>User type: {formatUserType(row.submitter_role)}</small>}
      {["reports", "concerns"].includes(kind) && <small>Department: {row.submitter_department || "Not provided"}</small>}
      {row.source === "photo" && <span className="badge ai-guess">Photo + NEMSAI · unverified</span>}
    {(kind === "concerns" || kind === "reports") && <span className={`badge priority-${slug(row.priority || "Medium")}`}>{row.priority || "Medium"} priority</span>}
    </div>
    {row.source === "photo" && row.ai && <div className="record-card-fields">
      {row.ai.urgent && <div><b>Priority flag</b><span>Possible hazard · needs administrator review</span></div>}
      {row.ai.issue_title && <div><b>NEMSAI suggestion</b><span>{row.ai.issue_title} ({row.ai.confidence || "low"} confidence)</span></div>}
      {row.ai.status === "analyzed" && <div className="record-card-long"><b>Repair planning estimate (admin only · unverified)</b><span>
        {row.ai.image_kind === "campus_issue" && ["yes", "possible"].includes(row.ai.shows_issue) ? <>
          Cost: {row.ai.estimated_budget_php_min != null && row.ai.estimated_budget_php_max != null
            ? `${PESO.format(row.ai.estimated_budget_php_min)} to ${PESO.format(row.ai.estimated_budget_php_max)} (${row.ai.estimate_confidence || "low"} confidence)`
            : "not estimable from the photo; inspect onsite"}. Workers: {row.ai.estimated_staff ?? "needs onsite assessment"}. Working days: {row.ai.estimated_days_min != null && row.ai.estimated_days_max != null
              ? `${row.ai.estimated_days_min} to ${row.ai.estimated_days_max}` : "needs onsite assessment"}.
          {row.ai.estimate_assumptions && ` ${row.ai.estimate_assumptions}`}
        </> : "No repair estimate: the image check did not identify a clear campus repair issue."}
      </span></div>}
      {row.ai.observations?.length > 0 && <div className="record-card-long"><b>Photo notes</b><span>{row.ai.observations.join(" · ")}</span></div>}
    </div>}
    <div className="record-card-fields">
      {requestDetails.map(([label, key]) => <div className={LONG_TEXT.includes(key) ? "record-card-long" : ""} key={key}>
        <b>{label}</b><span>{key === "feedback_scope" ? scopeLabels[row[key]] || row[key] : row[key]}</span>
      </div>)}
    </div>
    {(kind === "concerns" || kind === "reports") && <div className="report-workflow-controls">
      <div><label>Assigned department or administrator</label><AssignmentForm row={row} kind={kind} assignees={assignees} onChanged={onChanged} /></div>
      <AdminUpdateForm row={row} kind={kind} onChanged={onChanged} />
    </div>}
    <div className="record-card-links">
      {row.image_filename && <ReportPhoto filename={row.image_filename} />}
      {spec.pdf && <a href={`/api/pdf/${kind}/${row.id}`} target="_blank" rel="noopener noreferrer">Download PDF</a>}
    </div>
    <div className="record-card-footer">
      <div className="record-card-status"><label htmlFor={`status-${kind}-${row.id}`}>Update status</label>
        <StatusForm kind={kind} row={row} statuses={statuses} onChanged={onChanged} />
      </div>
      {row.record_kind && <DeleteRecordButton row={row} onChanged={onChanged} />}
    </div>
    </>}
    {detailsOpen && (isReservation || isFeedback) && <div className="record-details-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget) setDetailsOpen(false);
    }}>
      <section className="record-details-modal" role="dialog" aria-modal="true"
        aria-labelledby={`record-details-title-${kind}-${row.id}`} onMouseDown={(event) => event.stopPropagation()}>
        <header className="record-details-header">
          <div><span>{isReservation ? "Reservation details" : "Feedback details"}</span>
            <h3 id={`record-details-title-${kind}-${row.id}`}>{reference}</h3></div>
          <button type="button" className="record-details-close" onClick={() => setDetailsOpen(false)}
            aria-label="Close details" autoFocus>×</button>
        </header>
        <div className="record-details-content">
          {isReservation && <div className="reservation-card-quick record-details-reservation-summary">
            <div><b>Room</b><span>{row.facility || "Not specified"}</span></div>
            <div><b>Date and time</b><span>{row.reservation_date || "Date not set"}{row.time_range ? ` · ${row.time_range}` : ""}</span></div>
          </div>}
          <div className="record-card-person">
            <strong>{isReservation ? row.requester_name || "Unknown instructor" : row[nameKey] || "Unknown sender"}</strong>
            {(isReservation ? row.requester_email : row[emailKey]) && <a href={`mailto:${isReservation ? row.requester_email : row[emailKey]}`}>
              {isReservation ? row.requester_email : row[emailKey]}</a>}
            {row.submitter_role && <small>User type: {formatUserType(row.submitter_role)}</small>}
          </div>
          {isReservation ? <>
            {extraReservationDetails.length > 0 && <div className="record-card-fields reservation-request-fields">
              {extraReservationDetails.map(([label, key]) => <div className={LONG_TEXT.includes(key) ? "record-card-long" : ""} key={key}>
                <b>{label}</b><span>{row[key]}</span>
              </div>)}
            </div>}
            {reviewDetails.length > 0 && <div className="reservation-review-fields" aria-label="Review details">
              {reviewDetails.map(([label, key]) => <div className={key === "review_note" ? "reservation-review-note" : ""} key={key}>
                <b>{key === "reviewed_by" && row.status === "Approved" ? "Approved by" : label}</b>
                <span>{key === "reviewed_by"
                  ? `${row.reviewed_by_name || row.reviewed_by}${row.reviewed_by_role ? ` (${row.reviewed_by_role === "super_admin" ? "Super Admin" : "Admin"})` : ""}`
                  : row[key]}</span>
              </div>)}
            </div>}
          </> : <>
            <div className="record-card-fields">{requestDetails.map(([label, key]) => <div className={LONG_TEXT.includes(key) ? "record-card-long" : ""} key={key}>
              <b>{label}</b><span>{key === "feedback_scope" ? scopeLabels[row[key]] || row[key] : row[key]}</span>
            </div>)}</div>
            <FeedbackAdminTools row={row} onChanged={onChanged} />
          </>}
          <div className="record-card-footer">
            <div className="record-card-status"><label htmlFor={`status-${kind}-${row.id}`}>Update status</label>
              <StatusForm kind={kind} row={row} statuses={statuses} onChanged={onChanged}
                locked={isReservation ? reservationLocked : feedbackStatusLocked}
                lockMessage={isReservation
                  ? reservationLocked ? `Only the approving administrator, ${row.reviewed_by_name || row.reviewed_by}, can update this reservation.` : ""
                  : feedbackStatusLocked ? `Only the responding administrator, ${row.response_by_name || row.response_by_email}, can update this feedback status.` : ""} />
            </div>
          </div>
        </div>
      </section>
    </div>}
  </article>;
}

const CONF = { high: "fairly sure", medium: "somewhat sure", low: "not sure" };
const CHECK = { supports: "matches the photo", partly: "partly matches the photo",
                contradicts: "does not match the photo", cannot_tell: "cannot tell from the photo" };
const PESO = new Intl.NumberFormat("en-PH", { style: "currency", currency: "PHP", maximumFractionDigits: 0 });

function ReportPhoto({ filename, alt = "Student's uploaded report photo", title = "Open the student's uploaded photo" }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [filename]);
  if (!filename) return null;
  const url = apiUrl(`/api/uploads/${encodeURIComponent(filename)}`);
  return failed ? <span className="muted">Photo unavailable</span> : (
    <a className="report-photo-link" href={url} target="_blank" rel="noopener noreferrer"
       title={title}>
      <img className="report-photo-thumb" src={url} alt={alt}
           loading="lazy" onError={() => setFailed(true)} />
    </a>
  );
}

function Flags({ r }) {
  return (
    <>
      {r.urgent && <span className="badge urgent" title="Possible safety hazard, not confirmed">Possible hazard</span>}{" "}
      {r.source === "photo" && <span className="badge ai-guess" title="Sent with a photo and checked by NEMSAI">Photo + NEMSAI</span>}{" "}
      {r.source === "photo" && r.verification && r.verification !== "Unverified" &&
        <span className={"badge ver-" + slug(r.verification)}>{r.verification}</span>}
    </>
  );
}

/** Everything about one photo report: photo, student's words, NEMSAI notes, verification. */
function PhotoDetail({ row, apiKind, onChanged }) {
  const { setFlash } = useAuth();
  const { user } = useAuth();
  const ai = row.ai || {};
  const category = row.concern_type || row.report_type || (apiKind === "concerns" ? "Campus concern" : "Campus report");
  const categoryTone = reportCategoryTone(category);
  const [choice, setChoice] = useState(row.verification || "Unverified");
  const [note, setNote] = useState(row.verification_note || "");
  const [savedVerdict, setSavedVerdict] = useState("");
  const saveButton = useRef(null);
  async function save(e) {
    e.preventDefault();
    try {
      const r = await api(`/api/admin/${apiKind}/${row.id}/verify`, { method: "POST", json: { verification: choice, note } });
      setFlash({ text: r.message, kind: "info" });
      setSavedVerdict(r.message || "Your verdict was saved.");
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    onChanged();
  }
  return (
    <div className="photo-detail">
      {row.image_filename && <ReportPhoto filename={row.image_filename} />}
      <div className="photo-detail-summary">
        {row.urgent && <div className="urgent-note"><strong>Possible safety hazard (not confirmed).</strong> {ai.urgent_reason}</div>}
        <span className={`badge report-category-badge report-category-${categoryTone}`}>{category}</span>
        <h4>Student's report</h4>
        <p>{row.description}</p>
        <p className="muted">Location: {row.location}{row.noticed_when ? ` · Noticed: ${row.noticed_when}` : ""}{row.observed_cause ? ` · Cause mentioned: ${row.observed_cause}` : ""}</p>
        {row.latitude != null && row.longitude != null &&
          <MapPinLink latitude={row.latitude} longitude={row.longitude} />}
        {row.latitude != null && row.longitude != null ? <Suspense fallback={<div className="report-location-map-loading">Loading map…</div>}>
          <ReportLocationMap latitude={row.latitude} longitude={row.longitude} />
        </Suspense> : <div className="report-location-map-empty">No map pin was provided for this report.</div>}
      </div>
      <div className="photo-detail-analysis">
        <div className="photo-detail-text">
          <h4>NEMSAI analysis <span className="badge ai-guess">unverified</span></h4>
          {ai.status === "unavailable" || !row.ai ? <p>{ai.unavailable_reason === "no_provider_configured"
            ? "No NEMSAI vision provider key is configured for this backend. Add a supported key to the backend environment to enable photo analysis."
            : "The configured NEMSAI providers could not analyze this photo. Please review it by hand."}</p> : (
            <>
            <p><strong>{ai.issue_title || "No clear problem named"}</strong> · category {row.report_type} · {CONF[ai.confidence] || "not sure"}</p>
            {ai.observations && ai.observations.length > 0 && <ul>{ai.observations.map((o, i) => <li key={i}>{o}</li>)}</ul>}
            {row.description && !row.description.startsWith("(The student did not") &&
              <p className="muted">Description {CHECK[ai.description_check] || "was not compared"}. {ai.check_explanation}</p>}
            <section className="photo-admin-estimate">
              <h4>Preliminary severity and repair estimate <span className="badge ai-guess">NEMSAI estimate · unverified</span></h4>
              <p><strong>Severity:</strong> <span className={`badge severity-${ai.severity || "unclear"}`}>{(ai.severity || "unclear").toUpperCase()}</span>
                {ai.severity_reason ? ` ${ai.severity_reason}` : " Needs onsite review."}</p>
              <p><strong>Planning cost:</strong> {ai.estimated_budget_php_min != null && ai.estimated_budget_php_max != null
                ? <>{PESO.format(ai.estimated_budget_php_min)} to {PESO.format(ai.estimated_budget_php_max)} <small>({ai.estimate_confidence || "low"} confidence)</small></>
                : "Not estimable from available evidence; inspect onsite."}</p>
              <p><strong>Workers:</strong> {ai.estimated_staff != null ? `${ai.estimated_staff} (preliminary)` : "Needs onsite scope assessment."}</p>
              <p><strong>Working days:</strong> {ai.estimated_days_min != null && ai.estimated_days_max != null
                ? `${ai.estimated_days_min} to ${ai.estimated_days_max} (preliminary)` : "Needs onsite scope assessment."}</p>
              {ai.repair_approach && <p><strong>Possible repair approach:</strong> {ai.repair_approach}</p>}
              {user?.role === "super_admin" && ai.suggested_materials?.length > 0 && <p><strong>Suggested materials:</strong> {ai.suggested_materials.join(", ")}</p>}
              {ai.repair_steps?.length > 0 && <ul>{ai.repair_steps.map((step, i) => <li key={i}>{step}</li>)}</ul>}
              {ai.estimate_assumptions && <p className="muted"><strong>Assumptions:</strong> {ai.estimate_assumptions}</p>}
              {ai.pricing_basis && <p className="muted"><strong>Price basis:</strong> {ai.pricing_basis}</p>}
              {ai.pricing_sources?.length > 0 && <div><strong>Price sources:</strong><ul>{ai.pricing_sources.map((source, i) => (
                <li key={`${source.url}-${i}`}><a href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a></li>
              ))}</ul></div>}
              <small className="muted">NEMSAI screening only, not a diagnosis, quotation, or approved budget. Confirm onsite and price with current local supplier/labor rates.</small>
            </section>
            </>
          )}
          {user?.role === "admin" && <form className="verify-form" onSubmit={save}>
            <label htmlFor={`v-${row.id}`}>Your verdict on NEMSAI's findings</label>
            <select id={`v-${row.id}`} value={choice} onChange={(e) => setChoice(e.target.value)}>
              <option>Unverified</option><option>Confirmed</option><option>Not confirmed</option>
            </select>
            <textarea rows={2} maxLength={500} placeholder="Reason or onsite observations (optional)" aria-label="Reason for your verdict" value={note} onChange={(e) => setNote(e.target.value)} />
            <button ref={saveButton} className="btn small" type="submit">Save verdict</button>
            {row.verified_by && <span className="muted">Last set by {row.verified_by}</span>}
          </form>}
          {user?.role === "super_admin" && row.verification && row.verification !== "Unverified" &&
            <section className="verify-summary">
              <h4>Administrator verdict</h4>
              <span className={`badge ver-${slug(row.verification)}`}>{row.verification}</span>
              {row.verification_note && <p>{row.verification_note}</p>}
              {row.verified_by && <small className="muted">Set by {row.verified_by}</small>}
            </section>}
          {savedVerdict && <SaveSuccessModal title="Verdict saved"
            titleId={`verdict-save-title-${row.id}`} message={savedVerdict}
            returnFocusRef={saveButton} onClose={() => setSavedVerdict("")} />}
        </div>
      </div>
    </div>
  );
}

const shortText = (text, limit = 110) => {
  const value = String(text || "").trim();
  return value.length > limit ? value.slice(0, limit - 1) + "…" : value;
};

/**
 * Everything an admin needs for one record, rendered only after the row is opened.
 * Photo reports keep the richer verification view; every other record shows its fields.
 */
function RecordDetail({ row, apiKind, assignees, statuses, onChanged, superAdmin }) {
  const photoReport = ["reports", "concerns"].includes(apiKind) && row.source === "photo";
  const category = row.concern_type || row.report_type || (apiKind === "concerns" ? "Campus concern" : "Campus report");
  const categoryTone = reportCategoryTone(category);
  return (
    <div className="report-detail">
      {photoReport ? <PhotoDetail row={row} apiKind={apiKind} onChanged={onChanged} /> : (
        <div className={`report-detail-body${row.latitude != null && row.longitude != null ? " has-report-map" : ""}`}>
          <section className="report-detail-main">
            <span className={`badge report-category-badge report-category-${categoryTone}`}>{category}</span>
            <h4>What was reported</h4>
            <p className="report-card-description">{row.description || "No description provided."}</p>
            <div className="report-card-meta">
              <span><b>Location</b>{row.location || "Not provided"}</span>
              {row.latitude != null && row.longitude != null && <span><b>Map pin</b>
                <MapPinLink latitude={row.latitude} longitude={row.longitude} /></span>}
              {row.area && <span><b>Area</b>{row.area}</span>}
              {row.room && <span><b>Room</b>{row.room}</span>}
              {row.noticed_when && <span><b>When noticed</b>{row.noticed_when}</span>}
              {row.observed_cause && <span><b>Cause mentioned</b>{row.observed_cause}</span>}
            </div>
          </section>
          {row.latitude != null && row.longitude != null && <Suspense fallback={<div className="report-location-map-loading">Loading map…</div>}>
            <ReportLocationMap latitude={row.latitude} longitude={row.longitude} />
          </Suspense>}
          <aside className="report-card-reporter">
            <b>Submitted by</b>
            <strong>{row.reporter_name || "Unknown"}</strong>
            {row.reporter_email && <a href={`mailto:${row.reporter_email}`}>{row.reporter_email}</a>}
            <small>Department: {row.submitter_department || "Not provided"}</small>
            {row.submitter_role && <small>User type: {formatUserType(row.submitter_role)}</small>}
            {row.image_filename && <ReportPhoto filename={row.image_filename} />}
          </aside>
        </div>
      )}
      {row.status === "Resolved" && row.resolution_image_filename && <section className="report-resolution-photo">
        <h4>Completion photo</h4>
        <ReportPhoto filename={row.resolution_image_filename}
          alt="Administrator's completion photo" title="Open the administrator's completion photo" />
      </section>}
      {superAdmin ? <ReviewWorkflow row={row} kind={apiKind} assignees={assignees} onChanged={onChanged} /> : <section className="report-review-workflow">
        <h4>Report actions</h4>
        <div className="report-admin-status"><label>Update status</label><StatusForm kind={apiKind} row={row} statuses={statuses} onChanged={onChanged} /></div>
        <div className="report-review-actions">
          <a className="btn small ghost" href={`/api/pdf/${apiKind}/${row.id}`} target="_blank" rel="noopener noreferrer">Download PDF</a>
        </div>
        <AdminUpdateForm row={row} kind={apiKind} onChanged={onChanged} />
        {row.admin_feedback && <p className="report-last-update">Last update sent to the reporter: {row.admin_feedback}</p>}
      </section>}
    </div>
  );
}

function ReportStatusProgress({ status }) {
  const steps = ["Pending", "Under Review", "In Progress", "Resolved"];
  if (status === "Rejected") return <section className="report-status-progress is-rejected" aria-label="Report status: Rejected">
    <div className="report-status-copy"><strong>Progress</strong><span>Current step: Rejected</span></div>
    <div className="report-status-rejected"><span className="report-status-node">×</span><strong>Rejected</strong></div>
  </section>;
  const active = Math.max(0, steps.indexOf(status));
  return <section className="report-status-progress" aria-label={`Report status: ${status || "Pending"}`}>
    <div className="report-status-copy"><strong>Progress</strong><span>Current step: {status || "Pending"}</span></div>
    <div className="report-status-steps">
      <div className="report-status-track"><span style={{ width: `${active / (steps.length - 1) * 100}%` }} /></div>
      <ol>{steps.map((step, index) => <li key={step} className={(index < active || (status === "Resolved" && index === active)) ? "complete" : index === active ? "current" : ""}>
        <span className="report-status-node">{(index < active || (status === "Resolved" && index === active)) ? "✓" : index === active ? "●" : ""}</span><span>{step}</span>
      </li>)}</ol>
    </div>
  </section>;
}

/** Concerns / Reports / Feedback / Reservations for admins. */
export default function AdminList({ kind }) {
  const { user } = useAuth();
  const superAdmin = user?.role === "super_admin";
  const [params, setParams] = useSearchParams();
  const status = params.get("status") || "";
  const urgent = params.get("urgent") || "";
  const availableFeedbackScopes = superAdmin ? ["all", "campus", "suggestions", "system-technical"] : ["campus", "suggestions"];
  const requestedFeedbackScope = params.get("scope") || (superAdmin ? "all" : "campus");
  const feedbackScope = availableFeedbackScopes.includes(requestedFeedbackScope)
    ? requestedFeedbackScope : (superAdmin ? "all" : "campus");
  const requestedType = params.get("type") || "all";
  const typeFilter = ["concern", "problem"].includes(requestedType) ? requestedType : "all";
  const page = Math.max(1, Number(params.get("page") || 1));
  const selectedPriority = ["Urgent", "High", "Medium", "Low"].includes(params.get("priority")) ? params.get("priority") : "";
  const openOnly = params.get("open_only") === "true";
  const priorityRelevant = kind === "reports" && typeFilter !== "concern";
  const activeUrgent = priorityRelevant ? urgent : "";
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);                 // "<kind>-<id>" of the record whose details are shown
  const [q, setQ] = useState("");                         // search box
  useEffect(() => {
    if (!open) return undefined;
    const previousOverflow = document.body.style.overflow;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setOpen(null);
    };
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  const load = useCallback(() => {
    const query = new URLSearchParams({ page: String(page), page_size: "100" });
    if (status) query.set("status", status);
    if (activeUrgent) query.set("urgent", activeUrgent);
    if (kind === "feedback") query.set("scope", feedbackScope);
    if (kind === "reports" && typeFilter !== "all") query.set("record_type", typeFilter);
    if (selectedPriority) query.set("priority", selectedPriority);
    if (openOnly) query.set("open_only", "true");
    if (q.trim()) query.set("search", q.trim());
    api(`/api/admin/records/${kind}?${query}`).then(setData).catch(() => {});
  }, [kind, status, activeUrgent, feedbackScope, page, typeFilter, q, selectedPriority, openOnly]);
  useEffect(() => { setData(null); setQ(""); }, [kind, status, activeUrgent, feedbackScope, typeFilter, selectedPriority, openOnly]);
  useEffect(() => { const timer = window.setTimeout(load, 250); return () => window.clearTimeout(timer); }, [load]);
  useEffect(() => {
    if (!superAdmin || !["reports", "feedback"].includes(kind)) return undefined;
    const timer = window.setInterval(load, 30_000);
    return () => window.clearInterval(timer);
  }, [load, superAdmin, kind]);
  const feedbackTitles = { all: "All Feedback", campus: "Campus Feedback", suggestions: "Campus Suggestions",
    "system-technical": "System & Technical Feedback" };
  const pageTitle = kind === "feedback" ? feedbackTitles[feedbackScope] : data?.spec.title;
  useEffect(() => { if (data) document.title = `${pageTitle || data.spec.title} | NEMSU`; }, [data, pageTitle]);
  useEffect(() => {
    if (data?.pagination?.pages && page > data.pagination.pages) {
      const next = new URLSearchParams(params); next.set("page", String(data.pagination.pages)); setParams(next, { replace: true });
    }
  }, [data, page, params, setParams]);

  if (!data) return <Loading wide={1400} />;
  const { spec, rows: allRows, columns, statuses, current } = data;
  const visibleStatuses = kind === "feedback" && user?.role === "admin"
    ? statuses.filter((value) => value !== "Forwarded") : statuses;
  const assignees = data.assignees || [];
  const typeRows = allRows;
  const rows = allRows;
  const openedRecord = kind === "reports" ? rows.find((r) => {
    const apiKind = r.record_kind === "concern" ? "concerns" : "reports";
    return open === `${apiKind}-${r.id}`;
  }) : null;
  const base = `/admin/${kind}`;
  const filterHref = ({ nextStatus = "", nextUrgent = "" } = {}) => {
    const next = new URLSearchParams();
    if (nextStatus) next.set("status", nextStatus);
    if (kind === "reports" && typeFilter !== "all") next.set("type", typeFilter);
    if (kind === "feedback") next.set("scope", feedbackScope);
    if (priorityRelevant && nextUrgent) next.set("urgent", nextUrgent);
    if (selectedPriority) next.set("priority", selectedPriority);
    if (openOnly && (!nextStatus || ["Pending", "Under Review", "In Progress"].includes(nextStatus))) next.set("open_only", "true");
    return `${base}${next.toString() ? `?${next}` : ""}`;
  };

  return (
    <div className={`page${kind === "reports" ? " report-management-page" : ""}`} style={{ maxWidth: 1400 }}>
      <h2 className="page-title">{pageTitle || spec.title}</h2>
      <div className={kind === "reports" ? "report-filter-panel" : undefined}>
      {kind === "feedback" && <label className="admin-filter-label" htmlFor="admin-feedback-scope">
        Feedback view
        <select id="admin-feedback-scope" value={feedbackScope} onChange={(event) => {
          const next = new URLSearchParams(params);
          next.set("scope", event.target.value);
          next.delete("status");
          next.delete("page");
          setParams(next);
        }}>
          {superAdmin && <>
            <option value="all">All feedback</option>
            <option value="system-technical">System &amp; technical feedback</option>
          </>}
          <option value="campus">Campus feedback</option><option value="suggestions">Campus suggestions</option>
        </select>
      </label>}
      {kind === "reports" && <label className="admin-filter-label" htmlFor="admin-record-type">
        Record type
        <select id="admin-record-type" value={typeFilter} onChange={(e) => {
          const next = new URLSearchParams(params);
          if (e.target.value === "all") next.delete("type"); else next.set("type", e.target.value);
          if (e.target.value === "concern") next.delete("urgent");
          next.delete("page");
          setParams(next);
        }}>
          <option value="all">All records</option><option value="concern">Concerns</option><option value="problem">Reports</option>
        </select>
      </label>}
      <div className="filters">
        {kind === "reports" && <span className="filter-label">Status</span>}
        <Link to={filterHref()} className={!current ? "on" : ""}>All statuses</Link>
        {visibleStatuses.map((s) => <Link key={s} to={filterHref({ nextStatus: s, nextUrgent: urgent })} className={current === s ? "on" : ""}>{s}</Link>)}
      </div>
      {priorityRelevant && (
        <div className="filters" aria-label="Filter possible safety hazards">
          <span className="filter-label">AI safety flag:</span>
          <Link to={filterHref({ nextStatus: status })} className={!urgent ? "on" : ""}>All flags</Link>
          <Link to={filterHref({ nextStatus: status, nextUrgent: "1" })} className={urgent ? "on" : ""}>Possible hazards only</Link>
        </div>
      )}
      {kind === "reports" && <div className="filters" aria-label="Filter by assigned priority">
        <span className="filter-label">Work priority:</span>
        {["", "Urgent", "High", "Medium", "Low"].map((level) => <button key={level || "all"} type="button"
          className={selectedPriority === level ? "on" : ""} onClick={() => {
            const next = new URLSearchParams(params);
            if (level) next.set("priority", level); else next.delete("priority");
            next.delete("page"); setParams(next);
          }}>{level || "All priorities"}</button>)}
      </div>}
      {(["reports", "concerns", "feedback", "reservations"].includes(kind)) && (
        <SearchBox value={q} onChange={(value) => {
          setQ(value);
          if (page !== 1) { const next = new URLSearchParams(params); next.delete("page"); setParams(next, { replace: true }); }
        }} shown={rows.length} total={data.pagination?.total || 0}
                   placeholder={`Search ${spec.title.toLowerCase()}...`} />
      )}
      </div>
      {rows.length ? kind === "reports" ? (
        <>
          <p className="report-list-note">{superAdmin
            ? `Priority is set by the Super Admin. Select a row to review, assign, or update its work priority.`
            : `${rows.length} assigned ${rows.length === 1 ? "report" : "reports"} shown. Select one to update its status or send the reporter an update.`}</p>
          <section className="report-manage-list" aria-label="Reports and concerns">
            {rows.map((r) => {
              const isConcern = r.record_kind === "concern";
              const apiKind = isConcern ? "concerns" : "reports";
              const rowKey = `${apiKind}-${r.id}`;
              const reference = `${isConcern ? "NEMSAI-C-" : "NEMSAI-"}${String(r.id).padStart(4, "0")}`;
              const category = r.concern_type || r.report_type || (isConcern ? "Campus concern" : "Campus report");
              const categoryTone = reportCategoryTone(category);
              return <article key={rowKey} className={`report-manage-card${r.urgent ? " is-urgent" : ""}`}>
                <button type="button" className="report-manage-summary"
                        aria-label={`Open details for ${reference}: ${shortText(r.description, 220) || "No description provided."}`}
                        onClick={() => setOpen(rowKey)}>
                  <span className="report-manage-title">
                    <strong>{reference}</strong>
                    <span className={`badge record-kind-badge ${isConcern ? "record-kind-concern" : "record-kind-problem"}`}>{isConcern ? "Concern" : "Problem"}</span>
                    <span className={`badge report-category-badge report-category-${categoryTone}`}>{category}</span>
                    <span className="report-manage-issue">
                      <small>What happened</small>
                      <strong>{shortText(r.description, 220) || "No description provided."}</strong>
                    </span>
                  </span>
                  <span className="report-manage-status">
                    <span className={`badge priority-${slug(r.priority || "Medium")}`}>{r.priority || "Medium"}</span>
                    <span className={`badge s-${slug(r.status)}`}>{r.status}</span>
                    <Icon d={PATHS.arrow} size={16} />
                  </span>
                </button>
                <div className="report-manage-meta">
                  <span><b>Submitted</b><DateCell value={r.created_at} /></span>
                  <span><b>Location</b>{r.location || "Not provided"}{r.area && <small>Area: {r.area}</small>}
                    {r.room && <small>{r.room}</small>}
                    {r.latitude != null && r.longitude != null && <MapPinLink latitude={r.latitude} longitude={r.longitude}>View map pin</MapPinLink>}</span>
                  <span><b>Reporter</b>{r.reporter_name || "Unknown"}{r.reporter_email && <small>{r.reporter_email}</small>}
                    <small>Department: {r.submitter_department || "Not provided"}</small></span>
                  <span><b>Assigned</b>{r.assigned_admin_email || "Unassigned"}</span>
                  <span className="report-manage-flags"><b>Flags</b><Flags r={r} />{r.ai?.status === "analyzed" && <span className={`badge severity-${r.ai.severity || "unclear"}`}>{(r.ai.severity || "unclear").toUpperCase()}</span>}</span>
                </div>
                <ReportStatusProgress status={r.status} />
              </article>;
            })}
          </section>
          {openedRecord && (() => {
            const apiKind = openedRecord.record_kind === "concern" ? "concerns" : "reports";
            const reference = `${apiKind === "concerns" ? "NEMSAI-C-" : "NEMSAI-"}${String(openedRecord.id).padStart(4, "0")}`;
            return (
              <div className="report-dialog-backdrop" onClick={() => setOpen(null)}>
                <section className="report-dialog" role="dialog" aria-modal="true" aria-labelledby="report-dialog-title"
                         onClick={(event) => event.stopPropagation()}>
                  <header className="report-dialog-header">
                    <div>
                      <span className="report-dialog-eyebrow">{apiKind === "concerns" ? "Concern details" : "Problem report details"}</span>
                      <h3 id="report-dialog-title">{reference}</h3>
                    </div>
                    <button type="button" className="report-dialog-close" onClick={() => setOpen(null)}
                            aria-label="Close report details" autoFocus>×</button>
                  </header>
                  <div className="report-dialog-content">
                    <RecordDetail row={openedRecord} apiKind={apiKind} assignees={assignees} statuses={statuses} onChanged={load} superAdmin={superAdmin} />
                  </div>
                </section>
              </div>
            );
          })()}
        </>
      ) : (
        <section className={`record-card-list${kind === "reservations" ? " reservation-record-list" : ""}`} aria-label={spec.title}>
          {rows.map((row) => <RecordCard key={row.id} row={row} columns={columns} kind={kind}
            spec={spec} statuses={visibleStatuses} assignees={assignees} onChanged={load} />)}
        </section>
      ) : q ? (
        <EmptyState title="No matches">Nothing matches "{q}". Try fewer or different words.</EmptyState>
      ) : (
        <EmptyState title="Nothing here">
          Nothing here{activeUrgent ? " marked as a possible hazard" : ""}{current ? " with status " + current : ""}.
        </EmptyState>
      )}
      {data.pagination?.total > 0 && data.pagination.pages > 1 && <div className="dataset-toolbar" aria-label="Record pages">
        <span className="muted">Page {page} of {data.pagination.pages} ({data.pagination.total} records)</span>
        <div><button className="btn secondary" type="button" disabled={page <= 1} onClick={() => {
          const next = new URLSearchParams(params); next.set("page", String(page - 1)); setParams(next);
        }}>Previous</button>{" "}
          <button className="btn secondary" type="button" disabled={page >= data.pagination.pages} onClick={() => {
            const next = new URLSearchParams(params); next.set("page", String(page + 1)); setParams(next);
          }}>Next</button></div>
      </div>}
    </div>
  );
}
