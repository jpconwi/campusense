import { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Header } from "../components/Layout.jsx";
import RegistrationHelp from "../components/RegistrationHelp.jsx";
import FaceScanner from "../components/FaceScanner.jsx";
import DocumentScanner from "../components/DocumentScanner.jsx";

export default function Register() {
  const { loading, user } = useAuth();
  const [email, setEmail] = useState("");
  const [registrationType, setRegistrationType] = useState("student");
  const [fullName, setFullName] = useState("");
  const [studentId, setStudentId] = useState("");
  const [department, setDepartment] = useState("");
  const [departmentOptions, setDepartmentOptions] = useState([]);
  const [faceFiles, setFaceFiles] = useState(null);
  const [faceConsent, setFaceConsent] = useState(false);
  const [faceLoginConsent, setFaceLoginConsent] = useState(false);
  const [studentDocumentType, setStudentDocumentType] = useState("school_id");
  const [idFile, setIdFile] = useState(null);
  const [idBackFile, setIdBackFile] = useState(null);
  const [corFile, setCorFile] = useState(null);
  const [aiConsent, setAiConsent] = useState(false);
  const [manualDetails, setManualDetails] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [extractionMessage, setExtractionMessage] = useState("");
  const extractionRequest = useRef(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [submissionMessage, setSubmissionMessage] = useState("");
  const [approvalStatus, setApprovalStatus] = useState("Pending");

  useEffect(() => {
    document.title = "Personal Gmail registration | NEMSU";
    if (loading || user) return;
    api("/api/auth/personal-registration")
      .then((data) => {
        setEmail(data.email);
        setFullName(data.google_name || "");
        setDepartmentOptions(data.department_options || []);
      })
      .catch((err) => setError(err.message || "Your registration session expired. Start again from sign in."));
  }, [loading, user]);

  if (!loading && user) return <Navigate to="/" replace />;

  async function extractStudentInfo(file, consentGranted = aiConsent, type = registrationType) {
    if (!file || !consentGranted || type !== "student") return;
    const requestId = ++extractionRequest.current;
    setExtracting(true);
    const nameAtStart = fullName;
    const studentIdAtStart = studentId;
    setExtractionMessage("Reading the name and student ID from your document...");
    const form = new FormData();
    form.append("scan_document", file);
    form.append("consent", "true");
    try {
      const result = await api("/api/auth/student-registration/extract", { method: "POST", form });
      if (requestId !== extractionRequest.current) return;
      if (result.full_name) setFullName((current) => current === nameAtStart ? result.full_name : current);
      if (result.student_id) setStudentId((current) => current === studentIdAtStart ? result.student_id : current);
      setExtractionMessage(result.message || "Check the detected values before submitting.");
    } catch (err) {
      if (requestId === extractionRequest.current) setExtractionMessage(err.message || "Could not read this document. Enter the values manually.");
    } finally {
      if (requestId === extractionRequest.current) setExtracting(false);
    }
  }

  function captureIdFront(file) {
    setIdFile(file);
    if (!file) setIdBackFile(null);
    extractionRequest.current += 1;
    setExtracting(false);
    if (file) extractStudentInfo(file);
  }

  function captureIdBack(file) {
    setIdBackFile(file);
  }

  function captureCor(file) {
    setCorFile(file);
    extractionRequest.current += 1;
    setExtracting(false);
    if (file) extractStudentInfo(file);
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    const form = new FormData();
    form.append("full_name", fullName);
    if (!faceFiles?.front) return setError("Complete the front-facing selfie scan.");
    if (faceFiles.front.size > 5 * 1024 * 1024) return setError("The selfie must be 5 MB or smaller.");
    if (!faceConsent) return setError("Consent is required to store your selfie for administrator review.");
    if (department.trim().length < 2) return setError("Select a department.");
    form.append("face_photo_front", faceFiles.front);
    form.append("face_photo_consent", "true");
    form.append("face_login_consent", faceLoginConsent ? "true" : "false");
    form.append("department", department.trim());
    if (registrationType === "instructor") {
      if (studentId.trim().length < 3) return setError("Enter your instructor ID number.");
      form.append("instructor_id", studentId);
    } else {
      if (fullName.trim().length < 3) return setError("Check the full name detected from your document.");
      if (studentId.trim().length < 3) return setError("Check the student ID detected from your document.");
      if (studentDocumentType === "school_id" && (!idFile || !idBackFile)) return setError("Capture or choose the front and back of your school ID.");
      if (studentDocumentType === "cor" && !corFile) return setError("Capture or choose a photo of your Certificate of Registration.");
      const selectedFiles = studentDocumentType === "school_id" ? [idFile, idBackFile] : [corFile];
      if (selectedFiles.filter(Boolean).some((file) => file.size > 5 * 1024 * 1024)) {
        return setError("Each image must be 5 MB or smaller.");
      }
      form.append("student_id", studentId);
      if (studentDocumentType === "school_id") {
        form.append("school_id_document", idFile);
        if (idBackFile) form.append("school_id_back_document", idBackFile);
      } else {
        form.append("cor_document", corFile);
      }
      form.append("ai_review_consent", aiConsent ? "true" : "false");
    }
    setBusy(true);
    try {
      const result = await api(registrationType === "instructor" ? "/api/auth/instructor-registration" : "/api/auth/student-registration",
        { method: "POST", form });
      setSubmissionMessage(result.message || "Registration submitted.");
      setApprovalStatus(result.approval_status || "Pending");
      setSubmitted(true);
    } catch (err) {
      setError(err.message || "Registration could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Header />
      {extracting && <div className="registration-analysis-modal" role="status" aria-live="polite">
        <span className="registration-analysis-spinner" aria-hidden="true" />
        <span><strong>Analyzing ID/COR</strong><small>Reading the printed name and student ID. You can still edit the fields.</small></span>
      </div>}
      <div className="center-wrap registration-page">
        <section className="login-card register-card">
          <img src="/logo.png" alt="NEMSU seal" />
          <h1>Personal Gmail registration</h1>
          <p className="sub">NEMSU Tandag Main Campus</p>

          {submitted ? (
            <div className="registration-success" role="status">
              <h2>{approvalStatus === "Approved" ? "Welcome to NEMSAI" : "Application under review"}</h2>
              <p>{submissionMessage}</p>
              {approvalStatus === "Approved" ? (
                <p>Your account is ready. Sign in with <strong>{email}</strong>. A welcome email is on its way.</p>
              ) : (
                <p>You cannot sign in yet. We’ll email <strong>{email}</strong> when an administrator makes a decision.</p>
              )}
              <Link className="btn" to="/login">Back to sign in</Link>
            </div>
          ) : (
            <>
              {email && <p className="registration-email">Personal Gmail: <strong>{email}</strong></p>}
              {error && <div className="flash error" role="alert">{error}</div>}
              {!email ? (
                <p className="note">Start registration from the sign-in page using a verified personal Gmail account.</p>
              ) : (
                <form className="registration-form" onSubmit={submit}>
                  <label>
                    Register as
                    <select value={registrationType} onChange={(e) => {
                      const next = e.target.value;
                      setRegistrationType(next);
                      setStudentId("");
                      extractionRequest.current += 1;
                      setExtracting(false);
                      if (next === "student") extractStudentInfo(studentDocumentType === "school_id" ? idFile : corFile, aiConsent, next);
                    }}>
                      <option value="student">Student</option>
                      <option value="instructor">Instructor</option>
                    </select>
                  </label>
                  <label className="registration-consent">
                    <input type="checkbox" checked={faceConsent} required onChange={(e) => setFaceConsent(e.target.checked)} />
                    <span>I consent to an AI check for face visibility and framing. One selfie will be saved for administrator review; the AI does not identify me or compare my face with my ID.</span>
                  </label>
                  <label className="registration-consent">
                    <input type="checkbox" checked={faceLoginConsent} onChange={(e) => setFaceLoginConsent(e.target.checked)} />
                    <span>Optional: I agree to face matching at sign-in. My sign-in selfie will be compared with this registration selfie, and sign-in will be denied if they do not match. I can leave this unchecked and use Google sign-in.</span>
                  </label>
                  <FaceScanner onComplete={setFaceFiles} disabled={busy || !faceConsent} />
                  {registrationType === "instructor" ? (
                    <>
                      <label>
                        Full name
                        <input value={fullName} onChange={(e) => setFullName(e.target.value)} maxLength={120} required />
                      </label>
                      <label>
                        Instructor ID number
                        <input value={studentId} onChange={(e) => setStudentId(e.target.value)} maxLength={50} required />
                      </label>
                      <label>
                        Department
                        <select value={department} onChange={(e) => setDepartment(e.target.value)} required>
                          <option value="">Select department</option>
                          {departmentOptions.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                        </select>
                      </label>
                      <p className="registration-scan-help">Your instructor account will remain pending until an administrator reviews your details.</p>
                    </>
                  ) : (
                    <>
                      <label>
                        Document to scan
                        <select value={studentDocumentType} onChange={(e) => {
                          setStudentDocumentType(e.target.value);
                          setIdFile(null); setIdBackFile(null); setCorFile(null);
                          setStudentId(""); setFullName(""); setExtractionMessage(""); setExtracting(false);
                          extractionRequest.current += 1;
                        }}>
                          <option value="school_id">NEMSU School ID</option>
                          <option value="cor">Certificate of Registration (COR)</option>
                        </select>
                      </label>
                      <p className="registration-scan-help">To autofill your name and student ID, choose a document and agree to AI reading below. The fields remain editable if the result needs correction.</p>
                      <p className="registration-scan-help">Upload your selfie plus either both sides of your school ID or your COR. Do not upload both document types.</p>
                      {studentDocumentType === "school_id" ? (
                        <>
                          <div className="document-scan-field">
                            <strong>School ID front</strong>
                            <DocumentScanner label="school ID front" kind="id" value={idFile}
                              enabled={Boolean(faceFiles?.front) && !busy} onCapture={captureIdFront} />
                            {!idFile && <small>JPG, PNG, or WEBP; maximum 5 MB.</small>}
                          </div>
                          <div className="document-scan-field">
                            <strong>School ID back</strong>
                            <DocumentScanner label="school ID back" kind="id" value={idBackFile}
                              enabled={Boolean(faceFiles?.front && idFile) && !busy} onCapture={captureIdBack} />
                            {!idBackFile && <small>Required with the front of your school ID.</small>}
                          </div>
                        </>
                      ) : (
                        <div className="document-scan-field">
                          <strong>Certificate of Registration (COR)</strong>
                          <DocumentScanner label="certificate of registration" kind="cor" value={corFile}
                            enabled={Boolean(faceFiles?.front) && !busy} onCapture={captureCor} />
                          {!corFile && <small>JPG, PNG, or WEBP; maximum 5 MB.</small>}
                        </div>
                      )}
                      <label className="registration-consent">
                        <input type="checkbox" checked={aiConsent} onChange={(e) => {
                          const consent = e.target.checked;
                          setAiConsent(consent);
                          if (consent) {
                            setManualDetails(false);
                            extractStudentInfo(studentDocumentType === "school_id" ? idFile : corFile, true, "student");
                          } else {
                            extractionRequest.current += 1;
                            setExtracting(false);
                            setExtractionMessage("");
                            setManualDetails(false);
                          }
                        }} />
                        <span>I consent to AI screening my ID/COR and extracting my printed name and student ID for autofill. Clear matches may be auto-approved; unclear or mismatched results go to an administrator. This screening does not verify document authenticity or signatures. Metadata is removed before processing, and administrators can view my scans.</span>
                      </label>
                      {!aiConsent && !manualDetails && <button className="btn small ghost" type="button" onClick={() => setManualDetails(true)}>Enter details manually</button>}
                      {(aiConsent || manualDetails) && <>
                        {extractionMessage && <p className="registration-scan-help" role="status">{extractionMessage}</p>}
                        <h3 className="registration-scan-result-title">{aiConsent ? "Scan result" : "Your details"}</h3>
                        <p className="registration-scan-help">{aiConsent ? "Check the detected values and correct them if needed." : "Enter your details to continue."}</p>
                        <label>
                          Full name
                          <input value={fullName} onChange={(e) => setFullName(e.target.value)} maxLength={120} required />
                        </label>
                        <label>
                          Student ID number
                          <input value={studentId} onChange={(e) => setStudentId(e.target.value)} maxLength={50} required />
                        </label>
                        <label>
                          Department
                          <select value={department} onChange={(e) => setDepartment(e.target.value)} required>
                            <option value="">Select department</option>
                            {departmentOptions.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                          </select>
                        </label>
                      </>}
                    </>
                  )}
                  <button className="btn" type="submit" disabled={busy || extracting}>
                    {busy ? "Submitting..." : extracting ? "Reading document..." : "Submit registration"}
                  </button>
                </form>
              )}
              <p className="note"><Link to="/login">Return to sign in</Link></p>
            </>
          )}
        </section>
        <RegistrationHelp />
      </div>
    </>
  );
}
