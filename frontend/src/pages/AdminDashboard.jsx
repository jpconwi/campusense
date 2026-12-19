import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadApi } from "../api.js";
import { Donut, HBars, Trend } from "../components/Charts.jsx";
import { Icon, Loading, PATHS } from "../components/Ui.jsx";
import { useAuth } from "../auth.jsx";

const short = (text, n = 90) => (text && text.length > n ? text.slice(0, n - 1) + "…" : text || "");

export default function AdminDashboard() {
  const { user, setFlash } = useAuth();
  const superAdmin = user?.role === "super_admin";
  const [d, setD] = useState(null);
  const [activity, setActivity] = useState(null);
  const [exportKind, setExportKind] = useState("concerns");
  const [exportPeriod, setExportPeriod] = useState("week");
  const [exportFormat, setExportFormat] = useState("pdf");
  const [downloadingRecords, setDownloadingRecords] = useState(false);
  useEffect(() => { document.title = `${superAdmin ? "Super Admin" : "Admin"} Dashboard | NEMSU`; api("/api/admin/dashboard").then(setD).catch(() => {}); }, [superAdmin]);
  useEffect(() => {
    if (!superAdmin) return undefined;
    let alive = true;
    const load = () => api("/api/admin/user-activity").then((data) => { if (alive) setActivity(data); }).catch(() => {});
    load();
    const timer = window.setInterval(load, 30_000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [superAdmin]);
  if (!d) return <Loading variant="dashboard" label="Loading the dashboard..." />;
  const c = d.charts;
  const stat = (name) => (d.stats.find(([label]) => label === name) || [0, 0])[1];
  const allAttention = [
    [stat("Reports to Finish"), "assigned report needs finishing", "assigned reports need finishing", "/admin/reports?open_only=true", "amber"],
    [stat("Urgent Photo Reports (open)"), "possible hazard", "possible hazards", "/admin/reports?urgent=1", "red"],
    [stat("Pending Concerns"), "concern waiting", "concerns waiting", "/admin/reports?type=concern&status=Pending", "amber", true],
    [stat("Open Reports"), "open report", "open reports", "/admin/reports?type=problem&open_only=true", "amber", true],
    [stat("Pending Accounts"), "account waiting for review", "accounts waiting for review", "/admin/accounts?status=Pending", "amber"],
  ];
  const hasAttention = allAttention.some(([n]) => n > 0);
  const attention = allAttention.filter(([n, , , , , keepVisible]) => n > 0 || keepVisible);

  async function downloadRecords() {
    setDownloadingRecords(true);
    try {
      await downloadApi(`/api/admin/dashboard/records-export?kind=${exportKind}&period=${exportPeriod}&file_format=${exportFormat}`, { method: "GET" });
      const exportName = { concerns: "Concerns", reports: "Reports", all: "Concerns and reports" }[exportKind];
      setFlash({ text: `${exportName} ${exportFormat.toUpperCase()} downloaded.`, kind: "info" });
    } catch (error) {
      setFlash({ text: error.message || "Could not download records.", kind: "error" });
    } finally {
      setDownloadingRecords(false);
    }
  }

  return (
    <div className="page">
      <h2 className="page-title">{superAdmin ? "Super Admin" : "Admin"} Dashboard</h2>
      <p className="page-intro">All numbers below are real counts from the database. Click a card to open the list.</p>

      {hasAttention ? (
        <section className="attention" aria-label="Needs your attention">
          <strong><Icon d={PATHS.alert} size={18} /> Needs your attention</strong>
          <div className="attention-items">
            {attention.map(([n, one, many, to, tone]) => (
              <Link key={to} to={to} className={`attn tone-${tone}`}>
                <b>{n}</b>
                <span className="attn-copy">
                  <span>{n === 1 ? one : many}</span>
                  <span className="attn-open">View queue <span aria-hidden="true">→</span></span>
                </span>
              </Link>
            ))}
          </div>
        </section>
      ) : (
        <section className="attention ok" aria-label="Needs your attention">
          <strong><Icon d={PATHS.check} size={18} /> All clear</strong>
          <span>Nothing is waiting for review right now.</span>
        </section>
      )}

      <div className="stat-grid">
        {(d.stat_cards || []).map(({ label, value, href, tone, icon }) => {
          return (
            <Link className={`stat2 tone-${tone}`} to={href} key={label}>
              <span className="stat-ico"><Icon d={PATHS[icon] || PATHS.dashboard} size={20} /></span>
              <span className="num">{value}</span>
              <span className="lbl">{label}</span>
            </Link>
          );
        })}
      </div>

      <section className="card workload-card" aria-label="Report workload by priority">
        <div className="workload-heading">
          <div><h3>Reports to finish</h3><p className="muted">Open assigned work. Mark a report Resolved when the work is complete.</p></div>
          <Link className="btn small" to="/admin/reports?open_only=true">Open work queue ({d.workload?.open_count || 0})</Link>
        </div>
        <div className="workload-priorities">
          {["Urgent", "High", "Medium", "Low"].map((level) => (
            <Link key={level} to={`/admin/reports?open_only=true&priority=${level}`} className={`workload-priority priority-${level.toLowerCase()}`}>
              <span>{level}</span><strong>{d.workload?.by_priority?.[level] || 0}</strong>
            </Link>
          ))}
          <Link to="/admin/reports?status=Resolved" className="workload-priority priority-completed">
            <span>Completed</span><strong>{d.workload?.completed_count || 0}</strong>
          </Link>
        </div>
      </section>

      <section className="card dashboard-record-export" aria-label="Download reports or concerns">
        <div><h3>Download reports or concerns</h3>
          <p className="muted">Export selected records from a recent time window or download all records.</p></div>
        <div className="dashboard-record-export-controls">
          <label>Records
            <select value={exportKind} onChange={(event) => setExportKind(event.target.value)}>
              <option value="concerns">Concerns</option><option value="reports">Reports</option>
              <option value="all">All concerns and reports</option>
            </select>
          </label>
          <label>Time window
            <select value={exportPeriod} onChange={(event) => setExportPeriod(event.target.value)}>
              <option value="day">Today</option><option value="week">Last 7 days</option><option value="month">Last 30 days</option>
              <option value="all">All time</option>
            </select>
          </label>
          <label>File format
            <select value={exportFormat} onChange={(event) => setExportFormat(event.target.value)}>
              <option value="pdf">PDF</option><option value="xlsx">Excel (.xlsx)</option>
            </select>
          </label>
          <button className="btn" type="button" onClick={downloadRecords} disabled={downloadingRecords}>
            {downloadingRecords ? "Preparing file…" : `Download ${exportFormat === "xlsx" ? "Excel" : "PDF"}`}
          </button>
        </div>
      </section>

      {superAdmin && <section className="card user-activity-card">
        <div className="user-activity-heading">
          <div><h3>User activity</h3></div>
          {activity && <strong>{activity.online_count} online now</strong>}
        </div>
        <Link className="btn small" to="/admin/users?view=online">Open online users</Link>
      </section>}

      {d.urgent_reports && d.urgent_reports.length > 0 && (
        <div className="card urgent-card">
          <h3>Possible hazards waiting for review</h3>
          <p className="muted">Flagged from photos or descriptions. These are NEMSAI suggestions, not confirmed facts. Please check each one.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>ID</th><th>Reporter</th><th>Location</th><th>What NEMSAI saw</th><th>Description</th><th>Submitted</th></tr></thead>
            <tbody>{d.urgent_reports.map((r) => (
              <tr key={r.id}><td>{r.id}</td><td>{r.reporter_name}</td><td>{r.location}</td>
                <td className="desc">{short((r.ai && r.ai.issue_title) || r.urgent_reason || "-")}</td>
                <td className="desc">{short(r.description)}</td><td>{r.created_at}</td></tr>
            ))}</tbody>
          </table></div>
          <p style={{ marginTop: 10 }}><Link to="/admin/reports?urgent=1">Open all possible hazards</Link></p>
        </div>
      )}

      <div className="card chart-card">
        <h3>Submissions in the last {c.trend.days} days</h3>
        <Trend t={c.trend} />
      </div>

      <div className="chart-grid">
        <div className="card chart-card"><h3>Concerns by status</h3><Donut chart={c.concern_status} /></div>
        <div className="card chart-card"><h3>Reports by status</h3><Donut chart={c.report_status} /></div>
        {/* Temporarily disabled: <div className="card chart-card"><h3>Faculty reports</h3><Donut chart={c.faculty_status} /></div> */}
        <div className="card chart-card"><h3>Concerns by type</h3><HBars items={c.concern_types} /></div>
        <div className="card chart-card"><h3>Reports by type</h3><HBars items={c.report_types} /></div>
        <div className="card chart-card"><h3>Top locations (concerns + reports)</h3><HBars items={c.locations} /></div>
      </div>

      <div className="card">
        <h3>Pending concerns</h3>
        {d.recent_concerns.length ? (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>ID</th><th>Name</th><th>Type</th><th>Location</th><th>Room</th><th>Description</th><th>Submitted</th></tr></thead>
              <tbody>{d.recent_concerns.map((r) => (
                <tr key={r.id}><td>{r.id}</td><td>{r.reporter_name}</td><td>{r.concern_type}</td><td>{r.location}</td><td>{r.room || ""}</td><td className="desc">{short(r.description)}</td><td>{r.created_at}</td></tr>
              ))}</tbody>
            </table></div>
            <p style={{ marginTop: 10 }}><Link to="/admin/reports?type=concern&status=Pending">See all pending concerns</Link></p>
          </>
        ) : <p className="empty">No pending concerns.</p>}
      </div>

      <div className="card">
        <h3>Pending reports</h3>
        {d.recent_reports.length ? (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>ID</th><th>Reporter</th><th>Type</th><th>Location</th><th>Description</th><th>Submitted</th></tr></thead>
              <tbody>{d.recent_reports.map((r) => (
                <tr key={r.id}><td>{r.id}</td><td>{r.reporter_name}</td><td>{r.report_type}</td><td>{r.location}</td><td className="desc">{short(r.description)}</td><td>{r.created_at}</td></tr>
              ))}</tbody>
            </table></div>
            <p style={{ marginTop: 10 }}><Link to="/admin/reports?status=Pending">See all pending reports</Link></p>
          </>
        ) : <p className="empty">No pending reports.</p>}
      </div>
    </div>
  );
}
