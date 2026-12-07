import { useEffect, useState } from "react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import RegistrationHelp from "../components/RegistrationHelp.jsx";
import FaceScanner from "../components/FaceScanner.jsx";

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
      .then((data) => {
        if (active) setFaceLoginEnabled(data.enabled);
      })
      .catch((error) => {
        if (active) setFaceError(error.message || "Could not load face sign-in settings.");
      })
      .finally(() => {
        if (active) setFaceStatusLoading(false);
      });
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
    } finally {
      setFaceBusy(false);
    }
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
    } catch (error) {
      setFaceError(error.message || "Could not disable face sign-in.");
    } finally {
      setFaceBusy(false);
    }
  }

  return (
    <div className="page">
      <h2 className="page-title">Profile</h2>
      <p className="page-intro">Your details come from your NEMSU Google account.</p>
      <div className="card">
        <dl className="profile">
          <dt>Name</dt><dd>{user.name}</dd>
          <dt>Email</dt><dd>{user.email}</dd>
          <dt>Account type</dt><dd><span className="role-pill">{user.role}</span></dd>
          <dt>Member since</dt><dd>{user.created_at}</dd>
          <dt>Last login</dt><dd>{user.last_login}</dd>
        </dl>
        <p className="page-intro" style={{ margin: "14px 0 0" }}>Need a different account type? Ask an administrator to change it.</p>
      </div>
      {["student", "instructor"].includes(user.role) && <section className="card">
        <h3>Face sign-in</h3>
        <p className="page-intro">Optional: after Google sign-in, your selfie can be compared with the face photo you enroll here. You can disable this at any time and use Google sign-in alone.</p>
        {faceError && <div className="flash error" role="alert">{faceError}</div>}
        {faceMessage && <div className="flash info" role="status">{faceMessage}</div>}
        {faceStatusLoading ? <p className="page-intro" role="status">Loading face sign-in settings…</p>
          : faceLoginEnabled && !editingFace ? (
            <>
              <p className="page-intro">Face sign-in is enabled.</p>
              <button className="btn small ghost" type="button" disabled={faceBusy} onClick={() => {
                setFaceConsent(false);
                setEditingFace(true);
                setFaceError("");
                setFaceMessage("");
              }}>
                Update face photo
              </button>{" "}
              <button className="btn small ghost" type="button" disabled={faceBusy} onClick={disableFaceLogin}>
                {faceBusy ? "Updating…" : "Disable face sign-in"}
              </button>
            </>
          ) : (
            <>
              <label className="registration-consent">
                <input type="checkbox" checked={faceConsent} onChange={(event) => setFaceConsent(event.target.checked)} />
                <span>I consent to securely storing this selfie as my face reference for sign-in. If the faces do not match, face sign-in will be denied.</span>
              </label>
              <FaceScanner key={faceScanKey} registrationSession={false} onComplete={setFaceFiles}
                disabled={faceBusy || !faceConsent} />
              <button className="btn" type="button" disabled={faceBusy || !faceConsent || !faceFiles?.front}
                onClick={enableFaceLogin}>
                {faceBusy ? "Saving…" : faceLoginEnabled ? "Save new face photo" : "Enable face sign-in"}
              </button>
              {faceLoginEnabled && <button className="btn small ghost" type="button" disabled={faceBusy}
                onClick={() => {
                  setEditingFace(false);
                  setFaceConsent(false);
                  setFaceFiles(null);
                  setFaceScanKey((key) => key + 1);
                }}>
                Cancel
              </button>}
            </>
          )}
      </section>}
      <section className="card profile-help">
        <h3>Help messages</h3>
        <p className="page-intro">Ask about account access, registration, account deletion, or another issue. An admin can reply to your email.</p>
        <RegistrationHelp defaultName={user.name} defaultEmail={user.email} defaultApplicantType={user.role} />
      </section>
    </div>
  );
}
