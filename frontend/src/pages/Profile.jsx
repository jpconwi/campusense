import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import RegistrationHelp from "../components/RegistrationHelp.jsx";
import FaceScanner from "../components/FaceScanner.jsx";

function formatProfileDate(value) {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

export default function Profile() {
  const { user } = useAuth();
  const [faceLoginEnabled, setFaceLoginEnabled] = useState(false);
  const [faceStatusLoading, setFaceStatusLoading] = useState(true);
  const [faceConsent, setFaceConsent] = useState(false);
  const [faceFiles, setFaceFiles] = useState(null);
  const [faceScanKey, setFaceScanKey] = useState(0);
  const [editingFace, setEditingFace] = useState(false);
  const [faceBusy, setFaceBusy] = useState(false);
  const [faceError, setFaceError] = useState("");
  const [faceMessage, setFaceMessage] = useState("");

  useEffect(() => { document.title = "Profile | NEMSU"; }, []);

  useEffect(() => {
    let active = true;
    if (!user || !["student", "instructor"].includes(user.role)) {
      setFaceStatusLoading(false);
      return () => { active = false; };
    }
    api("/api/auth/face-login/profile")
      .then((data) => { if (active) setFaceLoginEnabled(data.enabled); })
      .catch((error) => { if (active) setFaceError(error.message || "Could not load face sign-in settings."); })
      .finally(() => { if (active) setFaceStatusLoading(false); });
    return () => { active = false; };
  }, [user]);

  async function enableFaceLogin() {
    if (!faceConsent || !faceFiles?.front || faceBusy) return;
    setFaceBusy(true);
    setFaceError("");
    setFaceMessage("");
    const form = new FormData();
    form.append("face_photo", faceFiles.front);
    form.append("consent", "true");
    try {
      const result = await api("/api/auth/face-login/profile/enroll", { method: "POST", form });
      setFaceLoginEnabled(true);
      setFaceFiles(null);
      setFaceConsent(false);
      setEditingFace(false);
      setFaceScanKey((key) => key + 1);
      setFaceMessage(result.warning || "Face sign-in is enabled.");
    } catch (error) {
      setFaceError(error.message || "Could not enable face sign-in.");
    } finally { setFaceBusy(false); }
  }

  async function disableFaceLogin() {
    if (faceBusy) return;
    setFaceBusy(true);
    setFaceError("");
    setFaceMessage("");
    try {
      const result = await api("/api/auth/face-login/profile", { method: "DELETE" });
      setFaceLoginEnabled(false);
      setFaceFiles(null);
      setFaceConsent(false);
      setEditingFace(false);
      setFaceScanKey((key) => key + 1);
      setFaceMessage(result.warning || "Face sign-in is disabled. You can continue using Google sign-in.");
    } catch (error) { setFaceError(error.message || "Could not disable face sign-in."); }
    finally { setFaceBusy(false); }
  }

  function handleFaceToggle(enabled) {
    setFaceError("");
    setFaceMessage("");
    if (enabled) {
      setFaceConsent(false);
      setFaceFiles(null);
      setFaceScanKey((key) => key + 1);
      setEditingFace(true);
      return;
    }
    if (faceLoginEnabled && !editingFace) {
      void disableFaceLogin();
      return;
    }
    setEditingFace(false);
    setFaceConsent(false);
    setFaceFiles(null);
    setFaceScanKey((key) => key + 1);
  }

  const initials = (user?.name || "N").trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  const switchChecked = faceLoginEnabled || editingFace;

  return (
    <div className="page profile-page">
      <div className="profile-page-heading">
        <p className="profile-eyebrow">ACCOUNT SETTINGS</p>
        <h2 className="page-title">Your profile</h2>
        <p className="page-intro">Manage your NEMSU account details and sign-in preferences.</p>
      </div>

      <div className="profile-overview-grid">
        <section className="card profile-account-card" aria-labelledby="profile-account-title">
          <div className="profile-identity">
            <span className="profile-avatar" aria-hidden="true">{initials}</span>
            <div><h3 id="profile-account-title">Account details</h3><p>Connected to your NEMSU account</p></div>
          </div>
          <dl className="profile-detail-list">
            <div><dt>Full name</dt><dd>{user.name}</dd></div>
            <div><dt>Email address</dt><dd>{user.email}</dd></div>
            <div><dt>Account type</dt><dd><span className="role-pill">{user.role}</span></dd></div>
            <div><dt>Member since</dt><dd>{formatProfileDate(user.created_at)}</dd></div>
            <div><dt>Last login</dt><dd>{formatProfileDate(user.last_login)}</dd></div>
          </dl>
          <p className="profile-account-note">Need a different account type? Contact an administrator to update your account.</p>
        </section>

        {["student", "instructor"].includes(user.role) && <section className="card profile-face-card" aria-labelledby="profile-face-title">
          <div className="profile-face-heading">
            <div><p className="profile-eyebrow">OPTIONAL SECURITY</p><h3 id="profile-face-title">Face sign-in</h3></div>
            <label className={`profile-switch ${faceStatusLoading || faceBusy ? "is-disabled" : ""}`}>
              <input type="checkbox" role="switch" aria-label="Enable face sign-in" aria-checked={switchChecked}
                checked={switchChecked} disabled={faceStatusLoading || faceBusy}
                onChange={(event) => handleFaceToggle(event.target.checked)} />
              <span className="profile-switch-track" aria-hidden="true"><span /></span>
            </label>
          </div>
          <p className="profile-face-description">Use a face match after Google sign-in as an additional account check. Google sign-in remains available.</p>
          <div className={`profile-face-status ${faceLoginEnabled && !editingFace ? "is-enabled" : ""}`} role="status">
            <span className="profile-status-dot" />
            {faceStatusLoading ? "Checking your settings…" : editingFace ? "Setup in progress" : faceLoginEnabled ? "Face sign-in is on" : "Face sign-in is off"}
          </div>
          {faceLoginEnabled && !editingFace && !faceStatusLoading && <button className="btn small ghost profile-update-face" type="button" disabled={faceBusy} onClick={() => handleFaceToggle(true)}>Update face photo</button>}
          {faceError && <div className="flash error" role="alert">{faceError}</div>}
          {faceMessage && <div className="flash info" role="status">{faceMessage}</div>}

          {editingFace && !faceStatusLoading && <div className="profile-face-setup">
            <p className="profile-setup-title">Set up your face reference</p>
            <p className="page-intro">Give consent, then follow the camera guide to capture your face photo.</p>
            <label className="registration-consent">
              <input type="checkbox" checked={faceConsent} onChange={(event) => setFaceConsent(event.target.checked)} />
              <span>I consent to securely storing this selfie as my face reference for sign-in. If the faces do not match, face sign-in will be denied.</span>
            </label>
            <FaceScanner key={faceScanKey} registrationSession={false} onComplete={setFaceFiles} disabled={faceBusy || !faceConsent} />
            <div className="profile-face-actions">
              <button className="btn" type="button" disabled={faceBusy || !faceConsent || !faceFiles?.front} onClick={enableFaceLogin}>
                {faceBusy ? "Saving…" : faceLoginEnabled ? "Save new face photo" : "Save and enable"}
              </button>
              <button className="btn small ghost" type="button" disabled={faceBusy} onClick={() => handleFaceToggle(false)}>Cancel</button>
            </div>
          </div>}
        </section>}
      </div>

      <section className="card profile-help" aria-labelledby="profile-help-title">
        <div className="profile-help-heading"><div><p className="profile-eyebrow">NEED ASSISTANCE?</p><h3 id="profile-help-title">Help messages</h3></div></div>
        <p className="page-intro">Ask about account access, registration, account deletion, or another issue. An administrator can reply by email.</p>
        <RegistrationHelp defaultName={user.name} defaultEmail={user.email} defaultApplicantType={user.role} />
      </section>
    </div>
  );
}
