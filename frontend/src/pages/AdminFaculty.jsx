import { useCallback, useEffect, useState } from "react";
import { api, padId, slug } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Loading } from "../components/Ui.jsx";

export default function AdminFaculty() {
  const { setFlash } = useAuth();
  const [rows, setRows] = useState(null);
  const load = useCallback(() => { api("/api/admin/faculty").then((d) => setRows(d.rows)).catch(() => {}); }, []);
  useEffect(() => { document.title = "Faculty Reports | NEMSU"; load(); }, [load]);

  async function review(id, decision) {
    try {
      const r = await api(`/api/admin/faculty/${id}/review`, { method: "POST", json: { decision } });
      setFlash({ text: r.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    load();
  }

  async function markAvailable(id) {
    try {
      const r = await api(`/api/admin/faculty/${id}/available`, { method: "POST" });
      setFlash({ text: r.message, kind: "info" });
    } catch (err) { setFlash({ text: err.message, kind: "error" }); }
    load();
  }

  if (!rows) return <Loading label="Loading faculty reports..." wide={1300} />;
  return (
    <div className="page faculty-reports-page">
      <h2 className="page-title">Faculty Reports</h2>
      <p className="page-intro">Review faculty absence reports before they affect availability shown by NEMSAI.</p>
      {rows.length ? (
        <div className="table-wrap faculty-reports-wrap"><table className="data-table faculty-reports-table">
          <thead><tr><th>Faculty</th><th>Reason</th><th>Absent</th><th>Return</th><th>Submitted</th><th>Review</th><th>Availability</th><th>Actions</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td data-label="Faculty"><strong>{r.instructor}</strong><small className="faculty-report-id">#{padId(r.id)}</small><small>{r.instructor_email}</small></td>
                <td className="desc" data-label="Reason">{r.reason}</td>
                <td data-label="Absent">{r.start_date}</td><td data-label="Return">{r.expected_return}</td><td data-label="Submitted">{r.submitted_at}</td>
                <td data-label="Review"><span className={"badge s-" + slug(r.review_status || "Approved")}>{r.review_status || "Approved"}</span>
                  {r.reviewed_at && <small className="muted">{r.reviewed_at}</small>}
                  {r.review_note && <small>{r.review_note}</small>}
                  <small className="faculty-report-reviewer">Handled by: {r.reviewed_by || "-"}</small></td>
                <td data-label="Availability"><span className={"badge s-" + slug(r.status)}>{r.status}</span></td>
                <td data-label="Actions"><div className="faculty-report-actions"><a href={`/api/pdf/faculty/${r.id}`} target="_blank" rel="noopener noreferrer">PDF</a>
                {r.review_status === "Pending" ? <div className="inline">
                  <button className="btn small" type="button" onClick={() => review(r.id, "Approved")}>Approve</button>
                  <button className="btn small danger" type="button" onClick={() => review(r.id, "Rejected")}>Reject</button>
                </div> : r.review_status === "Approved" && r.status === "Absent" &&
                  <button className="btn small" type="button" onClick={() => markAvailable(r.id)}>Mark available</button>}</div></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : <p className="empty">No faculty reports yet.</p>}
    </div>
  );
}
