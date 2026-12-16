import { Component, lazy, Suspense, useEffect } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './contexts/AuthContext'
import AccessRestrictedRedirect from './components/AccessRestrictedRedirect'
import { canAccessFinanceRoute, canAccessManagementRoute, canAccessInventoryRoute, canAccessPromotionRoute, canAccessLmsRoute } from './utils/accessPolicies'

// Components (kept eager - needed for app shell)
import Layout from './components/Layout'
import LoadingSpinner from './components/LoadingSpinner'

// Login kept eager (first page users see)
import LoginPage from './pages/LoginPage'

// Password reset pages
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ResetPasswordPage from './pages/ResetPasswordPage'

// Parent self-registration (public, invite-code based)
const ParentRegisterPage = lazy(() => import('./pages/ParentRegisterPage'))

// Lazy-loaded pages
const DashboardRouter = lazy(() => import('./pages/DashboardRouter'))
// CaptureReviewPage removed 2026-05-13 — Register OCR attendance feature discontinued
const AttendanceRecordsPage = lazy(() => import('./pages/AttendanceRecordsPage'))
const ManualEntryPage = lazy(() => import('./pages/ManualEntryPage'))
const AnomaliesPage = lazy(() => import('./pages/attendance/AnomaliesPage'))
const AtRiskStudentsPage = lazy(() => import('./pages/attendance/AtRiskStudentsPage'))
const StudentsPage = lazy(() => import('./pages/StudentsPage'))
const StudentRiskScorePage = lazy(() => import('./pages/students/StudentRiskScorePage'))
const DeletedStudentsPage = lazy(() => import('./pages/students/DeletedStudentsPage'))
const ClassesGradesPage = lazy(() => import('./pages/ClassesGradesPage'))
const SuperAdminDashboard = lazy(() => import('./pages/SuperAdminDashboard'))
const AuraInsightsPage = lazy(() => import('./pages/admin/AuraInsightsPage'))
const BrochurePage = lazy(() => import('./pages/admin/BrochurePage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const FeeOverviewPage = lazy(() => import('./pages/fee-collection/FeeOverviewPage'))
const FeeCollectPage = lazy(() => import('./pages/fee-collection/FeeCollectPage'))
const FeeSetupPage = lazy(() => import('./pages/fee-collection/FeeSetupPage'))
const OtherIncomePage = lazy(() => import('./pages/fee-collection/OtherIncomePage'))
const ExpensesPage = lazy(() => import('./pages/ExpensesPage'))
const FinanceDashboardPage = lazy(() => import('./pages/FinanceDashboardPage'))
const AccountsPage = lazy(() => import('./pages/AccountsPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const SchoolSetupPage = lazy(() => import('./pages/SchoolSetupPage'))
const StudentProfilePage = lazy(() => import('./pages/StudentProfilePage'))
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'))

// HR pages
const HRDashboardPage = lazy(() => import('./pages/hr/HRDashboardPage'))
const StaffDirectoryPage = lazy(() => import('./pages/hr/StaffDirectoryPage'))
const StaffFormPage = lazy(() => import('./pages/hr/StaffFormPage'))
const DepartmentsPage = lazy(() => import('./pages/hr/DepartmentsPage'))
const SalaryManagementPage = lazy(() => import('./pages/hr/SalaryManagementPage'))
const PayrollPage = lazy(() => import('./pages/hr/PayrollPage'))
const LeaveManagementPage = lazy(() => import('./pages/hr/LeaveManagementPage'))
const StaffAttendancePage = lazy(() => import('./pages/hr/StaffAttendancePage'))
const SelfServicePage = lazy(() => import('./pages/hr/SelfServicePage'))
const PerformanceAppraisalPage = lazy(() => import('./pages/hr/PerformanceAppraisalPage'))
const StaffDocumentsPage = lazy(() => import('./pages/hr/StaffDocumentsPage'))
const LetterComposerPage = lazy(() => import('./pages/hr/LetterComposerPage'))
const StaffRiskPage = lazy(() => import('./pages/hr/StaffRiskPage'))
const TeacherPerformancePage = lazy(() => import('./pages/hr/TeacherPerformancePage'))
const MyPerformancePage = lazy(() => import('./pages/teacher/MyPerformancePage'))

// Academics pages
const SubjectsPage = lazy(() => import('./pages/academics/SubjectsPage'))
const TimetablePage = lazy(() => import('./pages/academics/TimetablePage'))
const TeacherTimetablePage = lazy(() => import('./pages/academics/TeacherTimetablePage'))
const TeacherExamSchedule = lazy(() => import('./pages/academics/TeacherExamSchedule'))
const AcademicsAnalyticsPage = lazy(() => import('./pages/academics/AcademicsAnalyticsPage'))
const AcademicCalendarPage = lazy(() => import('./pages/academics/AcademicCalendarPage'))
const AcademicYearsPage = lazy(() => import('./pages/sessions/AcademicYearsPage'))
const PromotionPage = lazy(() => import('./pages/sessions/PromotionPage'))

// Examination pages
const ExamTypesPage = lazy(() => import('./pages/examinations/ExamTypesPage'))
const ExamsPage = lazy(() => import('./pages/examinations/ExamsPage'))
const MarksEntryPage = lazy(() => import('./pages/examinations/MarksEntryPage'))
const ResultsPage = lazy(() => import('./pages/examinations/ResultsPage'))
const ReportCardPage = lazy(() => import('./pages/examinations/ReportCardPage'))
const GradeScalePage = lazy(() => import('./pages/examinations/GradeScalePage'))
const AssessmentsPage = lazy(() => import('./pages/academics/AssessmentsPage'))
const QuestionPaperBuilderPage = lazy(() => import('./pages/examinations/QuestionPaperBuilderPage'))
const WordPaperPage = lazy(() => import('./pages/examinations/WordPaperPage'))
const ExamPapersPage = lazy(() => import('./pages/examinations/ExamPapersPage'))
const WorksheetsPage = lazy(() => import('./pages/examinations/WorksheetsPage'))
const WorksheetBuilderPage = lazy(() => import('./pages/examinations/WorksheetBuilderPage'))
const CurriculumCoveragePage = lazy(() => import('./pages/examinations/CurriculumCoveragePage'))
const QuestionsPage = lazy(() => import('./pages/examinations/QuestionsPage'))
const StudentResponsePage = lazy(() => import('./pages/examinations/StudentResponsePage'))
const AcademicRiskPage = lazy(() => import('./pages/examinations/AcademicRiskPage'))

// Parent Portal pages
const ParentDashboard = lazy(() => import('./pages/parent/ParentDashboard'))
const ChildOverview = lazy(() => import('./pages/parent/ChildOverview'))
const ChildAttendance = lazy(() => import('./pages/parent/ChildAttendance'))
const ChildFees = lazy(() => import('./pages/parent/ChildFees'))
const ChildTimetable = lazy(() => import('./pages/parent/ChildTimetable'))
const ChildLibrary = lazy(() => import('./pages/parent/ChildLibrary'))
const ChildTransport = lazy(() => import('./pages/parent/ChildTransport'))
const ChildExamSchedule = lazy(() => import('./pages/parent/ChildExamSchedule'))
const ChildExamResults = lazy(() => import('./pages/parent/ChildExamResults'))
const ChildReport = lazy(() => import('./pages/parent/ChildReport'))
const LeaveApplication = lazy(() => import('./pages/parent/LeaveApplication'))
const ParentMessages = lazy(() => import('./pages/parent/ParentMessages'))
const PaymentResultPage = lazy(() => import('./pages/parent/PaymentResultPage'))

// Admissions pages
const EnquiriesPage = lazy(() => import('./pages/admissions/EnquiriesPage'))
const EnquiryForm = lazy(() => import('./pages/admissions/EnquiryForm'))
const ConversionLikelihoodPage = lazy(() => import('./pages/admissions/ConversionLikelihoodPage'))

// Finance additions
const DiscountsPage = lazy(() => import('./pages/finance/DiscountsPage'))
// const PaymentGatewayPage = lazy(() => import('./pages/finance/PaymentGatewayPage'))  // DEPRECATED 2026-05-13

// LMS pages
const CurriculumPage = lazy(() => import('./pages/lms/CurriculumPage'))
const LessonPlansPage = lazy(() => import('./pages/lms/LessonPlansPage'))
const AssignmentsPage = lazy(() => import('./pages/lms/AssignmentsPage'))
const SubmissionReviewPage = lazy(() => import('./pages/lms/SubmissionReviewPage'))

// Student Portal pages
const StudentDashboard = lazy(() => import('./pages/student/StudentDashboard'))
const StudentAttendance = lazy(() => import('./pages/student/StudentAttendance'))
const StudentFees = lazy(() => import('./pages/student/StudentFees'))
const StudentTimetable = lazy(() => import('./pages/student/StudentTimetable'))
const StudentLibrary = lazy(() => import('./pages/student/StudentLibrary'))
const StudentTransport = lazy(() => import('./pages/student/StudentTransport'))
const StudentExamSchedule = lazy(() => import('./pages/student/StudentExamSchedule'))
const StudentResults = lazy(() => import('./pages/student/StudentResults'))
const StudentReport = lazy(() => import('./pages/student/StudentReport'))
const StudentAssignments = lazy(() => import('./pages/student/StudentAssignments'))
const StudentProfileView = lazy(() => import('./pages/student/StudentProfileView'))
const StudentStudyHelper = lazy(() => import('./pages/student/StudentStudyHelper'))

// Hostel pages
const HostelDashboard = lazy(() => import('./pages/hostel/HostelDashboard'))
const HostelRoomsPage = lazy(() => import('./pages/hostel/HostelRoomsPage'))
const HostelAllocationsPage = lazy(() => import('./pages/hostel/HostelAllocationsPage'))
const GatePassesPage = lazy(() => import('./pages/hostel/GatePassesPage'))

// Transport pages
const TransportDashboard = lazy(() => import('./pages/transport/TransportDashboard'))
const RoutesPage = lazy(() => import('./pages/transport/RoutesPage'))
const VehiclesPage = lazy(() => import('./pages/transport/VehiclesPage'))
const TransportAssignmentsPage = lazy(() => import('./pages/transport/TransportAssignmentsPage'))
const TransportAttendancePage = lazy(() => import('./pages/transport/TransportAttendancePage'))

// Library pages
const LibraryDashboard = lazy(() => import('./pages/library/LibraryDashboard'))
const BookCatalogPage = lazy(() => import('./pages/library/BookCatalogPage'))
const BookIssuePage = lazy(() => import('./pages/library/BookIssuePage'))
const OverdueBooksPage = lazy(() => import('./pages/library/OverdueBooksPage'))

// Inventory pages
const InventoryDashboard = lazy(() => import('./pages/inventory/InventoryDashboard'))
const InventoryItemsPage = lazy(() => import('./pages/inventory/InventoryItemsPage'))
const StockTransactionsPage = lazy(() => import('./pages/inventory/StockTransactionsPage'))
const ItemAssignmentsPage = lazy(() => import('./pages/inventory/ItemAssignmentsPage'))
const ReorderPredictionPage = lazy(() => import('./pages/inventory/ReorderPredictionPage'))

// Messaging
const MessagesPage = lazy(() => import('./pages/messaging/MessagesPage'))

// User Guide
const UserGuidePage = lazy(() => import('./pages/UserGuidePage'))

// Face Attendance pages (camera-based — enrollment + live recognition)
const FaceAttendancePage = lazy(() => import('./pages/face-attendance/FaceAttendancePage'))
const FaceReviewPage = lazy(() => import('./pages/face-attendance/FaceReviewPage'))
const FaceEnrollmentPage = lazy(() => import('./pages/face-attendance/FaceEnrollmentPage'))
const FaceBulkEnrollmentPage = lazy(() => import('./pages/face-attendance/FaceBulkEnrollmentPage'))
// Note: FaceLiveCapturePage (Mobile Capture) is no longer routed on its own —
// it's rendered directly (not lazy) as a tab inside FaceAttendancePage, and
// /face-attendance/live-capture below redirects there for old deep links.
// Fixed Camera capture (fixed on-prem camera) — device management + live-match troubleshooting
const FaceDevicesPage = lazy(() => import('./pages/face-attendance/FaceDevicesPage'))
const FaceAutoCameraPage = lazy(() => import('./pages/face-attendance/FaceAutoCameraPage'))
const FaceLiveEventsPage = lazy(() => import('./pages/face-attendance/FaceLiveEventsPage'))

// Error Boundary to catch runtime crashes
class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, error: null }
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }
  componentDidCatch(error, info) {
    console.error('React Error Boundary caught:', error, info)
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: 40, fontFamily: 'sans-serif' }}>
          <h1 style={{ color: '#dc2626' }}>Something went wrong</h1>
          <pre style={{ background: '#fef2f2', padding: 16, borderRadius: 8, overflow: 'auto', fontSize: 13 }}>
            {this.state.error?.message}
            {'\n\n'}
            {this.state.error?.stack}
          </pre>
          <button onClick={() => window.location.reload()} style={{ marginTop: 16, padding: '8px 16px', background: '#2563eb', color: '#fff', border: 'none', borderRadius: 8, cursor: 'pointer' }}>
            Reload Page
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

// Protected Route component
function ProtectedRoute({ children, requireSuperAdmin = false }) {
  const { isAuthenticated, loading, isSuperAdmin } = useAuth()

  if (loading) {
    return <LoadingSpinner />
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (requireSuperAdmin && !isSuperAdmin) {
    return <Navigate to="/dashboard" replace />
  }

  return children
}

// Redirect root to role-appropriate dashboard
function RootRedirect() {
  const { isSuperAdmin, isParent, isStudent } = useAuth()
  if (isParent) return <Navigate to="/parent/dashboard" replace />
  if (isStudent) return <Navigate to="/student/dashboard" replace />
  return <Navigate to={isSuperAdmin ? '/admin' : '/dashboard'} replace />
}

// Guard: only allow student users
function StudentRoute({ children }) {
  const { isStudent } = useAuth()
  if (!isStudent) {
    return <Navigate to="/dashboard" replace />
  }
  return children
}

// Guard: only allow parent users
function ParentRoute({ children }) {
  const { isParent } = useAuth()
  if (!isParent) {
    return <Navigate to="/dashboard" replace />
  }
  return children
}

// Guard: the notifications page is the one school route that parents and students may open too (Inbox tab only)
function InboxRoute({ children }) {
  const { isSuperAdmin } = useAuth()
  if (isSuperAdmin) return <Navigate to="/admin" replace />
  return children
}

// Guard: redirect SuperAdmin away from school-internal routes
function SchoolRoute({ children }) {
  const { isSuperAdmin, isParent, isStudent } = useAuth()
  if (isSuperAdmin) {
    return <Navigate to="/admin" replace />
  }
  // Typing a school URL (e.g. /dashboard) must not open the staff pages for portal accounts.
  if (isParent) return <Navigate to="/parent/dashboard" replace />
  if (isStudent) return <Navigate to="/student/dashboard" replace />
  return children
}

// Guard: block access to disabled modules
function ModuleRoute({ module, children }) {
  const { isModuleEnabled, isSuperAdmin } = useAuth()
  if (isSuperAdmin) return children
  if (!isModuleEnabled(module)) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <div className="text-5xl mb-4">🔒</div>
        <h2 className="text-xl font-semibold text-gray-900 mb-2">Module Not Available</h2>
        <p className="text-gray-500 max-w-md">This module is not enabled for your school. Contact your administrator to enable it.</p>
      </div>
    )
  }
  return children
}

// CapabilityRoute: entitlements system removed (2026-05-13, flat pricing model).
// Now just renders children directly. Kept as pass-through to avoid touching every usage site.
function CapabilityRoute({ module, capability, children }) {
  return children
}

// Guard: blocks MANAGER only (2026-09: Manager's nav access was scoped down
// to Dashboard/Academics/Content Creation/Management — Attendance and most
// of HR & Staff are no longer part of that set). Other roles pass through
// unchanged; this is not a general-purpose access gate.
function ManagerRestrictedRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (effectiveRole === 'MANAGER') {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Access Restricted"
        message="This page is not available for the Manager role."
      />
    )
  }
  return children
}

// Guard: student-level attendance is for admins and teachers
// only; the API answers 403 to every other role, so don't render a page that
// would just show errors.
function StudentDataRoute({ children }) {
  const { effectiveRole, isSuperAdmin } = useAuth()
  const allowed = isSuperAdmin || ['SCHOOL_ADMIN', 'PRINCIPAL', 'TEACHER'].includes(effectiveRole)
  if (!allowed) {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Access Restricted"
        message="Student attendance is available to admins and teachers only."
      />
    )
  }
  return children
}

// Guard: exam results and report cards. Wider than StudentDataRoute because a manager may
// read them (view only, 2026-12-16); attendance stays closed to managers.
function ExamResultsRoute({ children }) {
  const { effectiveRole, isSuperAdmin } = useAuth()
  const allowed = isSuperAdmin || ['SCHOOL_ADMIN', 'PRINCIPAL', 'MANAGER', 'TEACHER'].includes(effectiveRole)
  if (!allowed) {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Access Restricted"
        message="Exam results are available to admins, managers and teachers only."
      />
    )
  }
  return children
}

// Guard: blocks STAFF only -- the mirror of ManagerRestrictedRoute above, for
// routes the nav hides specifically via `!isStaff` (the whole Academics
// nav group is "not Staff's business" per Layout.jsx) rather than the
// broader `!isStaffLevel`.
function StaffRestrictedRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (effectiveRole === 'STAFF') {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Access Restricted"
        message="This page is not available for the Staff role."
      />
    )
  }
  return children
}

// Guard: finance access by role
function FinanceRoute({ collectOnly = false, adminOnly = false, children }) {
  const { effectiveRole, canManageFinance } = useAuth()
  if (adminOnly && effectiveRole !== 'SCHOOL_ADMIN' && effectiveRole !== 'PRINCIPAL') {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Finance Access Limited"
        message="This page is available only to School Admin and Principal roles."
      />
    )
  }
  if (!canAccessFinanceRoute(effectiveRole, { collectOnly, canManageFinance })) {
    return (
      <AccessRestrictedRedirect
        to={effectiveRole === 'TEACHER' ? '/finance/fees/collect' : '/dashboard'}
        title="Finance Access Limited"
        message={effectiveRole === 'TEACHER'
          ? 'Teachers can only access fee collection for assigned classes.'
          : 'Staff users cannot access the finance module.'}
      />
    )
  }
  return children
}

function ManagementRoute({ teacherAllowed = false, children }) {
  const { effectiveRole } = useAuth()
  if (!canAccessManagementRoute(effectiveRole, { teacherAllowed })) {
    return (
      <AccessRestrictedRedirect
        to={effectiveRole === 'TEACHER' ? '/classes' : '/dashboard'}
        title="Management Access Limited"
        message={effectiveRole === 'TEACHER'
          ? 'Teachers can only access their class and student views.'
          : 'Staff users cannot access management pages.'}
      />
    )
  }
  return children
}

function PromotionRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (!canAccessPromotionRoute(effectiveRole)) {
    return (
      <AccessRestrictedRedirect
        to={effectiveRole === 'TEACHER' ? '/classes' : '/dashboard'}
        title="Access Restricted"
        message="Promotion is run by School Admins, Principals and Managers."
      />
    )
  }
  return children
}

function LmsRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (!canAccessLmsRoute(effectiveRole)) {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Access Restricted"
        message="This page is not available for your role."
      />
    )
  }
  return children
}

function InventoryRoute({ assignmentsOnly = false, children }) {
  const { effectiveRole, canManageFinance } = useAuth()
  if (!canAccessInventoryRoute(effectiveRole, { assignmentsOnly, canManageFinance })) {
    return (
      <AccessRestrictedRedirect
        to="/inventory/assignments"
        title="Inventory Access Limited"
        message="Only assigned inventory is available for your role."
      />
    )
  }
  return children
}

function AssessmentManageRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (effectiveRole === 'TEACHER' || effectiveRole === 'STAFF') {
    return (
      <AccessRestrictedRedirect
        to="/academics/marks-entry"
        title="Assessment Access Limited"
        message="Only Marks Entry is available for your role."
      />
    )
  }
  return children
}

function AssessmentAccessRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (effectiveRole !== 'SCHOOL_ADMIN' && effectiveRole !== 'PRINCIPAL' && effectiveRole !== 'TEACHER' && effectiveRole !== 'SUPER_ADMIN') {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Assessment Access Limited"
        message="This page is available only to teachers and school admins."
      />
    )
  }
  return children
}

function AdminPrincipalRoute({
  children,
  title = 'Access Restricted',
  message = 'This page is available only to School Admin and Principal roles.',
}) {
  const { effectiveRole } = useAuth()
  if (effectiveRole !== 'SCHOOL_ADMIN' && effectiveRole !== 'PRINCIPAL') {
    return <AccessRestrictedRedirect to="/dashboard" title={title} message={message} />
  }
  return children
}

function PaperBuilderRoute({ children }) {
  const { effectiveRole } = useAuth()
  if (effectiveRole !== 'SCHOOL_ADMIN' && effectiveRole !== 'PRINCIPAL' && effectiveRole !== 'TEACHER' && effectiveRole !== 'MANAGER') {
    return (
      <AccessRestrictedRedirect
        to="/dashboard"
        title="Paper Builder Access Limited"
        message="Only School Admin, Principal, Manager, and class teachers can create question papers."
      />
    )
  }
  return children
}

function TimetableRoute() {
  const { effectiveRole } = useAuth()
  if (effectiveRole === 'TEACHER') {
    return <TeacherTimetablePage />
  }
  return <TimetablePage />
}

function App() {
  const { loading } = useAuth()

  // Signal React app readiness to bootstrap loader - clears fallback timer
  useEffect(() => {
    window.reactAppReady = true
    window.dispatchEvent(new Event('reactReady'))
    console.log('✅ React app ready - bootstrap loader cleared')
  }, [])

  if (loading) {
    return <LoadingSpinner />
  }

  return (
    <ErrorBoundary>
      <Suspense fallback={<LoadingSpinner />}>
        <Routes>
          {/* Public routes */}
          <Route path="/login" element={<LoginPage />} />

          {/* Password reset public routes */}
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          {/* Parent self-registration (public, invite-code based) */}
          <Route path="/parent/register" element={<ParentRegisterPage />} />

          {/* Protected routes */}
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <Layout />
              </ProtectedRoute>
            }
          >
            <Route index element={<RootRedirect />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="dashboard" element={<SchoolRoute><DashboardRouter /></SchoolRoute>} />

            {/* Attendance */}
            {/* CaptureReviewPage (OCR register) removed 2026-05-13 — /attendance now redirects to manual-entry */}
            <Route path="attendance" element={<Navigate to="/attendance/manual-entry" replace />} />
            <Route path="attendance/review/:id" element={<Navigate to="/attendance/manual-entry" replace />} />
            <Route path="attendance/register" element={<SchoolRoute><ModuleRoute module="attendance"><StudentDataRoute><AttendanceRecordsPage /></StudentDataRoute></ModuleRoute></SchoolRoute>} />
            <Route path="attendance/manual-entry" element={<SchoolRoute><ModuleRoute module="attendance"><StudentDataRoute><ManualEntryPage /></StudentDataRoute></ModuleRoute></SchoolRoute>} />
            <Route path="attendance/anomalies" element={<SchoolRoute><ModuleRoute module="attendance"><AdminPrincipalRoute><AnomaliesPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="attendance/at-risk" element={<SchoolRoute><ModuleRoute module="attendance"><AdminPrincipalRoute><AtRiskStudentsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />

            {/* Face Attendance (camera-based) — Group Photo capture and Live Mobile
                capture are both unconditionally available to every school (confirmed
                product decision) — no enable/disable gate for either, just normal
                auth/school-scoping like every other module. */}
            <Route path="face-attendance" element={<SchoolRoute><AdminPrincipalRoute><FaceAttendancePage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="face-attendance/review/:sessionId" element={<SchoolRoute><AdminPrincipalRoute><FaceReviewPage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="face-attendance/enrollment" element={<SchoolRoute><AdminPrincipalRoute><FaceEnrollmentPage /></AdminPrincipalRoute></SchoolRoute>} />

            {/* Old standalone Live Mobile route — Mobile Capture is now a tab on the
                main page, not a disconnected page. Redirect rather than remove so
                existing bookmarks/deep links (the whole point of Live Mobile capture
                being a phone-friendly gate-side tool) keep working. */}
            <Route path="face-attendance/live-capture" element={<Navigate to="/face-attendance?tab=mobile" replace />} />

            {/* Face Attendance — Live Mobile capture bulk re-enrollment queue (design
                doc §10 backlog). No AdminPrincipalRoute: it calls the same enroll/
                embedding path, gated by CanConfirmAttendance (admin OR teacher), not
                admin-only. */}
            <Route path="face-attendance/bulk-enrollment" element={<SchoolRoute><AdminPrincipalRoute><FaceBulkEnrollmentPage /></AdminPrincipalRoute></SchoolRoute>} />

            {/* Face Attendance — Fixed Camera capture, fixed on-prem camera. Admin-only
                management pages (matches IsSchoolAdmin backend gate) — no enable/disable
                gate; they show their own empty state when no device is registered. */}
            <Route path="face-attendance/devices" element={<SchoolRoute><AdminPrincipalRoute><FaceDevicesPage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="face-attendance/auto-camera/:deviceId" element={<SchoolRoute><AdminPrincipalRoute><FaceAutoCameraPage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="face-attendance/live-events" element={<SchoolRoute><AdminPrincipalRoute><FaceLiveEventsPage /></AdminPrincipalRoute></SchoolRoute>} />

            {/* Redirects from old routes */}
            <Route path="attendance/upload" element={<Navigate to="/attendance/manual-entry" replace />} />
            <Route path="attendance/review" element={<Navigate to="/attendance/manual-entry" replace />} />
            <Route path="attendance/records" element={<Navigate to="/attendance/register" replace />} />
            <Route path="settings" element={<SchoolRoute><AdminPrincipalRoute><SettingsPage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="school-setup" element={<SchoolRoute><AdminPrincipalRoute><SchoolSetupPage /></AdminPrincipalRoute></SchoolRoute>} />
            <Route path="accuracy" element={<Navigate to="/attendance?tab=analytics" replace />} />

            <Route path="students" element={<SchoolRoute><ModuleRoute module="students"><ManagerRestrictedRoute><ManagementRoute teacherAllowed><StudentsPage /></ManagementRoute></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="students/:id" element={<SchoolRoute><ModuleRoute module="students"><ManagerRestrictedRoute><ManagementRoute teacherAllowed><StudentProfilePage /></ManagementRoute></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="students/deleted" element={<SchoolRoute><ModuleRoute module="students"><AdminPrincipalRoute><DeletedStudentsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="students/risk-score" element={<SchoolRoute><ModuleRoute module="students"><AdminPrincipalRoute><StudentRiskScorePage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="classes" element={<SchoolRoute><ModuleRoute module="students"><ManagementRoute teacherAllowed><ClassesGradesPage /></ManagementRoute></ModuleRoute></SchoolRoute>} />

            {/* HR routes -- admin-only (matches nav's !isStaffLevel: only SCHOOL_ADMIN/
                PRINCIPAL see these links, so STAFF/TEACHER/MANAGER/FINANCE_MANAGER/DRIVER
                all need blocking here, not just MANAGER). */}
            <Route path="hr" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><HRDashboardPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/staff" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><StaffDirectoryPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/staff/new" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><StaffFormPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/staff/:id/edit" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><StaffFormPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/departments" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><DepartmentsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/salary" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><SalaryManagementPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/payroll" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><PayrollPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            {/* hr/leave, hr/attendance, hr/self-service stay unguarded --
                self-service tier (own leave/attendance/payslip only, enforced backend-side) */}
            <Route path="hr/leave" element={<SchoolRoute><ModuleRoute module="hr"><LeaveManagementPage /></ModuleRoute></SchoolRoute>} />
            <Route path="hr/attendance" element={<SchoolRoute><ModuleRoute module="hr"><StaffAttendancePage /></ModuleRoute></SchoolRoute>} />
            <Route path="hr/self-service" element={<SchoolRoute><ModuleRoute module="hr"><SelfServicePage /></ModuleRoute></SchoolRoute>} />
            <Route path="hr/appraisals" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><PerformanceAppraisalPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/documents" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><StaffDocumentsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/letters" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><LetterComposerPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hr/risk" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><StaffRiskPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            {/* Any staff member may open it; the server answers 404 to anyone not on the report. */}
            <Route path="my-performance" element={<SchoolRoute><ModuleRoute module="hr"><MyPerformancePage /></ModuleRoute></SchoolRoute>} />
            <Route path="hr/teacher-performance" element={<SchoolRoute><ModuleRoute module="hr"><AdminPrincipalRoute><TeacherPerformancePage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />

            {/* Academics routes */}
            <Route path="academics/subjects" element={<SchoolRoute><ModuleRoute module="academics"><ManagementRoute><SubjectsPage /></ManagementRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/timetable" element={<SchoolRoute><ModuleRoute module="academics"><StaffRestrictedRoute><TimetableRoute /></StaffRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/exam-schedule" element={<SchoolRoute><ModuleRoute module="examinations"><StaffRestrictedRoute><TeacherExamSchedule /></StaffRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/analytics" element={<SchoolRoute><ModuleRoute module="academics"><AdminPrincipalRoute><AcademicsAnalyticsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/academic-risk" element={<SchoolRoute><ModuleRoute module="examinations"><AdminPrincipalRoute><AcademicRiskPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/calendar" element={<SchoolRoute><ModuleRoute module="academics"><ManagementRoute><AcademicCalendarPage /></ManagementRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/sessions" element={<SchoolRoute><ModuleRoute module="academics"><ManagementRoute><AcademicYearsPage /></ManagementRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/promotion" element={<SchoolRoute><ModuleRoute module="academics"><PromotionRoute><PromotionPage /></PromotionRoute></ModuleRoute></SchoolRoute>} />
            <Route path="assessments" element={<SchoolRoute><ModuleRoute module="examinations"><AssessmentAccessRoute><AssessmentsPage /></AssessmentAccessRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/exam-types" element={<SchoolRoute><ModuleRoute module="examinations"><AssessmentManageRoute><ExamTypesPage /></AssessmentManageRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/exams" element={<SchoolRoute><ModuleRoute module="examinations"><AssessmentManageRoute><ExamsPage /></AssessmentManageRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/marks-entry" element={<SchoolRoute><ModuleRoute module="examinations"><AssessmentAccessRoute><MarksEntryPage /></AssessmentAccessRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/results" element={<SchoolRoute><ModuleRoute module="examinations"><ExamResultsRoute><ResultsPage /></ExamResultsRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/report-cards" element={<SchoolRoute><ModuleRoute module="examinations"><ExamResultsRoute><ReportCardPage /></ExamResultsRoute></ModuleRoute></SchoolRoute>} />
            {/* Grade Scale: admin-only (matches nav's isSchoolAdminNav) -- backend
                (IsSchoolAdmin, no read fallback) already enforces this, AssessmentManageRoute
                was too loose (only blocked TEACHER/STAFF, let MANAGER/FINANCE_MANAGER/DRIVER through). */}
            <Route path="academics/grade-scale" element={<SchoolRoute><ModuleRoute module="examinations"><AdminPrincipalRoute><GradeScalePage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/paper-builder" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><QuestionPaperBuilderPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="academics/papers" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><ExamPapersPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="academics/papers/from-word" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><WordPaperPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="examinations/papers/:paperId" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><QuestionPaperBuilderPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="academics/papers/:paperId/responses" element={<SchoolRoute><ModuleRoute module="examinations"><StudentResponsePage /></ModuleRoute></SchoolRoute>} />
            <Route path="academics/worksheets" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><WorksheetsPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="academics/worksheets/:worksheetId" element={<SchoolRoute><CapabilityRoute module="examinations" capability="paper_builder"><PaperBuilderRoute><WorksheetBuilderPage /></PaperBuilderRoute></CapabilityRoute></SchoolRoute>} />
            <Route path="academics/curriculum-coverage" element={<SchoolRoute><ModuleRoute module="examinations"><ManagerRestrictedRoute><StaffRestrictedRoute><CurriculumCoveragePage /></StaffRestrictedRoute></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/questions" element={<SchoolRoute><ModuleRoute module="examinations"><StaffRestrictedRoute><QuestionsPage /></StaffRestrictedRoute></ModuleRoute></SchoolRoute>} />

            {/* Classes (legacy /grades redirects) */}
            <Route path="grades" element={<Navigate to="/classes" replace />} />

            {/* Notifications */}
            <Route path="notifications" element={<InboxRoute><ModuleRoute module="notifications"><NotificationsPage /></ModuleRoute></InboxRoute>} />

            {/* Messaging */}
            <Route path="messages" element={<MessagesPage />} />

            {/* User Guide - available to all authenticated users */}
            <Route path="guide" element={<UserGuidePage />} />

            {/* Finance routes */}
            <Route path="finance" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute><FinanceDashboardPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/fees" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute><FeeOverviewPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/fees/collect" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute collectOnly><FeeCollectPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/fees/setup" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute adminOnly><FeeSetupPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/income" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute><OtherIncomePage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/accounts" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute><AccountsPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/expenses" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute><ExpensesPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            <Route path="finance/reports" element={<Navigate to="/finance" replace />} />
            <Route path="finance/discounts" element={<SchoolRoute><ModuleRoute module="finance"><FinanceRoute adminOnly><DiscountsPage /></FinanceRoute></ModuleRoute></SchoolRoute>} />
            {/* PaymentGatewayPage route removed 2026-05-13 — payment gateway integration discontinued */}

            {/* Parent Portal routes */}
            <Route path="parent/dashboard" element={<ParentRoute><ParentDashboard /></ParentRoute>} />
            <Route path="parent/children/:studentId" element={<ParentRoute><ChildOverview /></ParentRoute>} />
            <Route path="parent/children/:studentId/attendance" element={<ParentRoute><ChildAttendance /></ParentRoute>} />
            <Route path="parent/children/:studentId/fees" element={<ParentRoute><ChildFees /></ParentRoute>} />
            <Route path="parent/children/:studentId/timetable" element={<ParentRoute><ChildTimetable /></ParentRoute>} />
            <Route path="parent/children/:studentId/library" element={<ParentRoute><ChildLibrary /></ParentRoute>} />
            <Route path="parent/children/:studentId/transport" element={<ParentRoute><ChildTransport /></ParentRoute>} />
            <Route path="parent/children/:studentId/exam-schedule" element={<ParentRoute><ChildExamSchedule /></ParentRoute>} />
            <Route path="parent/children/:studentId/results" element={<ParentRoute><ChildExamResults /></ParentRoute>} />
            <Route path="parent/children/:studentId/report" element={<ParentRoute><ChildReport /></ParentRoute>} />
            <Route path="parent/leave" element={<ParentRoute><LeaveApplication /></ParentRoute>} />
            <Route path="parent/messages" element={<ParentRoute><ParentMessages /></ParentRoute>} />
            <Route path="parent/payment-result" element={<ParentRoute><PaymentResultPage /></ParentRoute>} />

            {/* LMS routes */}
            <Route path="academics/curriculum" element={<SchoolRoute><ModuleRoute module="lms"><LmsRoute><CurriculumPage /></LmsRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/lesson-plans" element={<SchoolRoute><ModuleRoute module="lms"><ManagerRestrictedRoute><LmsRoute><LessonPlansPage /></LmsRoute></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/assignments" element={<SchoolRoute><ModuleRoute module="lms"><LmsRoute><AssignmentsPage /></LmsRoute></ModuleRoute></SchoolRoute>} />
            <Route path="academics/assignments/:id/submissions" element={<SchoolRoute><ModuleRoute module="lms"><LmsRoute><SubmissionReviewPage /></LmsRoute></ModuleRoute></SchoolRoute>} />

            {/* Student Portal routes */}
            <Route path="student/dashboard" element={<StudentRoute><StudentDashboard /></StudentRoute>} />
            <Route path="student/attendance" element={<StudentRoute><StudentAttendance /></StudentRoute>} />
            <Route path="student/fees" element={<StudentRoute><StudentFees /></StudentRoute>} />
            <Route path="student/timetable" element={<StudentRoute><StudentTimetable /></StudentRoute>} />
            <Route path="student/library" element={<StudentRoute><StudentLibrary /></StudentRoute>} />
            <Route path="student/transport" element={<StudentRoute><StudentTransport /></StudentRoute>} />
            <Route path="student/exam-schedule" element={<StudentRoute><StudentExamSchedule /></StudentRoute>} />
            <Route path="student/results" element={<StudentRoute><StudentResults /></StudentRoute>} />
            <Route path="student/report" element={<StudentRoute><StudentReport /></StudentRoute>} />
            <Route path="student/assignments" element={<StudentRoute><StudentAssignments /></StudentRoute>} />
            <Route path="student/profile" element={<StudentRoute><StudentProfileView /></StudentRoute>} />
            <Route path="student/study-helper" element={<StudentRoute><StudentStudyHelper /></StudentRoute>} />

            {/* Hostel routes */}
            <Route path="hostel" element={<SchoolRoute><ModuleRoute module="hostel"><AdminPrincipalRoute><HostelDashboard /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hostel/rooms" element={<SchoolRoute><ModuleRoute module="hostel"><AdminPrincipalRoute><HostelRoomsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hostel/allocations" element={<SchoolRoute><ModuleRoute module="hostel"><AdminPrincipalRoute><HostelAllocationsPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="hostel/gate-passes" element={<SchoolRoute><ModuleRoute module="hostel"><AdminPrincipalRoute><GatePassesPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />

            {/* Transport routes */}
            <Route path="transport" element={<SchoolRoute><ModuleRoute module="transport"><ManagerRestrictedRoute><TransportDashboard /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="transport/routes" element={<SchoolRoute><ModuleRoute module="transport"><ManagerRestrictedRoute><RoutesPage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="transport/vehicles" element={<SchoolRoute><ModuleRoute module="transport"><ManagerRestrictedRoute><VehiclesPage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="transport/assignments" element={<SchoolRoute><ModuleRoute module="transport"><ManagerRestrictedRoute><TransportAssignmentsPage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="transport/attendance" element={<SchoolRoute><ModuleRoute module="transport"><ManagerRestrictedRoute><TransportAttendancePage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />

            {/* Library routes */}
            <Route path="library" element={<SchoolRoute><ModuleRoute module="library"><ManagerRestrictedRoute><LibraryDashboard /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="library/catalog" element={<SchoolRoute><ModuleRoute module="library"><ManagerRestrictedRoute><BookCatalogPage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="library/issues" element={<SchoolRoute><ModuleRoute module="library"><ManagerRestrictedRoute><BookIssuePage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />
            <Route path="library/overdue" element={<SchoolRoute><ModuleRoute module="library"><ManagerRestrictedRoute><OverdueBooksPage /></ManagerRestrictedRoute></ModuleRoute></SchoolRoute>} />

            {/* Inventory routes */}
            <Route path="inventory" element={<SchoolRoute><ModuleRoute module="inventory"><InventoryRoute><InventoryDashboard /></InventoryRoute></ModuleRoute></SchoolRoute>} />
            <Route path="inventory/items" element={<SchoolRoute><ModuleRoute module="inventory"><InventoryRoute><InventoryItemsPage /></InventoryRoute></ModuleRoute></SchoolRoute>} />
            <Route path="inventory/transactions" element={<SchoolRoute><ModuleRoute module="inventory"><InventoryRoute><StockTransactionsPage /></InventoryRoute></ModuleRoute></SchoolRoute>} />
            <Route path="inventory/assignments" element={<SchoolRoute><ModuleRoute module="inventory"><InventoryRoute assignmentsOnly><ItemAssignmentsPage /></InventoryRoute></ModuleRoute></SchoolRoute>} />
            <Route path="inventory/reorder-prediction" element={<SchoolRoute><ModuleRoute module="inventory"><InventoryRoute><ReorderPredictionPage /></InventoryRoute></ModuleRoute></SchoolRoute>} />

            {/* Admissions routes */}
            {/* Admissions -- admin-only, matches nav's !isStaffLevel */}
            <Route path="admissions" element={<SchoolRoute><ModuleRoute module="admissions"><AdminPrincipalRoute><EnquiriesPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="admissions/new" element={<SchoolRoute><ModuleRoute module="admissions"><AdminPrincipalRoute><EnquiryForm /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="admissions/:id/edit" element={<SchoolRoute><ModuleRoute module="admissions"><AdminPrincipalRoute><EnquiryForm /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />
            <Route path="admissions/conversion-likelihood" element={<SchoolRoute><ModuleRoute module="admissions"><AdminPrincipalRoute><ConversionLikelihoodPage /></AdminPrincipalRoute></ModuleRoute></SchoolRoute>} />

            {/* Super Admin routes */}
            <Route
              path="admin"
              element={
                <ProtectedRoute requireSuperAdmin>
                  <SuperAdminDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="aura-insights"
              element={
                <ProtectedRoute>
                  <AuraInsightsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="admin/brochure"
              element={
                <ProtectedRoute requireSuperAdmin>
                  <BrochurePage />
                </ProtectedRoute>
              }
            />
          </Route>

          {/* Catch-all redirect */}
          <Route path="*" element={<RootRedirect />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  )
}

export default App
