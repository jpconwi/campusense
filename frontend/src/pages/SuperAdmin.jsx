import { useCallback, useEffect, useState } from "react";
import { api, downloadApi } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Loading } from "../components/Ui.jsx";

export default function SuperAdmin() {
  const { setFlash } = useAuth();
  const [data, setData] = useState(null);
  const [admins, setAdmins] = useState([]);
  const [adminName, setAdminName] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [showAdminForm, setShowAdminForm] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [checkingHealth, setCheckingHealth] = useState(false);
  const [serviceHealth, setServiceHealth] = useState(null);
  const [checkingServices, setCheckingServices] = useState(false);
  const [exportEstimate, setExportEstimate] = useState(null);
  const [estimatingExport, setEstimatingExport] = useState(false);
  const [downloadingExport, setDownloadingExport] = useState(false);
  const [activitySearch, setActivitySearch] = useState("");
  const [showAllActivity, setShowAllActivity] = useState(false);
  const load = useCallback(async () => {
    setLoadError("");
    try {
      const [system, people] = await Promise.all([api("/api/admin/system"), api("/api/admin/system/admins")]);
      setData(system);
      setAdmins(Array.isArray(people.rows) ? people.rows : []);
    } catch (error) {
      setLoadError(error.message || "Could not load system control.");
      throw error;
    }
  }, []);
  useEffect(() => { document.title = "System Control | NEMSU"; load().catch(() => {}); }, [load]);
  useEffect(() => {
    const timer = window.setInterval(() => load().catch(() => {}), 60_000);
    return () => window.clearInterval(timer);
  }, [load]);

  async function createAdmin(event) {
    event.preventDefault();
    try {
      const result = await api("/api/admin/system/admins", { method: "POST", json: { name: adminName, email: adminEmail, password: adminPassword } });
      setFlash({ text: result.message, kind: "info" });
      setAdminName(""); setAdminEmail(""); setAdminPassword(""); setShowAdminForm(false); await load();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }

  async function deleteAdmin(person) {
    if (!window.confirm(`Disable the report-manager account for ${person.email}?`)) return;
    try {
      const result = await api(`/api/admin/system/admins/${person.id}`, { method: "DELETE" });
      setFlash({ text: result.message, kind: "info" }); await load();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }

  async function setProvider(provider, enabled) {
    try {
      const result = await api(`/api/admin/system/ai-provider/${provider.provider}`, {
        method: "POST", json: { enabled },
      });
      setFlash({ text: result.message, kind: "info" }); await load();
    } catch (error) { setFlash({ text: error.message, kind: "error" }); }
  }

  async function checkAllProviderHealth() {
    const providers = (data?.ai_providers || []).filter((provider) => provider.has_credentials);
    if (!providers.length) {
      setFlash({ text: "No AI providers have credentials configured to check.", kind: "error" });
      return;
    }
    setCheckingHealth(true);
    let healthy = 0;
    const failures = [];
    try {
      for (const provider of providers) {
        try {
          const result = await api(`/api/admin/system/ai-provider/${provider.provider}/health`, { method: "POST" });
          if (result.success) healthy += 1;
          else failures.push(`${provider.name}: ${String(result.health || "check failed").replaceAll("_", " ")}`);
        } catch (error) { failures.push(`${provider.name}: ${error.message || "check failed"}`); }
      }
      try { await load(); }
      catch (error) {
        setFlash({ text: error.message || "Health checks completed, but the provider results could not be refreshed.", kind: "error" });
        return;
      }
      setFlash({ text: `Health checks finished: ${healthy} of ${providers.length} checks passed.${failures.length ? ` ${failures.join("; ")}` : " See provider cards for details."}`,
        kind: healthy === providers.length ? "info" : "error" });
    } finally { setCheckingHealth(false); }
  }

  async function checkConnectedServices() {
    setCheckingServices(true);
    try {
      const result = await api("/api/admin/system/integrations/health", { method: "POST" });
      setServiceHealth(result.services || []);
    } catch (error) {
      setFlash({ text: error.message || "Could not check connected services.", kind: "error" });
    } finally { setCheckingServices(false); }
  }

  async function estimateDataExport() {
    setEstimatingExport(true);
    setExportEstimate(null);
    try {
      const estimate = await api("/api/admin/system/export/estimate", { method: "POST" });
      setExportEstimate(estimate);
    } catch (error) { setFlash({ text: error.message || "Could not estimate the export size.", kind: "error" }); }
    finally { setEstimatingExport(false); }
  }

  async function downloadDataExport() {
    setDownloadingExport(true);
    try {
      const actualBytes = await downloadApi("/api/admin/system/export");
      setFlash({ text: `Export downloaded (${formatBytes(actualBytes)}). Copy nemsai-full-data-export.zip to your USB or SD card.`, kind: "info" });
    } catch (error) { setFlash({ text: error.message || "Could not create the data export.", kind: "error" }); }
    finally { setDownloadingExport(false); }
  }

  if (!data && loadError) return <div className="page"><h2 className="page-title">System Control</h2><p role="alert" className="error">{loadError}</p><button className="btn" type="button" onClick={() => load().catch(() => {})}>Try again</button></div>;
  if (!data) return <Loading label="Loading system control..." wide={1200} />;
  const formatBytes = (bytes) => {
    if (bytes == null) return "Unavailable";
    if (bytes === 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    const unit = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
    return `${(bytes / (1024 ** unit)).toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
  };
  const storage = data.storage || {};
  const capacityCard = (title, used, limit, available, note) => {
    const hasCapacity = available && Number.isFinite(used) && Number.isFinite(limit) && limit > 0;
    const exactPercent = hasCapacity ? Math.min(100, Math.max(0, used * 100 / limit)) : 0;
    const ringPercent = exactPercent > 0 && exactPercent < 1 ? 1 : exactPercent;
    const percent = Math.round(exactPercent);
    const state = !hasCapacity ? "unknown" : percent >= 100 ? "full" : percent >= 80 ? "near" : "ok";
    const color = { full: "#dc2626", near: "#f28c28", ok: "#16a34a", unknown: "#aab2bd" }[state];
    const circumference = 2 * Math.PI * 45;
    return <article className="capacity-card" key={title}>
      <strong>{title}</strong>
      <div className={`capacity-ring ${state}`} role="img"
        aria-label={hasCapacity
          ? `${title}: ${formatBytes(used)} used of ${formatBytes(limit)}`
          : `${title}: capacity unavailable`}>
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle className="capacity-ring-track" cx="50" cy="50" r="45" />
          <circle className="capacity-ring-value" cx="50" cy="50" r="45"
            style={{ stroke: color, strokeLinecap: exactPercent < 1 ? "butt" : "round",
              strokeDasharray: `${circumference * ringPercent / 100} ${circumference}` }} />
        </svg>
        {hasCapacity
          ? <span className="capacity-ring-ratio"><b>{formatBytes(used)}</b><small>/ {formatBytes(limit)}</small></span>
          : <span>—</span>}
      </div>
      {!hasCapacity && <b>{available && Number.isFinite(used)
        ? `${formatBytes(used)} used; capacity limit unavailable`
        : "Usage unavailable"}</b>}
      <small>{note || (state === "unknown" ? "Capacity limit is not configured." : state === "full" ? "Full" : state === "near" ? "Almost full" : "Available")}</small>
    </article>;
  };
  const providerStatus = (provider) => {
    if (!provider.enabled) return ["Disabled", "off"];
    if (!provider.configured) return [provider.has_credentials ? "Disabled" : "Not configured", "muted"];
    const labels = { payment_required: "Payment / credits required", rate_limited: "Rate limited",
      invalid_credentials: "Credentials rejected", temporary_outage: "Temporary outage",
      model_unavailable: "Model unavailable", request_failed: "Request failed" };
    if (provider.health && provider.health !== "healthy" && provider.health !== "not_checked") {
      const issue = labels[provider.health] || "Request failed";
      return [provider.cooling_down ? `${issue} · cooling down` : issue, "issue"];
    }
    return provider.health === "healthy" ? ["Last request succeeded", "healthy"] : ["Configured · not checked yet", "muted"];
  };
  const allActivity = Array.isArray(data.activity) ? data.activity : [];
  const normalizedActivitySearch = activitySearch.trim().toLowerCase();
  const filteredActivity = allActivity.filter((entry) => !normalizedActivitySearch || [
    entry.created_at, entry.actor_email, entry.action, entry.target_email, entry.details,
  ].some((value) => String(value || "").toLowerCase().includes(normalizedActivitySearch)));
  const visibleActivity = showAllActivity ? filteredActivity : filteredActivity.slice(0, 10);
  return <div className="page">
    <h2 className="page-title">System Control</h2>
    <p className="page-intro">Manage privileged access, review system activity, and monitor campus-wide services.</p>

    <section className="record-card-list" aria-label="Campus-wide account totals">
      {data.role_counts.map(([role, count]) => <article className="record-card" key={role}>
        <strong>{role.replaceAll("_", " ")}</strong><h3>{count}</h3>
      </article>)}
    </section>
    {/* <h3>Campus-wide records</h3>
    <section className="record-card-list" aria-label="Campus-wide record totals">
      {data.record_counts.map(([label, count]) => <article className="record-card" key={label}>
        <strong>{label}</strong><h3>{count}</h3>
      </article>)}
    </section> */}

    <h3>Administrator accounts and roles</h3>
    
    <button className="btn" type="button" onClick={() => setShowAdminForm(true)}>Create admin account</button>
    <div className="table-wrap"><table className="data-table">
      <thead><tr><th>Name</th><th>Email</th><th>Department</th><th>Role</th><th>Admin account</th></tr></thead>
      <tbody>{admins.map((person) => <tr key={person.id}>
        <td>{person.name}</td><td>{person.email}</td><td>{person.department || "—"}</td>
        <td>{(person.role || "").replaceAll("_", " ")}</td>
        <td>{person.deleted_at || !person.is_active ? <span className="muted">Disabled</span> : person.role === "super_admin" || person.is_allowlisted_admin
          ? <span className="muted">Protected</span> : person.role === "admin"
          ? <button className="btn small danger" type="button" onClick={() => deleteAdmin(person)}>Delete admin</button>
          : <span className="muted">Configured account</span>}</td>
      </tr>)}</tbody>
    </table></div>

    <h3>Storage</h3>
    <p className="muted">Cloudinary and Neon capacity refresh with system data. Green means available, orange means at least 80% used, and red means full.</p>
    <section className="capacity-grid" aria-label="Cloud storage capacity">
      {capacityCard("Cloudinary", storage.cloudinary_usage?.used_bytes, storage.cloudinary_usage?.limit_bytes,
        storage.cloudinary_usage?.status === "available", storage.cloudinary_usage?.status === "not_configured"
          ? "Cloudinary is not configured." : storage.cloudinary_usage?.status === "unavailable"
            ? "Could not read Cloudinary usage." : !storage.cloudinary_usage?.limit_bytes
              ? "Set CLOUDINARY_STORAGE_LIMIT_BYTES if your plan limit is not returned." : null)}
      {capacityCard("Neon database", storage.is_neon ? storage.database_bytes : null,
        storage.neon_storage_limit_bytes, storage.is_neon && storage.database_bytes != null,
        !storage.is_neon ? "This deployment is not connected to Neon." : !storage.neon_storage_limit_bytes
          ? "Set NEON_STORAGE_LIMIT_BYTES to show capacity status." : null)}
    </section>
    <section className="record-card-list" aria-label="Application usage totals">
      <article className="record-card">
        <strong>Generated reports</strong><h3>{storage.submitted_report_count ?? "Unavailable"}</h3>
        <small className="muted">Submitted reports and concerns</small>
      </article>
      <article className="record-card">
        <strong>Total users</strong><h3>{storage.total_users ?? "Unavailable"}</h3>
      </article>
    </section>
    {/*
    <section className="card" aria-label="Server disk capacity">
      <strong>Server disk usage</strong><p>{formatBytes(storage.disk_used_bytes)} used of {formatBytes(storage.disk_total_bytes)} ({diskPercent}%)</p>
      <progress max="100" value={diskPercent} style={{ width: "100%" }} aria-label={`Server disk ${diskPercent}% used`} />
      {storage.cloud_storage_note && <p className="muted">{storage.cloud_storage_note}</p>}
    </section>
    */}

    <section className="card system-export-card" aria-labelledby="system-export-title">
      <div className="ai-integrations-heading"><h3 id="system-export-title">Transfer data to USB or SD card</h3>
        <button className="btn small ghost" type="button" disabled={estimatingExport || downloadingExport}
          onClick={estimateDataExport}>{estimatingExport ? "Estimating…" : "Estimate file size"}</button>
      </div>
      <p className="muted">Create a ZIP containing database records (including concerns, feedback, reports, analysis, and users) and stored files. The browser cannot write directly to removable media: download the archive, then copy it to your USB drive or SD card.</p>
      {exportEstimate && <div className="system-export-estimate" aria-live="polite">
        <strong>Estimated space needed: {formatBytes(exportEstimate.estimated_bytes)}</strong>
        <span>Database: {formatBytes(exportEstimate.database_bytes)} · Uploaded files: {formatBytes(exportEstimate.local_upload_bytes)} · Generated reports: {formatBytes(exportEstimate.generated_report_bytes)} · Remote attachments: {formatBytes(exportEstimate.remote_attachment_bytes)}</span>
        <small>{exportEstimate.estimate_complete
          ? "Estimate includes all attachments and adds room for the ZIP metadata and data formatting."
          : `${exportEstimate.unknown_remote_files} remote file size(s) could not be checked. The estimate may be low; the export will stop if it cannot retrieve every file.`}</small>
      </div>}
      <div className="system-export-actions">
        <button className="btn" type="button" disabled={!exportEstimate || downloadingExport || estimatingExport}
          onClick={downloadDataExport}>{downloadingExport ? "Preparing full archive…" : "Download full data archive"}</button>
        {exportEstimate && <span className="muted">ZIP archive · Sensitive user and administrative data · Super admin only</span>}
      </div>
    </section>

    <div className="ai-integrations-heading"><h3>Connected services</h3>
      <button className="btn small ghost" type="button" disabled={checkingServices}
        title="Runs read-only connection checks. No email is sent and no audio is transcribed."
        onClick={checkConnectedServices}>{checkingServices ? "Checking services…" : "Check service health"}</button>
    </div>
    <p className="muted">Checks Neon/PostgreSQL, Groq speech-to-text, Cloudinary storage, Brevo email, Google sign-in, and the optional Gmail fallback. Speech-to-text health checks only verify the Groq key and configured model; they do not send audio or use transcription quota. Email checks do not send messages. Google OAuth client credentials are verified during sign-in.</p>
    {serviceHealth ? <section className="system-health-grid" aria-live="polite" aria-label="Connected service health">
      {serviceHealth.map((service) => <article className="system-health-card" key={service.name}>
        <div><strong>{service.name}</strong><span className={`system-health-status ${service.status}`}>{service.status.replaceAll("_", " ")}</span></div>
        <p>{service.message}</p>
        {service.latency_ms != null && <small>{service.latency_ms} ms</small>}
        {service.checked_at && <small>Checked {new Date(service.checked_at).toLocaleString()}</small>}
      </article>)}
    </section> : <p className="system-health-empty">Select <strong>Check service health</strong> to test configured services.</p>}

    <div className="ai-integrations-heading"><h3>AI integrations</h3>
      <button className="btn small" type="button" disabled={checkingHealth}
        title="Sends small requests to configured providers and may count toward their quotas."
        onClick={checkAllProviderHealth}>{checkingHealth ? "Checking providers…" : "Check health"}</button>
    </div>
    <p className="muted">Health reflects real model requests handled by this server process and refreshes once a minute. Check health sends a small request to each configured provider in sequence; it tries another model if one is unavailable and selects the first model that responds for subsequent requests in this process. This selection resets when the server restarts. Requests may count toward provider quotas; exact spend and balances are not available here.</p>
    <section className="ai-last-used" aria-live="polite">
      <div><strong>Last model used by NEMSAI</strong>
        {data.ai_last_use
          ? <><b>{data.ai_last_use.provider_name} · {data.ai_last_use.model}</b>
              <span>{data.ai_last_use.mode === "photo" ? "Photo analysis" : "Chat response"} · {new Date(data.ai_last_use.used_at).toLocaleString()}</span></>
          : <span>No successful AI response has been recorded by this server process since it started.</span>}
      </div>
    </section>
    <div className="ai-provider-list">{data.ai_providers.map((provider) => {
      const [label, stateClass] = providerStatus(provider);
      const billingText = provider.billing_signal === "payment_or_credits_required"
        ? "The provider reported that payment or credits are required."
        : provider.billing_signal === "rate_or_quota_limit"
          ? "The provider reported a rate or quota limit."
          : provider.checks ? "No payment or quota error has been observed in recent requests."
            : "No payment or quota result yet; this provider has not been checked by a request.";
      return <article className="ai-provider-card" key={provider.name}>
        <div className="ai-provider-heading"><strong>{provider.order}. {provider.name}</strong><span className={`ai-provider-state ${stateClass}`}>{label}{provider.last_http_status ? ` · HTTP ${provider.last_http_status}` : ""}</span></div>
        <div className="ai-provider-models"><b>Current model</b><span>{provider.current_model || "No model selected"}</span></div>
        <details className="ai-provider-fallbacks"><summary>Fallback order</summary><span>{provider.models?.join(" → ") || "No models listed"}</span></details>
        {provider.last_model && <p className="ai-provider-last">Last checked model: <strong>{provider.last_model}</strong> · {provider.last_mode || "chat"}
          {provider.last_checked_at && <> · {new Date(provider.last_checked_at).toLocaleString()}</>}</p>}
        <p className="ai-provider-billing">{billingText} <span>Check the provider console for current spend and balance.</span></p>
        <small className="muted">Observed in this server process: {provider.checks || 0} checks · {provider.successes || 0} succeeded · {provider.failures || 0} failed.</small>
        <label className="ai-provider-toggle"><input type="checkbox" checked={provider.enabled} onChange={(event) => setProvider(provider, event.target.checked)} /> Enabled</label>
      </article>;
    })}</div>

    <h3>Privileged activity</h3>
    {allActivity.length ? <>
      <div className="privileged-activity-controls">
        <label htmlFor="privileged-activity-search">Search activity</label>
        <input id="privileged-activity-search" type="search" placeholder="Search administrator, action, account, or details" value={activitySearch}
          onChange={(event) => { setActivitySearch(event.target.value); setShowAllActivity(false); }} />
        <span className="muted" aria-live="polite">{filteredActivity.length} of {allActivity.length} activities</span>
      </div>
      {filteredActivity.length ? <div className="table-wrap"><table className="data-table">
      <thead><tr><th>Time</th><th>Administrator</th><th>Action</th><th>Account</th><th>Details</th></tr></thead>
      <tbody>{visibleActivity.map((entry) => <tr key={entry.id}><td>{entry.created_at}</td><td>{entry.actor_email}</td>
        <td>{entry.action.replaceAll("_", " ")}</td><td>{entry.target_email || "\u2014"}</td><td>{entry.details || "\u2014"}</td></tr>)}</tbody>
      </table></div> : <p className="muted">No activities match “{activitySearch.trim()}”.</p>}
      {filteredActivity.length > 10 && <button className="btn small ghost privileged-activity-more" type="button" onClick={() => setShowAllActivity((current) => !current)}>
        {showAllActivity ? "Show less" : `See more (${filteredActivity.length - 10})`}
      </button>}
    </> : <p className="muted">No privileged changes have been recorded yet.</p>}
    <h3>Reservation reviews</h3>
    <p className="muted">Review status, assigned administrator, and decision notes for the latest submissions.</p>
    {data.review_audit?.length ? <div className="table-wrap"><table className="data-table">
      <thead><tr><th>Type</th><th>Reference</th><th>Submitted</th><th>Requester</th><th>Status</th><th>Handled by</th><th>Reviewed</th><th>Note</th></tr></thead>
      <tbody>{data.review_audit.map((entry) => <tr key={`${entry.kind}-${entry.id}`}>
        <td>{entry.kind}</td><td>#{String(entry.id).padStart(4, "0")}</td><td>{entry.submitted_at || "\u2014"}</td>
        <td>{entry.requester || "\u2014"}</td><td><span className={`badge s-${String(entry.status || "").toLowerCase().replaceAll(" ", "-")}`}>{entry.status || "Pending"}</span></td>
        <td>{entry.handler || <span className="muted">Awaiting review</span>}</td><td>{entry.reviewed_at || "\u2014"}</td><td>{entry.note || "\u2014"}</td>
      </tr>)}</tbody>
    </table></div> : <p className="muted">No reservation requests have been submitted.</p>}
    {showAdminForm && <div className="system-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowAdminForm(false); }}>
      <section className="system-modal" role="dialog" aria-modal="true" aria-labelledby="create-admin-title">
        <h3 id="create-admin-title">Create admin account</h3>
        <p className="muted">Choose a unique password with at least 10 characters. It will be stored as a secure hash.</p>
        <form className="system-admin-form" onSubmit={createAdmin}>
          <label>Full name<input required minLength={2} maxLength={120} autoComplete="name" value={adminName} onChange={(event) => setAdminName(event.target.value)} /></label>
          <label>NEMSU email<input type="email" required maxLength={255} autoComplete="email" placeholder="admin@nemsu.edu.ph" value={adminEmail} onChange={(event) => setAdminEmail(event.target.value)} /></label>
          <label>Admin password<input type="password" required minLength={10} maxLength={200} autoComplete="new-password" value={adminPassword} onChange={(event) => setAdminPassword(event.target.value)} /></label>
          <div className="system-modal-actions"><button className="btn ghost" type="button" onClick={() => setShowAdminForm(false)}>Cancel</button><button className="btn" type="submit">Create account</button></div>
        </form>
      </section>
    </div>}
  </div>;
}
