# Frontend Components & Architecture

## Tech Stack
- **React 18.3** + **Vite 6.0** (NOT Next.js — no SSR, client-side routing only)
- **Tailwind CSS 3.4** — utility classes, no custom CSS
- **React Query 5.60** (@tanstack/react-query) — server state management
- **React Router 7.1** — client-side routing
- **Axios 1.7** — HTTP client

## Standalone Landing App

In addition to the authenticated ERP frontend in `frontend/src/`, the repo includes a separate marketing site at `frontend/apps/educationai-landing-astro`.

- **App.tsx** — single-page marketing experience with hero, feature tour, AI section, trust/security section, testimonials, CTA, and demo/contact dialog
- **mainAppMetrics.ts** — optional fetch layer for public metric cards. Accepts backend payload variants like `schools`, `total_schools`, `students_count`, `countries_count`, and falls back to static display values when unavailable
- **public/** — static dashboard screenshots shown in the marketing site
- **README.md** — local run/build instructions and landing-specific env vars

This app does not reuse the main ERP router/layout stack and should be treated as a separate deployable frontend surface.

## Shared Components (src/components/)

### Layout.jsx
Main layout wrapper for all authenticated routes. Contains:
- **Header**: SchoolSwitcher, AcademicYearSwitcher, NotificationBell, TaskDrawer button, user profile menu, logout
- **Sidebar**: Role-based navigation menu with module availability checks, collapsible sections, active state highlighting
- **Content**: `<Outlet/>` renders page content
- Navigation sections: Attendance, Students, Academics, Finance (includes Accounts link at /finance/accounts), HR, Sessions, Admissions, Hostel, Transport, Library, Inventory, Messages, Settings
- Standalone "My Leave" nav item (`/hr/leave`) shown for TEACHER when the HR module is enabled — routes into `LeaveManagementPage.jsx`'s self-service mode
- `studentNavGroups` (STUDENT role) includes Library and Transport items (`/student/library`, `/student/transport`)

### SchoolSwitcher.jsx
Dropdown for switching active school. Reads from `useAuth().schools`. Calls `POST /api/auth/switch-school/`. Triggers page reload on switch.

### AcademicYearSwitcher.jsx
Dropdown for switching active academic year. Reads from `useAcademicYear()` context. Stored per-school in localStorage (`active_academic_year_{schoolId}`).

### NotificationBell.jsx
Bell icon with unread count badge. Polls `GET /api/notifications/unread-count/` every 30s. Dropdown shows 8 most recent notifications with mark-read on click, mark-all-read button. Bounce animation (3s) when new notifications arrive. Links to /notifications.

### Toast.jsx
Toast notification system with context provider.
- Methods: `showError()`, `showSuccess()`, `showWarning()`, `addToast()`
- Auto-dismissal with configurable duration
- Access via `useToast()` hook

### TaskDrawer.jsx
Sliding drawer showing background task progress. Uses BackgroundTaskContext. Shows task type, status, progress. Auto-polls status every 3 seconds.

### LoadingSpinner.jsx
Reusable spinner component used as Suspense fallback.

### AI Chat Widgets
All AI chat widgets support multi-round tool calling (LLM calls multiple tools per query) and conversation history on the backend. Send `{message}` via POST, receive `{response}`.

- **FinanceChatWidget.jsx** — Collapsible AI chat for finance queries. 18 tools: fee collection, expenses, scholarships, discounts, defaulters, payment methods, trends, etc. Calls `POST /api/finance/ai-chat/`
- **AcademicsChatWidget.jsx** — AI chat for timetable & academics. 13 tools: schedules, workload, quality scores, substitutes, curriculum gaps, conflict resolution, room usage, etc. Calls `POST /api/academics/ai-chat/`
- **CommunicationChatWidget.jsx** — AI chat for parent communication. 15 tools: student info, attendance, fees, exam results, assignments, transport, leave requests, etc. Calls `POST /api/notifications/ai-chat/`
- **StudentStudyHelper.jsx** — AI study assistant (student portal). Hybrid: free-form study help + 8 data tools (marks, assignments, topics, attendance, exams, materials, grade targets, feedback). Calls `POST /api/students/portal/study-helper/`

### Dashboard Widgets
- **SessionHealthWidget.jsx** — Session health metrics. Calls `GET /api/sessions/health/`
- **AttendanceRiskWidget.jsx** — At-risk students. Calls `GET /api/sessions/attendance-risk/`
- **SchoolCompletionWidget.jsx** — School setup completion timeline with per-module progress. Calls `GET /api/schools/completion/` via `schoolsApi.getCompletion()`
- **AIInsightsCard.jsx** — Cross-module AI insights card on admin dashboard. Shows top 10 actionable insights (alerts, warnings, info) from attendance, finance, academics, HR. Color-coded by type with action links. Calls `GET /api/tasks/ai-insights/` via `tasksApi.getAIInsights()`

### Shared Dashboard Components (src/components/dashboard/)
Reusable components created during the dashboard redesign. Used across all role-specific dashboards.

- **StatCard.jsx** — Reusable KPI card with icon, large value, subtitle, color theming (sky, green, red, amber, blue, purple, orange, gray), loading skeleton, optional Link wrapper. Props: `{ label, value, subtitle, icon, color, href, loading }`
- **QuickActionGrid.jsx** — Grid of icon action buttons with optional badge counts. 2-col on mobile, 3-col on sm+. Props: `{ actions: [{label, href, icon, color, badge}] }`
- **NotificationsFeed.jsx** — Self-contained notification list component. Fetches `notificationsApi.getMyNotifications({limit})` via React Query. Shows time-ago formatting, unread indicators (blue dot), "View All Notifications" link. Props: `{ limit }`
- **ModuleHealthCard.jsx** — Compact module status card with metric, status dot (green/yellow/red/gray), optional Link wrapper, loading skeleton. Used in admin dashboard Module Health Grid. Props: `{ icon, label, metric, metricLabel, status, href, loading }`

### AI Accuracy Dashboard Cards (in CaptureReviewPage.jsx)
- **Threshold Configuration Card** — Displays current per-school AI thresholds (fuzzy match, confidence, etc.), auto-tune toggle, last tuned date, history. Calls `GET/POST threshold_status/`, `tune_thresholds/`
- **Pipeline Configuration Card** — Primary provider selector (Google Vision / Groq Vision / Tesseract), fallback chain, multi-pipeline voting toggle. Pipeline badge on reviewed uploads.
- **Drift Monitor Card** — Line chart of daily accuracy with red dots for drift events. Alert banner when active drift detected. Calls `GET drift_history/`

### Attendance Anomaly Components (AnomaliesPage.jsx)
- **AnomaliesPage.jsx** — Full page at `/attendance/anomalies`. Filter bar (type, severity, resolved toggle), table with Date/Class/Description/Severity/Status/Actions columns. Severity badges: HIGH=red, MEDIUM=amber, LOW=blue. Resolve dialog with notes input. Calls `GET anomalies/`, `POST anomalies/{id}/resolve/`

### Role-Specific Dashboards (src/pages/)
The `/dashboard` route renders **DashboardRouter.jsx** which switches on `effectiveRole`:

- **DashboardRouter.jsx** — Switcher component. Lazy-loads role-specific dashboards, eagerly imports DashboardPage (most common).
- **admin-dashboard/AdminDashboard.jsx** — SCHOOL_ADMIN and PRINCIPAL home (one page for both since 2026-12-01). Module cards and quick actions come from `components/dashboard/moduleCards.js` (`buildModuleCards`, `buildQuickActions`; the principal gets Lesson Plans, Examinations, Classes). Every quick-action href is checked against App.jsx routes by `components/dashboard/__tests__/moduleCards.test.jsx`.
- **DashboardPage.jsx** — the `default` case only (roles without their own dashboard, e.g. a super admin with no school role). Uses the same `moduleCards.js` helpers. Still exports `icons` and `AIInsightsCard`, which AdminDashboard imports.
- **TeacherDashboard.jsx** (src/pages/teacher/) — 4 StatCards (Classes Today with "Now: Subject" subtitle, Attendance to Mark, Pending Grading, Upcoming Exams), enhanced timetable with current period highlighting (sky-blue bg + "Now" badge), Exams & Marks Entry section with "Enter Marks" links, Lesson Plans This Week with progress bar (completed/published/draft counts), QuickActionGrid, NotificationsFeed. All sections module-gated.
- **ManagerDashboard.jsx** — 6 HR KPI StatCards (2 rows of 3: Total Staff, On Leave, Pending Leave, Staff Present %, Payroll This Month, Payslip Status) + 4 content KPI StatCards (Lesson Plans, Active Assignments, Question Bank, Exam Papers — count-only queries against existing LMS/exam-content list endpoints), department breakdown with horizontal bar chart, pending leave requests with inline Approve/Reject buttons (useMutation), top absentees table, payroll overview (basic + allowances + deductions = net), QuickActionGrid (HR + content links), NotificationsFeed.
- **FinanceManagerDashboard.jsx** — 4 enhanced StatCards, fee collection by class table (color-coded rates: green ≥80%, yellow ≥50%, red <50%), recent transactions list (credit/debit formatting), overdue fees list, income vs expense visual bars with net balance, per-account balances with type badges, QuickActionGrid, NotificationsFeed.
- **StaffDashboard.jsx** (src/pages/staff/) — Resolves myStaffId via `hrApi.getStaff({user: userId})`. 4 StatCards (Attendance This Month, Leave Balance, Last Salary, Notifications), mini attendance calendar grid with color-coded days (present=green, absent=red, leave=amber, today=ring), leave balance breakdown per type, recent payslips with status badges, assigned inventory items, NotificationsFeed.
- **StudentDashboard.jsx** (src/pages/student/) — Welcome card with gradient, 4 stat cards (Attendance, Fee Due, Assignments, Last Exam Score from `studentPortalApi.getExamResults`), two-column layout: timetable with current period highlighting, assignments with urgency indicators, recent exam results with percentage badges (left); quick links (6 items), NotificationsFeed (right).
- **ParentDashboard.jsx** (src/pages/parent/) — Per-child cards with `getChildOverview()` data: attendance rate, fees due (PKR amount), last exam %, today's status (Present/Absent/Late). Per-child action buttons (Attendance, Fees, Results, Timetable, Apply Leave). Shared QuickActionGrid + NotificationsFeed. Loading skeletons per child card.

### Attendance Components
- **CaptureReviewPage.jsx** — Main OCR attendance operations page at `/attendance` with tabs: Upload, Pending Review, Analytics, Configuration.
- **UploadTab** (in CaptureReviewPage.jsx) — Register image OCR upload flow with class/date and image pipeline controls.
- **PendingReviewTab** (in CaptureReviewPage.jsx) — Lists pending uploads and opens inline review details for confirmation.
- **AnalyticsTab** (src/components/attendance/AnalyticsTab.jsx) — AI accuracy metrics, trend table, and OCR error insights from `accuracy_stats/`.
- **ConfigurationTab** (src/components/attendance/ConfigurationTab.jsx) — Mark mapping + register layout configuration from school settings APIs.
- **ManualEntryPage.jsx** — Separate route at `/attendance/manual-entry` for manual attendance capture; writes to AttendanceRecord source MANUAL.
- **AttendanceRecordsPage.jsx** — Separate route at `/attendance/register` showing the consolidated register table from AttendanceRecord.

### Modals
- **BatchConvertModal.jsx** — Batch convert admission enquiries to students. Calls `POST /api/admissions/enquiries/batch-convert/`
- **TransferModal.jsx** — Transfer funds between accounts. Calls `POST /api/finance/transfers/`

## Fee Collection Sub-components (src/pages/fee-collection/)
Complex page broken into:
- **FeeFilters.jsx** — Filter controls (month, year, class, status). Class/status filters apply client-side (no backend call)
- **FeeSummaryCards.jsx** — KPI cards (Total Students, Total Payable, Received, Balance, Collection Rate) with per-class breakdown lines. Summary from backend `fee_summary/` endpoint (not client-side computed). Also exports **ClassBreakdown** component for detailed class table with expandable student rows
- **FeeCharts.jsx** — Recharts visualizations (class-wise bar chart, status donut)
- **FeeTable.jsx** — Table with inline editing (Total Payable, Received, Prev Bal), bulk selection, sort by class/roll
- **FeeModals.jsx** — Multiple modals: CreateSingleFeeModal (auto-fills amount from fee structure via `resolve_amount`, conditional payment fields when amount_paid > 0, duplicate conflict strategy selector: skip/update/delete_recreate, searchable student dropdown), GenerateModal (thin modal wrapper around shared fee-generation surface), FeeStructureModal (per-type fee tabs, confirmation review), PaymentModal, IncomeModal, StudentFeeModal
- **FeeGenerationSurface.jsx** — Shared fee-generation UI used by both Fee Setup and Fee Collect. Handles monthly vs annual switching, preview via `preview_generation`, category selection, conflict strategy, review state, result messaging, and responsive modal/inline presentation.
- **BulkActionsBar.jsx** — Bulk action toolbar with payment method selector, account picker, "Pay Full" button (sets each student's paid amount = their total payable in one click), confirmation dialogs
- **FeeSetupPage.jsx** — Dedicated 3-tab fee configuration page:
  - **Tab 1: Fee Structures** — By Class mode (fee amount per class for each fee type) and By Student mode (per-student overrides with blue highlight). Both have confirmation review step before saving.
  - **Tab 2: Generate Records** — Uses the shared fee-generation surface for monthly and annual generation, including live preview, category selection, conflict strategy, and confirmation flow. Also includes Create Single Fee Record modal, backed by `generate_single`, with structure-derived amount and duplicate conflict options (`skip`, `update`, `delete_recreate`).
  - **Tab 3: Student Discounts** — Select class to see students with columns: Roll, Name, Base Fee, Discount/Scholarship (badge), Effective Fee, Action. Per-student assign/remove modals (toggle discount vs scholarship, dropdown selection with value preview). Bulk assign button to apply one discount/scholarship to all students in class. Uses `discountApi` (getDiscounts, getScholarships, getStudentDiscounts, assignDiscount, bulkAssign, removeStudentDiscount).
- **useFeeSetup.js** — Custom hook for FeeSetupPage: fetches classes, all fee structures, class students, class fee structures, and active accounts. Provides bulkFeeMutation, bulkStudentFeeMutation, generateMutation, generateAnnualMutation, and createFeePaymentMutation for structure-based single fee generation.
- **useFeeOverview.js** — Custom hook for FeeOverviewPage: fetches backend `fee_summary/` for stat cards + individual fee-payments for ClassBreakdown drill-down. No mutations.
- **useFeeCollection.js** — Custom hook for FeeCollectPage: fetches backend `fee_summary/` (filter-aware) for stat cards, individual fee-payments for table, active accounts, and all payment mutations (generate, pay, bulk update/delete, structure-based single create, inline patch updates). Invalidates `feeSummary` cache on every mutation.
- **useFeeData.js** — Legacy hook (deprecated): single fetch per month/year/feeType, client-side class/status filtering via `useMemo`, client-side summary computation. Replaced by useFeeOverview/useFeeCollection + backend fee_summary endpoint
- **feeExport.js** — Fee Collection PDF export utility. Generates branded report with school logo/header, summary + class summary tables, class-sectioned student detail tables (Roll, Student, Fee Breakdown, Total Payable, Received, Balance, Remarks), per-class subtotal rows, class-teacher signature area after each class section, principal signature at final footer, and footer metadata (prepared date + page number).

## Reusable Components (src/components/)
- **ClassSelector.jsx** — Reusable class dropdown. Uses `useClasses()` hook for data fetching/caching. Props: value, onChange, placeholder, showAllOption, allOptionLabel, className, disabled, required, classes (external override), schoolId. Displays `name - section` format
- **SubjectSelector.jsx** — Reusable subject dropdown. Uses `useSubjects()` hook for data fetching/caching. Same prop interface as ClassSelector. Displays subject name
- **RTLWrapper.jsx** — Wraps content with `dir="rtl"` for RTL languages (ur, ar, sd, ps). Exports `isRTLLanguage()` helper
- **SearchableSelect.jsx** — Zero-dependency searchable dropdown. Text-input filtering, keyboard navigation (Arrow keys, Enter, Escape), click-outside close, loading/disabled/clear states. Used in CreateSingleFeeModal for student selection
- **RichTextEditor.jsx** — TipTap-based rich text editor (bold/italic/lists/tables, inline LaTeX via KaTeX, per-question language/RTL selector). Optional **Diagram Mode** (`diagram` prop: `{ imageUrl, targetLabel, onInsert(file), onRemove }`) lets a user draw or paste a figure via `DiagramCanvas.jsx`. Shared by the exam Paper Builder (`QuestionSlotEditor.jsx`) and, as of 2026-09, the Worksheet builder (`WorksheetBuilderPage.jsx`) — both attach the diagram via the same question-scoped `POST /questions/{id}/diagram/` endpoint
- **kuickpay/KuickpayPayGuide.jsx** — Interactive "how to pay a Kuickpay bill" guide: way to pay (bank app / wallet / ATM / cash counter) → bank → numbered steps, English and Urdu (RTL). Props: `consumerNumber` (real number with Copy; empty shows the masked sample `33690xxxxxxx`), `amount`, `lang` (`en`|`ur`), `className`. Remembers the last bank in `localStorage`. Data: `src/data/kuickpayPayGuide.json` (copied to `mobile/constants/`; a test fails if they differ); rules in `kuickpay/payGuide.js`. No app context, React Query or API, because the landing site imports it as an island (`FeePayments.astro`, `/pay`, `/ur/pay`). Opened in a modal from `KuickpayBillCard.jsx` ("How to pay"). Plan and research: `docs/KUICKPAY_PAY_GUIDE_PLAN.md`
- **DiagramCanvas.jsx** — Draw-or-paste-image panel opened by `RichTextEditor`'s Diagram Mode toggle; upload-agnostic, hands the picked file back to the caller via `onInsert(file)`

## Custom Hooks (src/hooks/)
- **useClasses.js** — Fetches and caches classes via `classesApi.getClasses()`. Returns `{ classes, isLoading, error }`
- **useSubjects.js** — Fetches and caches subjects via `academicsApi.getSubjects()`. Returns `{ subjects, isLoading, error }`

## Utility Files
- **studentExport.js** — PDF/PNG export for student lists
- **gradePresets.js** — Pakistani grade levels (Playgroup through Class 10)

---

## Contexts (src/contexts/)

### AuthContext.jsx — `useAuth()`
Manages authentication state globally.
- **State**: user, tokens (localStorage), activeSchool, schools list
- **Methods**: login(username, password), logout(), switchSchool(schoolId), isModuleEnabled(module), getAllowableRoles()
- **Token storage**: `access_token`, `refresh_token`, `active_school_id` in localStorage
- **Interceptor**: Axios request interceptor adds `Authorization: Bearer {token}` + `X-School-ID` header. Response interceptor handles 401 → refresh token → retry.
- **Roles**: SUPER_ADMIN, SCHOOL_ADMIN, PRINCIPAL, MANAGER, TEACHER, STAFF, DRIVER, PARENT, STUDENT

### AcademicYearContext.jsx — `useAcademicYear()`
Manages academic year selection per school.
- **State**: academicYears list, activeAcademicYear, terms, currentTerm
- **Storage**: `active_academic_year_{schoolId}` in localStorage
- **Logic**: Fetches years on school change, detects current term by date range
- **Methods**: setActiveAcademicYear(id)

### BackgroundTaskContext.jsx — `useBackgroundTasks()`
Tracks long-running Celery tasks.
- **State**: tasks list, polling status
- **Features**: Auto-polling every 3s while tasks active, toast on completion/failure, React Query invalidation on success
- **Task types**: REPORT_GENERATION, PAYSLIP_GENERATION, TIMETABLE_GENERATION, FEE_GENERATION, BULK_PROMOTION, PROMOTION_ADVISOR, AI_COMMENT_GENERATION
- **Methods**: addTask(task), dismissTask(id)

---

## Custom Hooks (src/hooks/)

### useBackgroundTask.js
Submit background task and track its result.
```js
const { trigger, isSubmitting, taskStatus, isComplete, resultData } = useBackgroundTask({
  mutationFn: (data) => api.post('/endpoint/', data),
  taskType: 'REPORT_GENERATION',
  title: 'Generating Report',
  onSuccess: (data) => { /* handle result */ }
})
```

### useDebounce.js
Debounce values for search inputs.
```js
const debouncedSearch = useDebounce(searchTerm, 300) // 300ms default
```

### useWorkflowTransition.js
Manage admissions workflow state.
```js
const { workflow, currentStage, nextStages, allowBypass } = useWorkflowTransition(enquiryId, sessionId)
```

---

## API Service Layer (src/services/api.js — 876 lines)

Centralized axios instance with interceptors. Organized into named API modules:

| Module | Prefix | Key Methods |
|--------|--------|-------------|
| attendanceApi | /api/attendance/ | uploadImageToStorage, createUpload, confirmAttendance, getRecords, getMyAttendanceClasses, getThresholdStatus, tuneThresholds, getDriftHistory, getAnomalies, resolveAnomaly |
| schoolsApi | /api/schools/ | getMySchool, getAllSchools, getMarkMappings, getCompletion |
| studentsApi | /api/students/ | getStudents, createStudent, bulkCreate, getProfileSummary |
| classesApi | /api/classes/ | getClasses, createClass |
| financeApi | /api/finance/ | getFeePayments, getFeeSummary, generateMonthly, generateOnetimeFees, generateAnnualFees, resolveFeeAmount, previewGeneration, getAccounts, createExpense, bulkUpdatePayments, bulkDeletePayments, createPayment, recordPayment, deleteFeePayment |
| hrApi | /api/hr/ | getStaff, getDashboardStats, generatePayslips, createStaffUserAccount, linkStaffUserAccount, unlinkStaffUserAccount, bulkCreateStaffAccounts |
| academicsApi | /api/academics/ | getSubjects, getTimetableEntries, autoGenerate |
| sessionsApi | /api/sessions/ | getAcademicYears, getEnrollments, bulkPromote, getHealth |
| examinationsApi | /api/examinations/ | getExams, getMarks, bulkEntry, getReportCard, generateComments |
| admissionsApi | /api/admissions/ | getEnquiries, batchConvert, updateStatus |
| notificationsApi | /api/notifications/ | getTemplates, sendNotification, getMyNotifications |
| parentPortalApi | /api/parents/ | getMyChildren, getChildOverview, submitLeave |
| studentPortalApi | /api/students/portal/ | getDashboard, getAttendance, studyHelper |
| transportApi | /api/transport/ | getRoutes, getVehicles, bulkAssign |
| libraryApi | /api/library/ | getBooks, issueBook, returnBook |
| hostelApi | /api/hostel/ | getHostels, getRooms, approveGatePass |
| inventoryApi | /api/inventory/ | getItems, getDashboard, createTransaction |
| lmsApi | /api/lms/ | getLessonPlans, getAssignments, gradeSubmission |
| worksheetApi | /api/examinations/worksheets/, /worksheet-uploads/ | **NEW (2026-09):** getWorksheets, ensureDraft, autosaveDraft, duplicateWorksheet, generatePDF, generateDOCX, uploadWorksheetImage, confirmWorksheetUpload — sibling of `questionPaperApi`'s exam-paper methods, same shapes minus exam-lifecycle fields |
| messagingApi | /api/messaging/ | getThreads, getThread, createThread, reply, markRead, getRecipients, getUnreadCount |
| tasksApi | /api/tasks/ | getMyTasks, getTask, getAIInsights |
| reportsApi | /api/reports/ | generateReport, getReportList |

---

## Key Patterns

### Data Fetching (React Query)
```js
// Query
const { data, isLoading } = useQuery({
  queryKey: ['students', classId, search],
  queryFn: () => studentsApi.getStudents({ class_obj: classId, search }),
  enabled: !!classId,
})

// Mutation
const mutation = useMutation({
  mutationFn: (data) => studentsApi.createStudent(data),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['students'] })
    showSuccess('Student created')
  },
  onError: (err) => showError(err.response?.data?.detail || 'Failed')
})
```

### React Query Config (main.jsx)
- staleTime: 30 seconds
- gcTime: 5 minutes
- refetchOnWindowFocus: true
- retry: 1

### Page Component Pattern
```js
export default function SomePage() {
  const { user, activeSchool } = useAuth()
  const { activeAcademicYear } = useAcademicYear()
  const { showError, showSuccess } = useToast()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounce(search, 300)

  const { data, isLoading } = useQuery({...})

  if (isLoading) return <LoadingSpinner />
  return <div>...</div>
}
```

### Route Protection
```jsx
<Route element={<ProtectedRoute />}>
  <Route element={<SchoolRoute />}>
    <Route element={<Layout />}>
      <Route element={<ModuleRoute module="finance" />}>
        <Route path="/finance" element={<FinanceDashboard />} />
      </Route>
    </Route>
  </Route>
</Route>
```

### Lazy Loading
All pages loaded via `React.lazy()` with `<Suspense fallback={<LoadingSpinner />}>`.

### Icons
Inline SVG components defined in Layout.jsx (no external icon library).

---

## Key Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| @tanstack/react-query | 5.60 | Server state, caching, background fetching |
| axios | 1.7.9 | HTTP client |
| react-router-dom | 7.1.0 | Client-side routing |
| recharts | 3.7.0 | Charts & data visualization |
| date-fns | 4.1.0 | Date formatting |
| react-dropzone | 14.3.0 | File drag-and-drop uploads |
| react-easy-crop | 5.5.6 | Image cropping |
| react-zoom-pan-pinch | 3.6.1 | Image zoom/pan (attendance review) |
| jspdf | 4.1.0 | PDF generation |
| jspdf-autotable | 5.0.7 | PDF table layout |
| xlsx | 0.18.5 | Excel read/write |
| html2canvas | 1.4.1 | DOM to canvas (screenshots) |
| compressorjs | 1.2.1 | Image compression before upload |
| msw | 2.12.10 | Mock Service Worker (testing) |

## Testing
- **Framework**: Vitest 4.0.18
- **Library**: React Testing Library + MSW
- **Commands**: `npm test` (watch), `npm run test:run` (single), `npm run test:phase3:coverage`
- **Test files**: `src/pages/__tests__/`, `src/pages/{module}/__tests__/`

## Question parts editor (src/pages/examinations/blocks/, Question Parts Phases 2 and 4)

Every Paper Builder and worksheet question is made of parts since Phase 4 (`docs/QUESTION_PARTS_PLAN.md`).
- **partsDocument.js** — pure helpers shared with the phone (generated copy in `mobile/services/shared/`): paths, add /
  move / copy parts, numbered-part items, tables, columns, still-to-fill, design stripping, keys and bank ids after an
  autosave, `fromOldBlock` / `toPartsBlocks` (old question types as parts; pinned by `docs/paper-contract/parts-from-old.json`),
  the counting helper and picture-names helper logic.
- **PartsEditor.jsx** — the panel for a question: heading, marks, parts outline, "Add part", the chosen part's settings,
  "Save this design for the school". **PartsOutline.jsx** (indented list, move / copy / delete / drag),
  **PartPicker.jsx** (grouped "Add part"), **PartFields.jsx** (numbered parts, options, columns, table, card, writing grid,
  counting helper, picture names), **SaveDesignDialog.jsx**.
- **TypePicker.jsx** — every type card makes a parts question from its design; "Build your own" (blank) and "School designs".
- **BlockForm.jsx** — now only the section heading form; its `FieldInput` is shared by the parts editors.
- **Phase 5 (batch 5a):** `PartFields.jsx` `EntriesEditor` edits the items of "Items to mark", "Put in order" and
  "Sort into groups" with each item's answer (a tick, its place, its group); `partsDocument.js` `entriesMove` /
  `entriesRemove` / `entriesSetAnswer` keep the answer in step. `TypePicker.jsx` lists the built-in designs made only
  of parts (`designs` with `new: true`) under "More designs". Passage, word bank, tiles and drawing box need no editor
  of their own (their fields come from `GET paper-parts/`).
- **Phase 5 (batch 5b):** `PartFields.jsx` `PointerEditor` (Label the picture: click the picture to add a pointer,
  drag a numbered dot to move it; the box has the paper's picture-box shape, `LABEL_PICTURE_SIZES`) and
  `WorkedAnswer` (the worked answer of a column sum or long division). Helpers in `partsDocument.js`: `pointerOrder`,
  `pointerNumbers`, `addPointer`, `setPointer`, `removePointer`, `workedSum`, `workedDivision` (twins of
  `parts_scenes.pointer_order` / `worked_sum` / `worked_division`). On the phone, a dot is tapped and then the picture.
- **Phase 6 (Wave 3):** no new editors: key, Venn, flow, timeline, mind map, number bond, bar model, graph, word
  search, crossword and cut and paste are edited by the plain `FieldInput` / `ListField` from `GET paper-parts/`
  (list rows are named by what they hold: item, box, event, branch). `PartsEditor.jsx` (web) and
  `PartSettingsSheet.tsx` (phone) add a Shuffle button for puzzles (`partsDocument.js` `PUZZLE_KINDS`,
  `shufflePuzzle`); `newPart` starts each new part with rows to type into.
