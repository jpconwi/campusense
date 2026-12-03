import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Header } from "../components/Layout.jsx";
import NotFound from "./NotFound.jsx";
import { Sk } from "../components/Skeletons.jsx";
import { useAuth } from "../auth.jsx";
import { api } from "../api.js";
import FaceScanner from "../components/FaceScanner.jsx";

/** /admin/login/<secret> - email + password. A wrong secret shows the normal 404 page. */
export default function AdminLogin() {
  const { secret } = useParams();
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const [state, setState] = useState("checking");     // checking | ok | missing
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [faceMode, setFaceMode] = useState("");
  const [faceScanKey, setFaceScanKey] = useState(0);
  const [faceConsent, setFaceConsent] = useState(false);

  useEffect(() => {
    document.title = "Admin sign in | NEMSU";
    api(`/api/admin/login/${encodeURIComponent(secret)}`)
      .then(() => setState("ok"))
      .catch(() => setState("missing"));
  }, [secret]);

  if (state === "checking") return (
    <div className="center-wrap" aria-busy="true"><span className="sr-only" role="status">Checking...</span>
      <div className="login-card" aria-hidden="true"><Sk h={96} w={96} r={999} style={{ margin: "0 auto 14px" }} />
        <Sk h={28} w="60%" r={8} style={{ margin: "0 auto 10px" }} /><Sk h={14} w="45%" style={{ margin: "0 auto 26px" }} />
        <Sk h={42} w="100%" r={8} style={{ marginBottom: 14 }} /><Sk h={42} w="100%" r={8} style={{ marginBottom: 18 }} /><Sk h={44} w="100%" r={9} /></div>
    </div>
  );
  if (state === "missing") return <NotFound />;
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = await api(`/api/admin/login/${encodeURIComponent(secret)}`,
        { method: "POST", json: { email, password } });
      if (result.status === "face_verification_required" || result.status === "face_enrollment_required") {
        setFaceMode(result.status === "face_enrollment_required" ? "enroll" : "verify");
        setBusy(false);
        return;
      }
      await refresh();
      navigate(result.next, { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function completeFaceScan(files) {
    if (!files?.front || busy) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("face_photo", files.front);
    const endpoint = faceMode === "enroll" ? "/api/auth/face-login/enroll" : "/api/auth/face-login/verify";
    if (faceMode === "enroll") form.append("consent", faceConsent ? "true" : "false");
    try {
      const result = await api(endpoint, { method: "POST", form });
      await refresh();
      navigate(result.next || "/admin", { replace: true });
    } catch (err) {
      setError(err.message || "Face verification failed. Try again.");
      setFaceScanKey((key) => key + 1);
      setBusy(false);
    }
  }

  const input = { width: "100%", padding: 10, border: "1px solid var(--line)", borderRadius: 8, font: "inherit" };
  return (
    <>
      <Header />
      <div className="center-wrap">
        <div className="login-card">
          <img src="/logo.png" alt="NEMSU seal" />
          <h1>Admin sign in</h1>
          <p className="sub">Authorized administrators only</p>
          <p className="note">Use the email and password assigned when your administrator account was created.</p>
          {error && <div className="flash error" role="alert">{error}</div>}
          {faceMode ? <section className="face-login-step">
            <h2>{faceMode === "enroll" ? "Set up admin face sign-in" : "Verify your face"}</h2>
            <p className="note">{faceMode === "enroll"
              ? "Administrators and super administrators must enroll a face before their first sign-in."
              : "Sign-in continues only if your face matches your enrolled face."}</p>
            {faceMode === "enroll" && <label className="registration-consent">
              <input type="checkbox" checked={faceConsent} onChange={(event) => setFaceConsent(event.target.checked)} />
              <span>I consent to store this face image for biometric sign-in. Future sign-ins require a matching face.</span>
            </label>}
            <FaceScanner key={faceScanKey} registrationSession={false} onComplete={completeFaceScan}
              disabled={busy || (faceMode === "enroll" && !faceConsent)} />
          </section> : <form onSubmit={submit} autoComplete="off" style={{ textAlign: "left" }}>
            <label htmlFor="email" style={{ fontWeight: 700 }}>Email</label>
            <input id="email" type="email" required autoFocus maxLength={200} value={email}
                   onChange={(e) => setEmail(e.target.value)} style={{ ...input, margin: "4px 0 14px" }} />
            <label htmlFor="password" style={{ fontWeight: 700 }}>Password</label>
            <input id="password" type="password" required maxLength={200} autoComplete="current-password"
                   value={password} onChange={(e) => setPassword(e.target.value)} style={{ ...input, margin: "4px 0 18px" }} />
            <button className="btn" type="submit" disabled={busy} style={{ width: "100%", padding: 12 }}>Sign in</button>
          </form>
          }
        </div>
      </div>
    </>
  );
}
