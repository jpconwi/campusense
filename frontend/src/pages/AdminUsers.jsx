import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Loading, SearchBox } from "../components/Ui.jsx";
import AdminOnlineUsers from "./AdminOnlineUsers.jsx";
import AdminAccounts from "./AdminAccounts.jsx";

const API_BASE = import.meta.env.VITE_API_URL || "";
const DAY_IN_MILLISECONDS = 24 * 60 * 60 * 1000;
const SUSPENSION_CHOICES = [
  ["3_days", "3 days"],
  ["15_days", "15 days"],
  ["1_month", "1 month"],
  ["banned", "Permanent ban"],
];

function deletionCountdownLabel(purgeAfter) {
  if (!purgeAfter) return "Deletion date unavailable";
  const purgeTime = Date.parse(purgeAfter);
  if (!Number.isFinite(purgeTime)) return "Deletion date unavailable";
  const days = Math.max(0, Math.ceil((purgeTime - Date.now()) / DAY_IN_MILLISECONDS));
  return `${days} day${days === 1 ? "" : "s"} left`;
}

function formatAccountDate(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit",
  }).format(date);
}

function RoleForm({ user, onChanged }) {
  const { setFlash } = useAuth();
  const [role, setRole] = useState(user.role || "student");
  async function save(event) {
    event.preventDefault();
    try {
      const result = await api(`/api/admin/users/${user.id}/role`, { method: "POST", json: { role } });
      setFlash({ text: result.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    onChanged();
  }
  return <form className="inline" onSubmit={save}>
    <select aria-label="Role" value={role} onChange={(event) => setRole(event.target.value)}>
      <option value="student">student</option><option value="instructor">instructor</option>
    </select>
    <button className="btn small" type="submit">Set role</button>
  </form>;
}

export default function AdminUsers() {
  const { user: me, setFlash } = useAuth();
  const [params] = useSearchParams();
  const viewParam = params.get("view");
  const view = ["online", "checks"].includes(viewParam) ? viewParam : "users";
  const [rows, setRows] = useState(null);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState(() => params.get("filter") || "all");
  const [deactivationTarget, setDeactivationTarget] = useState(null);
  const [suspensionType, setSuspensionType] = useState("3_days");
  const [suspensionBusy, setSuspensionBusy] = useState(false);
  const load = useCallback(() => { api("/api/admin/users").then((data) => setRows(data.rows)).catch(() => {}); }, []);
  useEffect(() => { document.title = "Users | NEMSU"; load(); }, [load]);

  const visibleRows = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return (rows || []).filter((user) => {
      const matchesSearch = !query || [user.name, user.email, user.student_id, user.id, user.department, user.role]
        .some((value) => String(value || "").toLocaleLowerCase().includes(query));
      const matchesFilter = filter === "all"
        || (filter === "pending" && user.approval_status === "Pending")
        || (filter === "rejected" && user.approval_status === "Rejected")
        || (filter === "deleted" && Boolean(user.deleted_at))
        || (filter === "active" && user.is_active && !user.deleted_at)
        || (filter === "student" && (user.role === "student" || user.registration_type === "student"))
        || (filter === "instructor" && (user.role === "instructor" || user.registration_type === "instructor"));
      return matchesSearch && matchesFilter;
    }).sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }));
  }, [rows, search, filter]);

  async function updateActive(user, active, selectedSuspensionType) {
    setSuspensionBusy(true);
    try {
      const result = await api(`/api/admin/users/${user.id}/active`, {
        method: "POST",
        json: { active, suspension_type: selectedSuspensionType },
      });
      setFlash({ text: result.message, kind: "info" });
      setDeactivationTarget(null);
      load();
    } catch (err) {
      setFlash({ text: err.message, kind: "error" });
    } finally {
      setSuspensionBusy(false);
    }
  }

  function toggle(user) {
    if (user.is_active) {
      setSuspensionType("3_days");
      setDeactivationTarget(user);
      return;
    }
    updateActive(user, true);
  }

  async function confirmDeactivation(event) {
    event.preventDefault();
    if (!deactivationTarget) return;
    await updateActive(deactivationTarget, false, suspensionType);
  }

  async function softDelete(user) {
    const label = user.approval_status === "Rejected" ? "rejected account" : "account";
    if (!window.confirm(`Disable this ${label} for ${user.name}? It will be permanently deleted after 7 days.`)) return;
    try {
      const result = await api(`/api/admin/users/${user.id}`, { method: "DELETE" });
      setFlash({ text: result.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    load();
  }

  if (view === "checks") return <div className="page admin-users-page">
    <nav className="admin-view-switch" aria-label="User management views">
      <Link to="/admin/users?view=users">All users</Link>
      <Link to="/admin/users?view=online">Online users</Link>
      <Link to="/admin/users?view=checks" className="selected" aria-current="page">Account checks</Link>
    </nav>
    <AdminAccounts embedded />
  </div>;

  if (view === "users" && !rows) return <Loading label="Loading users..." wide={1300} />;
  return <div className="page admin-users-page">
    <h2 className="page-title">Users</h2>
    <p className="page-intro">Manage accounts and check student and instructor presence.</p>
    <nav className="admin-view-switch" aria-label="User management views">
      <Link to="/admin/users?view=users" className={view === "users" ? "selected" : ""}>All users</Link>
      <Link to="/admin/users?view=online" className={view === "online" ? "selected" : ""}>Online users</Link>
      <Link to="/admin/users?view=checks" className={view === "checks" ? "selected" : ""}>Account checks</Link>
    </nav>
    {view === "online" ? <AdminOnlineUsers embedded /> : <>
    <p className="admin-section-note">Users are sorted A-Z. Deactivate accounts for 3 days, 15 days, 1 month, or permanently ban them. Deleted accounts are removed after seven days.</p>
    <div className="admin-users-controls">
      <SearchBox value={search} onChange={setSearch} shown={visibleRows.length}
        total={search || filter !== "all" ? visibleRows.length : rows.length} countLabel="user"
        placeholder="Search name, email, student ID, or account ID..." />
      <label className="admin-filter-label">Filter
        <select value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="all">All users</option><option value="student">Students</option>
          <option value="instructor">Instructors</option><option value="pending">Pending approval</option>
          <option value="rejected">Rejected registrations</option>
          <option value="active">Active</option><option value="deleted">Deleted</option>
        </select>
      </label>
    </div>
    <section className="admin-user-card-list" aria-label="User accounts">
      {visibleRows.map((user) => <article className="admin-user-card" key={user.id}>
        <div className="admin-user-card-head">
          <div><h3>{user.name}</h3><a href={`mailto:${user.email}`}>{user.email}</a></div>
          <div className="admin-user-card-badges">
            <span className={'badge ' + (user.approval_status === 'Approved' ? 's-available' : user.approval_status === 'Rejected' || user.deleted_at ? 's-rejected' : 's-pending')}>{user.approval_status || 'Approved'}</span>
            <span className={'badge ' + (user.deleted_at || !user.is_active ? 's-rejected' : 's-available')}>
              {user.deleted_at ? 'Deleted' : user.is_active ? 'Active' : user.suspension_type === 'banned' ? 'Banned' : user.suspension_until ? 'Suspended' : 'Deactivated'}
            </span>
          </div>
        </div>
        {(user.deleted_at || (!user.is_active && user.suspension_until)) && <div className={'admin-user-status-detail' + (user.deleted_at ? ' is-deleted' : ' is-suspended')}>
          <strong>{user.deleted_at ? 'Scheduled for permanent deletion' : 'Suspension ends'}</strong>
          <span>{formatAccountDate(user.deleted_at ? user.purge_after : user.suspension_until)}</span>
          {user.deleted_at && <span className="admin-user-status-countdown">{deletionCountdownLabel(user.purge_after)}</span>}
        </div>}
        <div className="admin-user-card-meta">
          <span><b>Role</b>{user.role || 'Not chosen'}</span>
          <span><b>ID / Department</b>{user.student_id || '-'}{user.department ? ` / ${user.department}` : ''}</span>
          <span><b>Created</b>{user.created_at}</span>
        </div>
        <div className="admin-user-card-documents">
          <b>Verification files</b>
          <div className="admin-user-document-links">
            {user.has_verification_document && <a href={`${API_BASE}/api/admin/users/${user.id}/verification-document`} target="_blank" rel="noreferrer">View {user.verification_document_kind === 'cor' ? 'COR' : 'school ID front'}</a>}
            {user.has_cor_document && <a href={`${API_BASE}/api/admin/users/${user.id}/verification-document/cor`} target="_blank" rel="noreferrer">View COR</a>}
            {user.has_id_back_document && <a href={`${API_BASE}/api/admin/users/${user.id}/verification-document/id-back`} target="_blank" rel="noreferrer">View ID back</a>}
            {!user.has_verification_document && !user.has_cor_document && !user.has_id_back_document && <span>None uploaded</span>}
          </div>
          {user.verification_ai_note && <details className="admin-user-review"><summary>View AI review</summary><small className="registration-review-note">{user.verification_ai_note}</small></details>}
          {/* Private selfie links intentionally disabled; retained for possible policy changes:
          {user.has_face_image && <div className="admin-user-review">
            <b>Face scan: {user.face_review_status || "Pending"}</b>
            <div className="admin-user-document-links"><a href={`${API_BASE}/api/admin/users/${user.id}/face-image`} target="_blank" rel="noreferrer">View selfie</a></div>
          </div>}
          */}
        </div>
        <div className="admin-user-actions">
          {user.deleted_at ? <small className="muted">Account is archived and cannot sign in.</small> : !['admin', 'super_admin'].includes(user.role) && user.id !== me.id && <>
            {user.approval_status === 'Pending' ? <span className="muted">Pending account review</span> : <>
              {user.approval_status === 'Approved' && <RoleForm user={user} onChanged={load} />}
              <button className={'btn small' + (user.is_active ? ' danger' : '')} type="button" onClick={() => toggle(user)}>{user.is_active ? 'Deactivate' : 'Activate'}</button>
            </>}
            <button className="btn small danger" type="button" onClick={() => softDelete(user)}>{user.approval_status === 'Rejected' ? 'Delete rejected account' : 'Delete account'}</button>
          </>}
        </div>
      </article>)}
      {visibleRows.length === 0 && <div className="admin-users-empty">No users match this search and filter.</div>}
    </section>
    {deactivationTarget && <div className="system-modal-backdrop" onMouseDown={(event) => {
      if (event.target === event.currentTarget && !suspensionBusy) setDeactivationTarget(null);
    }}>
      <section className="system-modal" role="dialog" aria-modal="true" aria-labelledby="deactivate-user-title">
        <h3 id="deactivate-user-title">Deactivate {deactivationTarget.name}?</h3>
        <p className="muted">They will be blocked from signing in and shown the suspension end date. A permanent ban remains until you reactivate the account.</p>
        <form className="system-admin-form" onSubmit={confirmDeactivation}>
          <label>Duration
            <select value={suspensionType} onChange={(event) => setSuspensionType(event.target.value)}>
              {SUSPENSION_CHOICES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <div className="system-modal-actions">
            <button className="btn ghost" type="button" disabled={suspensionBusy} onClick={() => setDeactivationTarget(null)}>Cancel</button>
            <button className="btn danger" type="submit" disabled={suspensionBusy}>
              {suspensionBusy ? "Saving..." : suspensionType === "banned" ? "Ban permanently" : "Deactivate account"}
            </button>
          </div>
        </form>
      </section>
    </div>}
    </>}
  </div>;
}
