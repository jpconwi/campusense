import { useEffect, useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { api } from "../api.js";
import FaceScanner from "../components/FaceScanner.jsx";
import RegistrationHelp from "../components/RegistrationHelp.jsx";

const API_BASE = import.meta.env.VITE_API_URL || "";

// The server sends a short code in ?error=... and this page turns it into a message.
const MESSAGES = {
  wrong_account: "Please use your official NEMSU Google account.",
  approval_pending: "Your registration is waiting for admin approval. Try signing in again after it is approved.",
  approval_rejected: "Your registration was not approved. Please contact the NEMSU administrator.",
  personal_only: "Personal registration requires a verified Gmail account.",
  cancelled: "Google sign-in was cancelled or failed. Please try again.",
  suspended: "Your account is suspended.",
  banned: "Your account has been permanently banned. Contact NEMSU administration if you believe this is a mistake.",
  not_configured:
    "Google sign-in is not configured yet. Please contact the administrator.",
  deactivated:
    "Your account has been deactivated. Please contact the administrator.",
};

export function landingFor(user) {
  if (!user) return "/login";
  if (user.role === null) return "/select-role";
  return ["admin", "super_admin"].includes(user.role) ? "/admin" : "/";   // students + instructors -> Home
}

export default function Login() {
  const { user, flash, setFlash, refresh } = useAuth();
  const [params] = useSearchParams();
  const [faceError, setFaceError] = useState("");
  const [faceBusy, setFaceBusy] = useState(false);
  const [faceScanKey, setFaceScanKey] = useState(0);
  const [faceEnrollmentConsent, setFaceEnrollmentConsent] = useState(false);
  const faceMode = params.get("face");
  const faceVerificationRequired = faceMode === "verify";
  const faceEnrollmentRequired = faceMode === "enroll";
  const code = params.get("error");
  const suspensionEnd = params.get("until") || "";

  useEffect(() => {
    return () => setFlash(null);
  }, []);

  useEffect(() => {
    document.title = "Sign in | NEMSU";
  }, []);

  if (user) {
    return <Navigate to={landingFor(user)} replace />;
  }

  const message = code === "suspended" && /^\d{4}-\d{2}-\d{2}$/.test(suspensionEnd)
    ? `Your account is suspended until ${suspensionEnd}.`
    : MESSAGES[code] || (flash && flash.text);
  const kind = MESSAGES[code] ? "error" : flash && flash.kind;

  async function verifyLoginFace(files) {
    if (!files?.front || faceBusy) return;
    setFaceBusy(true);
    setFaceError("");
    const form = new FormData();
    form.append("face_photo", files.front);
    try {
      const endpoint = faceEnrollmentRequired ? "/api/auth/face-login/enroll" : "/api/auth/face-login/verify";
      if (faceEnrollmentRequired) form.append("consent", faceEnrollmentConsent ? "true" : "false");
      await api(endpoint, { method: "POST", form });
      await refresh();
    } catch (error) {
      setFaceError(error.message || "Face verification failed. Try again.");
      setFaceScanKey((key) => key + 1);
    } finally {
      setFaceBusy(false);
    }
  }

  // One Google OAuth entry supports both automatic NEMSU accounts and
  // personal-Gmail applications. The backend routes based on the verified email.
  const googleLoginUrl = `${API_BASE}/api/auth/google?purpose=register`;

  return (
    <>
      <div className="center-wrap login-page">
        <div className="login-card">
          <div className="login-brand">
            <img src="/logo.png" alt="NEMSU seal" />
            <span className="login-brand-label">North Eastern Mindanao State University</span>
          </div>

          <p className="login-eyebrow">YOUR CAMPUS, CONNECTED</p>
          <h1>NEMSAI</h1>

          <p className="sub">
            NEMSU Tandag Main Campus Assistant
          </p>

          {faceVerificationRequired || faceEnrollmentRequired ? (
            <section className="face-login-step">
              <h2>{faceEnrollmentRequired ? "Set up admin face sign-in" : "Verify your face"}</h2>
              <p className="note">{faceEnrollmentRequired
                ? "Administrators and super administrators must enroll a face before their first sign-in. Your selfie will be stored securely and compared at future sign-ins."
                : "Center your face in the guide. Sign-in continues only if it matches your enrolled face."}</p>
              {faceError && <div className="flash error" role="alert">{faceError}</div>}
              {faceBusy && <p className="registration-scan-help" role="status">Checking your face…</p>}
              {faceEnrollmentRequired && <label className="registration-consent">
                <input type="checkbox" checked={faceEnrollmentConsent} onChange={(event) => setFaceEnrollmentConsent(event.target.checked)} />
                <span>I consent to store this face image for biometric sign-in. I understand that future sign-ins require a matching face.</span>
              </label>}
              <FaceScanner key={faceScanKey} registrationSession={false} onComplete={verifyLoginFace}
                disabled={faceBusy || (faceEnrollmentRequired && !faceEnrollmentConsent)} />
              {!faceEnrollmentRequired && <a className="note" href="/login?error=face_cancelled">Cancel and return to sign in</a>}
            </section>
          ) : <>
          {message && (
            <div className={"flash " + kind} role="alert">
              {message}
            </div>
          )}

          <a className="google-btn" href={googleLoginUrl}>
            <svg
              width="20"
              height="20"
              viewBox="0 0 48 48"
              aria-hidden="true"
            >
              <path
                fill="#EA4335"
                d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.6 17.7 9.5 24 9.5z"
              />

              <path
                fill="#4285F4"
                d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.6 5.9c4.4-4.1 7-10.1 7-17.6z"
              />

              <path
                fill="#FBBC05"
                d="M10.5 28.7A14.5 14.5 0 0 1 9.5 24c0-1.6.3-3.2.8-4.7l-7.9-6.1A24 24 0 0 0 0 24c0 3.9.9 7.5 2.6 10.8l7.9-6.1z"
              />

              <path
                fill="#34A853"
                d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.9 2.3-8.3 2.3-6.3 0-11.6-4.1-13.5-9.8l-7.9 6.1C6.5 42.6 14.6 48 24 48z"
              />
            </svg>

            Continue with Google
          </a>

          <p className="login-security"><span aria-hidden="true">✓</span> Secure sign-in with Google</p>

          <p className="note">
            Sign in with NEMSU Google, or apply with personal Gmail as a Student or Instructor (admin approval required).
            Google handles your password securely.
          </p>
          <p className="login-legal-links">
            <a href="/privacy-policy">Privacy Policy</a>
            {" · "}
            <a href="/terms-of-service">Terms of Service</a>
          </p>
          <RegistrationHelp />
          </>}
        </div>
      </div>
    </>
  );
}
