import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Layout from "./components/Layout.jsx";
import { AppSkeleton } from "./components/Skeletons.jsx";

const AdminDashboard = lazy(() => import("./pages/AdminDashboard.jsx"));
const AdminAccounts = lazy(() => import("./pages/AdminAccounts.jsx"));
const AdminCampusData = lazy(() => import("./pages/AdminCampusData.jsx"));
const AdminDataset = lazy(() => import("./pages/AdminDataset.jsx"));
// Temporarily disabled: const AdminFaculty = lazy(() => import("./pages/AdminFaculty.jsx"));
const AdminHelpMessages = lazy(() => import("./pages/AdminHelpMessages.jsx"));
const AdminList = lazy(() => import("./pages/AdminList.jsx"));
const AdminLogin = lazy(() => import("./pages/AdminLogin.jsx"));
const AdminUsers = lazy(() => import("./pages/AdminUsers.jsx"));
// Temporarily disabled: const SuperAdminFacultyFeedback = lazy(() => import("./pages/SuperAdminFacultyFeedback.jsx"));
const SuperAdmin = lazy(() => import("./pages/SuperAdmin.jsx"));
const Chat = lazy(() => import("./pages/Chat.jsx"));
// Temporarily disabled: const Faculty = lazy(() => import("./pages/Faculty.jsx"));
const Home = lazy(() => import("./pages/Home.jsx"));
const Login = lazy(() => import("./pages/Login.jsx"));
const MyList = lazy(() => import("./pages/MyList.jsx"));
const NotFound = lazy(() => import("./pages/NotFound.jsx"));
const Notifications = lazy(() => import("./pages/Notifications.jsx"));
const NemsuRegister = lazy(() => import("./pages/NemsuRegister.jsx"));
const Profile = lazy(() => import("./pages/Profile.jsx"));
const PublicHome = lazy(() => import("./pages/PublicPages.jsx").then((m) => ({ default: m.PublicHome })));
const PrivacyPolicy = lazy(() => import("./pages/PublicPages.jsx").then((m) => ({ default: m.PrivacyPolicy })));
const TermsOfService = lazy(() => import("./pages/PublicPages.jsx").then((m) => ({ default: m.TermsOfService })));
const Register = lazy(() => import("./pages/Register.jsx"));
const RoleSelect = lazy(() => import("./pages/RoleSelect.jsx"));

/** Signed in AND role chosen. `roles` limits who may open the page. */
function Guard({ roles, children }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (user.role === null) return <Navigate to="/select-role" replace />;
  const allowed = roles?.includes("admin") && user.role === "super_admin";
  if (roles && !roles.includes(user.role) && !allowed) {
    // admin pages look like they do not exist; other pages go back home
    return roles.some((role) => ["admin", "super_admin"].includes(role)) ? <NotFound /> : <Navigate to="/" replace />;
  }
  return children;
}

function AccountChecksRoute() {
  const { user } = useAuth();
  if (user?.role === "super_admin") return <Navigate to="/admin/users?view=checks" replace />;
  return <Guard roles={["admin"]}><AdminAccounts /></Guard>;
}

export default function App() {
  const { loading } = useAuth();
  if (loading) return <AppSkeleton />;

  const page = (element, roles) => <Guard roles={roles}>{element}</Guard>;
  const person = ["student", "instructor"];

  return (
    <Suspense fallback={<AppSkeleton />}>
    <Routes>
      <Route path="/about" element={<PublicHome />} />
      <Route path="/privacy-policy" element={<PrivacyPolicy />} />
      <Route path="/terms-of-service" element={<TermsOfService />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/register/nemsu" element={<NemsuRegister />} />
      <Route path="/select-role" element={<RoleSelect />} />
      <Route path="/admin/login/:secret" element={<AdminLogin />} />

      <Route element={<Layout />}>
        <Route path="/" element={page(<Home />)} />
        <Route path="/notifications" element={page(<Notifications />, person)} />
        <Route path="/ai" element={page(<Chat />)} />
        <Route path="/profile" element={page(<Profile />)} />
        <Route path="/concerns" element={<Navigate to="/reports" replace />} />
        <Route path="/reports" element={page(<MyList kind="reports" />, person)} />
        <Route path="/feedback" element={page(<MyList kind="feedback" />, person)} />
        <Route path="/my-feedback" element={<Navigate to="/feedback" replace />} />
        <Route path="/reservations" element={page(<MyList kind="reservations" />, ["instructor"])} />
        {/* Temporarily disabled: <Route path="/faculty" element={page(<Faculty />, ["instructor"])} /> */}

        <Route path="/admin" element={page(<AdminDashboard />, ["admin"])} />
        <Route path="/admin/accounts" element={<AccountChecksRoute />} />
        <Route path="/admin/users" element={page(<AdminUsers />, ["super_admin"])} />
        <Route path="/admin/system" element={page(<SuperAdmin />, ["super_admin"])} />
        <Route path="/admin/online-users" element={<Navigate to="/admin/users?view=online" replace />} />
        <Route path="/admin/help-messages" element={page(<AdminHelpMessages />, ["super_admin"])} />
        {/* Temporarily disabled: <Route path="/admin/faculty-feedback" element={page(<SuperAdminFacultyFeedback />, ["super_admin"])} /> */}
        <Route path="/admin/concerns" element={<Navigate to="/admin/reports?type=concern" replace />} />
        {/* Temporarily disabled: <Route path="/admin/faculty" element={page(<AdminFaculty />, ["admin"])} /> */}
        <Route path="/admin/campus-data" element={page(<AdminCampusData />, ["super_admin"])} />
        <Route path="/admin/rooms" element={page(<AdminDataset kind="rooms" />, ["super_admin"])} />
        <Route path="/admin/campus" element={page(<AdminDataset kind="campus" />, ["super_admin"])} />
        <Route path="/admin/announcements" element={page(<AdminDataset kind="announcements" />, ["admin"])} />
        {["reports", "feedback"].map((k) => (
          <Route key={k} path={`/admin/${k}`} element={page(<AdminList kind={k} />, ["admin"])} />
        ))}
        <Route path="/admin/reservations" element={page(<AdminList kind="reservations" />, ["admin"])} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
    </Suspense>
  );
}
