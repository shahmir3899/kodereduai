# Frontend Pages Reference

Framework: React 18.3 + Vite 6 + React Router 7 (NOT Next.js)
All pages lazy-loaded via React.lazy() with Suspense fallback.

## Standalone Frontend Apps

### KoderKids Landing App

- Location: `frontend/apps/educationai-landing-astro`
- Type: standalone Vite app, separate from the authenticated ERP router in `frontend/src/App.jsx`
- Purpose: public marketing/branding site for KoderKids with feature storytelling, dashboard screenshots, testimonials, and contact/demo CTAs
- Entry files: `src/main.tsx`, `src/App.tsx`
- Optional integration: `src/services/mainAppMetrics.ts` fetches public metrics (schools, students, teachers, countries) from the main backend and falls back to static values if unavailable
- Assets: static dashboard screenshots live in `public/`
- Run locally: `cd frontend/apps/educationai-landing-astro && npm install && npm run dev`

This document primarily covers the authenticated ERP SPA routes below. The landing app is intentionally separate and does not participate in the main React Router route table.

## Route Protection
- **ProtectedRoute** — Requires authentication
- **SchoolRoute** — Requires school context
- **ModuleRoute** — Requires module enabled in school
- **StudentRoute** — Student role only
- **ParentRoute** — Parent role only

## Root Redirect
`/` → RootRedirect: SUPER_ADMIN→/admin, PARENT→/parent/dashboard, STUDENT→/student/dashboard, others→/dashboard

---

## Authentication
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /login | LoginPage.jsx | Login form. Post-login redirect is role-aware: resolves the effective role from the matched school (subdomain match → default school → first school) and routes PARENT→/parent/dashboard, STUDENT→/student/dashboard, else /admin (super admin) or /dashboard | POST /api/auth/login/ |
| /register | RegisterPage.jsx | User registration | POST /api/auth/register/ |
| /parent/register | ParentRegisterPage.jsx | Public parent self-registration via invite code (relation, phone, name, username/password); mirrors LoginPage styling | POST /api/parents/register/ |

## Main Dashboard & Core

The `/dashboard` route uses **DashboardRouter.jsx** to render a role-specific dashboard:

| Role | Component | Description |
|------|-----------|-------------|
| SCHOOL_ADMIN | admin-dashboard/AdminDashboard.jsx | Needs-attention strip, 4 KPI cards, academic calendar, Module Overview (`components/dashboard/moduleCards.js`; Examinations counts exams not started yet, one per class, `upcoming=true`), Today at a glance (attendance with day stepper, monthly fees, staff), AI insights, Session health, Predictors (`AIInsightsWidget`), quick actions, notifications, Academic insights (folded, loads on open), guide progress. All sections module-gated |
| PRINCIPAL | admin-dashboard/AdminDashboard.jsx | Same page as the school admin since 2026-12-01 (`docs/DASHBOARD_PARITY_PLAN.md`); quick actions are Lesson Plans, Examinations, Classes instead of Record Payment, Add Student, New Enquiry (`buildQuickActions`) |
| TEACHER | TeacherDashboard.jsx | 4 KPIs (Classes Today with "Now" indicator, Attendance to Mark, Pending Grading, Upcoming Exams), timetable with current period highlighting, Exams & Marks Entry (exams started, not announced and not fully marked come first: `needsMarks`), Lesson Plans progress bar, Quick Actions, NotificationsFeed, "My performance" card (`components/teacher/MyPerformanceCard.jsx`, hidden when not on the report) |
| MANAGER | ManagerDashboard.jsx | 6 HR KPIs (2 rows) + 4 content KPIs (Lesson Plans, Active Assignments, Question Bank, Exam Papers), department breakdown bars, pending leave with inline approve/reject, top absentees, payroll overview, Quick Actions (HR + content links), NotificationsFeed |
| finance manager | FinanceManagerDashboard.jsx | 4 KPIs, fee collection by class (color-coded), recent transactions, overdue fees, income vs expense bars, per-account balances, Quick Actions, NotificationsFeed |
| STAFF | StaffDashboard.jsx | 4 KPIs (Attendance, Leave, Salary, Notifications), mini attendance calendar, leave balance breakdown, recent payslips, assigned inventory, NotificationsFeed |
| DRIVER | DriverDashboard.jsx | HR self-service section (attendance calendar, leave balance, payslips — same pattern as StaffDashboard) plus a Transport section (assigned vehicle, route, stops) | GET attendance/, leave-applications/, payslips/, transport my-vehicle/, route/{id}/, stops/ |

| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /dashboard | DashboardRouter.jsx → role-specific | See above | Varies by role |
| /profile | ProfilePage.jsx | User profile edit | GET/PATCH /api/auth/me/ |
| /settings | SettingsPage.jsx | Tabs: School Profile (logo/letterhead upload, exam weighted average toggle), Users, Finance (`?tab=finance`, admin/principal with the Finance module: Kuickpay on/off, up to 2 bank/wallet accounts with QR code, number for transfer screenshots, what fee vouchers print, print defaults, live sample) | GET /api/schools/current/, POST upload_asset/, DELETE delete_asset/, PUT /api/schools/exam_config/, GET/POST /api/users/, GET/PUT /api/finance/voucher-settings/, POST voucher-settings/sample/, POST/DELETE voucher-settings/qr/, POST /api/finance/accounts/ |
| /notifications | NotificationsPage.jsx | Notification center with 5 tabs (URL-persisted via `?tab=`): **Inbox** (paginated, mark-read, mark-all-read with confirmation, school + event filters, relative timestamps), **Templates** (CRUD + duplicate + in-UI rendered preview for placeholders), **Send** (broadcast/single mode, template picker, recipient preview + pre-send confirmation, optional class/session/year filters, and test-send-to-me), **Analytics** (channel + event-type performance, trends, top failures, date range filter), **Settings** (module-gated toggles — channels include WhatsApp, Email, and In-App where In-App also controls mobile push; SMS removed) | GET /api/notifications/my/, POST /api/notifications/broadcast/preview/, POST /api/notifications/broadcast/, POST /api/notifications/send/, GET /api/notifications/analytics/, GET/PUT /api/notifications/config/ |
| /admin | SuperAdminDashboard.jsx (tab shell) + `pages/admin/{Overview,Schools,Users,Organizations,Memberships,Activity,Kuickpay}Tab.jsx`, shared helpers in `pages/admin/adminShared.jsx` | Super admin only — all schools overview. A tab mounts (and fetches) the first time it is opened, then stays mounted so its search/page/sort survive tab switches. Schools, Users and Activity have a client-side Export CSV (current search/sort, all pages). Kuickpay tab adds/edits billers and school mappings; going live stays in Django admin. Overview tab includes a "Demo Funnel" stat card (credential emails sent vs. demo-school logins, today/3d/7d, role split) and a "Recent Demo Activity" merged feed — see `docs/DEMO_SHOWCASE_DATA.md` | GET /api/admin/schools/, platform_stats/, demo_insights/; GET /api/users/, /api/admin/{organizations,memberships,activity-log}/; GET /api/finance/kuickpay-status/, POST/PATCH /api/finance/kuickpay-admin/{billers,mappings}/, GET kuickpay-admin/bank-accounts/ |

## Attendance
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /attendance | CaptureReviewPage.jsx | Unified attendance operations page with tabs: Upload, Pending Review, Analytics, Configuration. Upload/Review drive OCR confirmation workflow; Analytics and Configuration are embedded in-page tabs. | POST upload-image/, GET/POST uploads/, POST confirm/, GET pending_review/, GET accuracy_stats/, GET mapping_suggestions/, GET/PUT register_config/, GET/PUT mark_mappings/, GET my_classes/ |
| /attendance/register | AttendanceRecordsPage.jsx | Standalone attendance records register (monthly table view) populated from the unified AttendanceRecord store across OCR, Manual Entry, and Face Attendance sources. | GET records/ |
| /attendance/review/:id | CaptureReviewPage.jsx | Deep-link into review detail for a specific OCR upload ID. | GET uploads/{id}/, POST confirm/ |
| /attendance/manual-entry | ManualEntryPage.jsx | Manual attendance entry flow (class/date + status grid) writing to AttendanceRecord with source MANUAL. | GET my_classes/, GET students/, POST records/bulk_entry/ |
| /face-attendance | FaceAttendancePage.jsx | Camera-based face attendance flow; confirmed sessions write to AttendanceRecord with source FACE_CAMERA. | GET/POST face-attendance sessions/detections/review/confirm endpoints |
| /attendance/anomalies | AnomaliesPage.jsx | Attendance anomaly detection - bulk absence, student streaks, unusual days. Filterable, resolvable | GET anomalies/, POST anomalies/{id}/resolve/ |

Redirects: /attendance/upload, /attendance/review, /attendance/records, /accuracy → remapped to above routes/tabs

## Students & Classes
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /students | StudentsPage.jsx | Student list with search, multi-select class chip filter (chips show live counts, sourced from classFilterOptions with session awareness), summary stats (shown/gender) in same card as filters, bulk ops. When `academic_year` is selected, class chips and class labels use enrollment-scoped class data for that year. Repeat is treated as a promotion/enrollment history concept, not a standalone record-state filter on this page. | GET/POST /api/students/ |
| /students/:id | StudentProfilePage.jsx | Student detail (tabs: overview, attendance, fees, academics, **assessment**, history, documents) with AI risk summary, profile metadata, promotion correction action, and a "Generate Parent Invite" chip (gated on lifecycle-management permission) that opens a modal to pick relation + phone and produce a one-time registration link/code for `/parent/register`. Assessment tab: single-student monthly skill/behaviour ratings + remarks, with a month selector (mirrors `/assessments`, scoped to one student) | GET students/{id}/, profile_summary/, ai-profile/, attendance_history/, fee_ledger/, exam_results/, enrollment_history/, documents/, GET/POST student-term-assessment/, POST parents/admin/generate-invite/ |
| /classes | ClassesGradesPage.jsx | Class management | GET/POST /api/classes/ |

## Academics
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /academics/subjects | SubjectsPage.jsx | Three tabs: **Subjects** (CRUD with bulk create), **Class Assignments** (session-class-scoped subject assignments grouped by session class), **Class Teachers** (session-class-scoped teacher assignments). Both assignment tabs use the same session-class selector source (`useSessionClasses(activeAcademicYear.id)`). Both tabs are gated on `activeAcademicYear` — empty state shown if no year selected. Grouping key is `session_class` id (falls back to `legacy-{class_obj}` for unlinked rows). Card header displays `session_class_display` from API. Assign modal sends `session_class` (not `class_obj`). Subjects soft-deleted (is_active=False). | GET/POST subjects/, GET class-subjects/?session_class=&academic_year=, POST class-subjects/bulk-assign/, GET class-teachers/?session_class=&academic_year=&is_active=true |
| /academics/timetable | TimetablePage.jsx | Timetable grid editor. Auto-generate supports algorithm selector (Greedy/OR-Tools) | GET/POST timetable-entries/, POST auto_generate/ with {algorithm} |
| /academics/analytics | AcademicsAnalyticsPage.jsx | Academic analytics | GET analytics/ |
| /academics/exam-types | ExamTypesPage.jsx | Exam type config: Exam or Test, where each type is used, delete only when unused, warnings before edits that change report cards (wording in `examTypeUsage.js`) | GET/POST exam-types/ (`with_usage`), GET exam-types/{id}/exams/ |
| /academics/exams | ExamsPage.jsx | Exams and Tests tabs by the exam type's `is_test`; each lists groups (several classes), then singles (one class). Create Test asks for one class (`BulkTestModal`) or several (`ExamWizard kind="test"`). Shared helpers: `examKind.jsx` (the Edit modal's Status has no Published: results go out only with Announce Results). Each class says why it can or cannot be announced, with "See what's missing" (`MarksStatusLine.jsx`, `marksStatus.js`) | GET/POST exams/, GET exams/{id}/marks-missing/ |
| /assessments | AssessmentsPage.jsx | Monthly skill & behaviour assessment roster (note: top-level route, not nested under `/academics`, though it lives in the Academics sidebar group). Filters: Academic Year, Class, Month. Per-student rows: 7 skill + 5 behaviour ratings (1-5), Teacher/Principal remark textareas with an "AI Suggest" button per remark, per-row Save button, and a class-wide "Save Month" bulk-save button. Dual desktop-table/mobile-card layout (`md` breakpoint). Principal remark is view-only for teachers. | GET student-term-assessment/roster/, POST student-term-assessment/, POST student-term-assessment/bulk-save/, POST student-term-assessment/ai-remark/ |
| /academics/marks-entry | MarksEntryPage.jsx | `?exam=<id>` opens on that exam. Save sends only the changed students; unsaved marks are asked about before leaving (`hooks/useLeaveGuard.js`). Mark boxes are `MarkInput.jsx` (any decimal up to 2 places). `ExamResultsBar.jsx`: marks in over the whole exam, and Announce Results for admins and principals. Marks data entry: **Total only**, or **By question** when the subject has a marking scheme that adds up to its total (`QuestionMarksGrid.jsx`; one student at a time below 768px). "Set up marks by question" / "Edit questions" opens `MarkingSchemeModal.jsx`. Excel template with a column per question. A teacher sees the classes they are class teacher of or teach a subject in (own subjects and sections only) | GET exams/, exam-subjects/, exam-subjects/{id}/marking-scheme/, marks/; teachers: marks/my-classes/, exam-subjects/{id}/marks-roster/; others: students/; POST marks/bulk_entry/ |
| /academics/papers/from-word | WordPaperPage.jsx | Upload a finished Word or PDF paper: class, subject, exams and file, then check question numbers and marks (`BlockScanReview word`), then a saved paper opens in the builder, linked to the chosen exams | POST paper-uploads/upload-docx/, GET paper-uploads/group-status/, POST exam-papers/ensure-draft/, {id}/autosave/, GET/POST {id}/marking/ |
| /academics/results | ResultsPage.jsx | Results view with expandable AI report card comments. Generate/Regenerate AI Comments button. Manager: view only (subject marks and comments, no comment tools) | GET exams/{id}/results/, POST exams/{id}/generate-comments/ |
| /academics/report-cards | ReportCardPage.jsx | Report cards with class filter (ClassSelector), student search, Download PDF button (school logo + marks table + grade scale). Uses reportCardExport.js. "Download all" makes a ZIP for the class. Manager: view and download only, no Edit details or Class bulk edit | GET report-card/, GET /api/schools/current/, GET /api/classes/ |
| /academics/grade-scale | GradeScalePage.jsx | Grade scale config | GET/POST grade-scales/ |
| /academics/worksheets | WorksheetsPage.jsx | **NEW (2026-09):** Worksheets list under Content Creation, sibling of Question Papers. Filter by class/subject/status/search; row actions Resume/Open, Duplicate, Download PDF/DOCX, Delete | GET worksheets/, POST worksheets/{id}/duplicate/, DELETE worksheets/{id}/, GET worksheets/{id}/generate-pdf\|docx/ |
| /academics/worksheets/new | WorksheetBuilderPage.jsx (NewWorksheetForm) | **NEW (2026-09):** Class/subject/title picker that creates a draft and redirects to /academics/worksheets/:id | POST worksheets/ensure-draft/ |
| /academics/worksheets/:worksheetId | WorksheetBuilderPage.jsx | Block editor shared with papers (`BlockPaperEditor kind="worksheet"`). Opens on Fill questions; "Plan the structure first" opens the optional Structure step (marks optional, no total). Setting Ready with gaps shows an amber list of what is still to fill. Debounced autosave; no total-marks/duration fields | GET worksheets/{id}/, POST worksheets/{id}/autosave/, POST worksheet-uploads/upload-image/, GET worksheet-uploads/{id}/, POST questions/{id}/diagram/ |
| /academics/curriculum | CurriculumPage.jsx | **Curriculum management (Book → Chapter → Topic) with AI-assisted TOC import (Phases 1–3)**. Class + Subject filters, book list, chapter accordion with topics, syllabus progress bar. **Multi-mode TOC import**: (1) Paste text, (2) OCR photo upload with Google Vision. **Phase 1: Staged AI Suggestions** — Auto-suggestions via Groq LLM fallback to rule-based parser, per-item Use/Ignore, bulk Use High-Confidence (conf≥0.8). **Phase 2: OCR Line Mapping** — Click extracted lines to highlight, map directly as chapter/topic with visual badges. **Phase 3: Undo/Redo & Line Editing** — Ctrl+Z/Y to undo/redo OCR edits, E-key to edit line text, merge adjacent lines, auto-normalize text (trim/collapse/clean punctuation, preserve Urdu/Arabic). Keyboard shortcuts: C=Chapter, T=Topic, E=Edit, ↑↓=Navigate, Esc=Clear. RTL language support (Urdu, Arabic, Sindhi, Pashto). | GET/POST books/, books/{id}/tree/, books/{id}/bulk_toc/, books/{id}/ocr_toc/, books/{id}/parse_toc/, books/{id}/apply_toc/, books/{id}/suggest_toc/, chapters/, topics/, books/syllabus_progress/ |
| /academics/lesson-plans | LessonPlansPage.jsx, LessonPlanCreateHub.jsx, LessonPlanWizard.jsx, BulkLessonPlansModal.jsx | Single entry “Add lesson plan” → hub (single vs bulk); wizards | GET/POST lesson-plans/, POST bulk_create/ |
| /academics/assignments | AssignmentsPage.jsx | Assignments with SubjectSelector filter | GET/POST assignments/ |
| /academics/assignments/:id/submissions | SubmissionReviewPage.jsx | Review submissions | GET submissions/ |
| /academics/sessions | AcademicYearsPage.jsx | Academic year/term management, including Import Terms from a previous academic year with preview and conflict handling | GET/POST academic-years/, terms/, POST terms/import-preview/, POST terms/import-apply/ |
| /academics/promotion | PromotionPage.jsx | Student promotion + history/corrections. History tab reads `promotion-history`; correction actions call single/bulk correction endpoints. Backfilled history rows are supported for legacy transitions. Repeat actions update enrollment/history context; student snapshot status remains operational (active/terminal lifecycle). | GET promotion-advisor/, POST bulk_promote/, GET enrollments/promotion-history/, POST enrollments/correct-single/, POST enrollments/correct-bulk/ |

## Finance
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /finance | FinanceDashboardPage.jsx | Finance overview. PDF button (period report via generate-instant) for school admin and principal, not a finance manager. Account names are clickable → opens ledger preview modal (last 10 entries, reverse chronological, Cr/Dr/Balance columns). | GET balances/, monthly_summary/, GET accounts/ledger/?ordering=desc&limit=10 |
| /finance/fees | FeeCollectionPage.jsx | Fee overview with stat cards and class breakdown. Summary from backend `fee_summary/` endpoint (session-class-aware ordering). Individual payments still fetched for ClassBreakdown student expansion. | GET fee-payments/fee_summary/, GET fee-payments/ (for drill-down), fee-structures/, resolve_amount/, preview_generation/, PATCH bulk_update/ (mode=pay_full) |
| /finance/fees/collect | FeeCollectPage.jsx | Payment recording with inline editing (Total Payable, Received, Prev Bal), bulk actions, shared fee-generation modal, and branded PDF export. Export includes school logo header, class-sectioned student tables, per-class subtotals, remarks column, class-teacher signature space per class, and principal signature space at final footer. Stat cards from backend `fee_summary/` endpoint (same source as overview for consistent ordering). | GET fee-payments/fee_summary/, GET fee-payments/, PATCH fee-payments/{id}/, POST bulk_update/, GET preview_generation/, POST generate_monthly/, POST generate_annual_fees/, POST generate_single/ |
| /finance/fees/setup | FeeSetupPage.jsx | 3-tab page: Fee Structures (by class/student), shared Generate Records surface, Create Single Fee Record modal backed by structure-based server calculation, Student Discounts (assign discounts/scholarships to students with base fee + effective fee view, per-student assign/remove, bulk assign to class) | GET/POST fee-structures/, bulk_set/, students/, discounts/, scholarships/, student-discounts/, bulk_assign/, GET preview_generation/, POST generate_monthly/, POST generate_annual_fees/, POST generate_single/ |
| /finance/expenses | ExpensesPage.jsx | Expense tracking | GET/POST expenses/ |
| /finance/discounts | DiscountsPage.jsx | Discounts & scholarships management (3 tabs: Discount rules, Scholarship programs, Student assignments). For assigning discounts to students, prefer Fee Setup > Student Discounts tab. | GET/POST discounts/, scholarships/, student-discounts/, bulk_assign/ |
| /finance/payment-gateways | PaymentGatewayPage.jsx | Payment gateway config | GET/POST gateway-config/ |
| /finance-ai | FinanceAIPage.jsx | Finance AI chat | POST ai-chat/ |
| /finance/accounts | AccountsPage.jsx | Account management (Balance Summary, Manage, Transfers, Ledger tabs). Ledger displays entries in reverse chronological order. | GET/POST accounts/, GET accounts/ledger/?ordering=desc, GET/POST transfers/ |
| /reports | FinancialReportsPage.jsx | Report generation | POST /api/reports/generate/ |

## HR
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /hr | HRDashboardPage.jsx | HR overview | GET dashboard_stats/ |
| /hr/staff | StaffDirectoryPage.jsx | Staff list with Create Account, Link Account (existing user), Unlink, Reset Password (school-scoped, linked accounts only), bulk convert | GET staff/, POST create-user-account/, link-user-account/, unlink-user-account/, bulk-create-accounts/, POST /api/users/{id}/reset_password/, GET /api/users/ (for link search) |
| /hr/staff/new | StaffFormPage.jsx | Create staff | POST staff/ |
| /hr/staff/:id/edit | StaffFormPage.jsx | Edit staff | PUT staff/{id}/ |
| /hr/departments | DepartmentsPage.jsx | Departments & designations | GET/POST departments/, designations/ |
| /hr/salary | SalaryManagementPage.jsx | Salary structures | GET/POST salary-structures/ |
| /hr/payroll | PayrollPage.jsx | Payslip generation, PDF download, delete | GET/POST/DELETE payslips/, download-pdf/ |
| /hr/leave | LeaveManagementPage.jsx | Leave policies & applications. For TEACHER (self-service mode, `isTeacher`): header/subtitle change, Policies tab hidden, Staff Member picker hidden in Apply modal, Approve/Reject actions hidden (mobile + desktop), and `staff_member` omitted from the create payload (backend resolves it from the teacher's own staff profile) | GET/POST leave-policies/, leave-applications/ |
| /hr/attendance | StaffAttendancePage.jsx (+ StaffAttendanceMonth.jsx) | Staff attendance: Daily Mark, Monthly (staff × days grid or cards, month arrows, department and name filter, change from last month, one person's calendar, PDF/Excel) and Summary | GET/POST attendance/, GET attendance/month/, month_export/, summary/ |
| /hr/appraisals | PerformanceAppraisalPage.jsx | Performance reviews. Opens the create form pre-filled when reached from the teacher performance detail ("Start appraisal from this report", router state `appraisalPrefill`) | GET/POST appraisals/ |
| /hr/teacher-performance | TeacherPerformancePage.jsx (+ `teacherPerformance/` detail, settings, period picker) | Teacher performance report: month or custom range, ranked table/cards, detail with measure bars, missed items and information panel, settings tab, Export PDF/Excel, info popover (`components/teacher/PerformanceInfo.jsx`). Admin, principal | GET teacher-performance/, {id}/, config/, explainer/; PUT config/; POST export/ |
| /my-performance | teacher/MyPerformancePage.jsx | A teacher's own performance report (month or range), frozen-month note | GET teacher-performance/my/ |
| /hr/documents | StaffDocumentsPage.jsx | Staff documents | GET/POST documents/ |
| /hr/letters | LetterComposerPage.jsx | Letter Composer with AI drafting | GET/POST custom-letters/, templates/, prefill/, generate-pdf/, ai-draft/ |

## Sessions
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /sessions/academic-years | AcademicYearsPage.jsx | Same as /academics/sessions | |
| /sessions/promotion | PromotionPage.jsx | Same as /academics/promotion | |
| /sessions/section-allocator | SectionAllocator.jsx | Auto-allocate sections | POST section-allocator/ |
| /sessions/setup-wizard | SessionSetupWizard.jsx | New session setup | POST setup-wizard/ |

**Exam off days:** `examinations/ExamOffDays.jsx` shows the off-day switches in the exam wizard's preview step (with the days it will add) and in the Date Sheet. Automatic entries read "Auto, from <exam>" on the Academic Calendar.

**Sections:** the Academic Calendar (filter, form, names) and the attendance register's off days work by this year's sections. The date sheet has one column per section, or one per class when the exam covers the whole class.

## Admissions
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /admissions | EnquiriesPage.jsx | Enquiry list with status pipeline | GET enquiries/ |
| /admissions/new | EnquiryForm.jsx | New enquiry | POST enquiries/ |
| /admissions/:id/edit | EnquiryForm.jsx | Edit enquiry | PUT enquiries/{id}/ |

## Hostel
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /hostel | HostelDashboard.jsx | Hostel overview | GET dashboard/ |
| /hostel/rooms | HostelRoomsPage.jsx | Room management | GET/POST rooms/ |
| /hostel/allocations | HostelAllocationsPage.jsx | Student allocation | GET/POST allocations/ |
| /hostel/gate-passes | GatePassesPage.jsx | Gate pass workflow | GET/POST gate-passes/ |

## Transport
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /transport | TransportDashboard.jsx | Transport overview | GET routes/ |
| /transport/routes | RoutesPage.jsx | Route management | GET/POST routes/ |
| /transport/vehicles | VehiclesPage.jsx | Vehicle management | GET/POST vehicles/ |
| /transport/assignments | TransportAssignmentsPage.jsx | Student-route assignment | GET/POST assignments/ |
| /transport/attendance | TransportAttendancePage.jsx | Transport attendance | GET/POST attendance/ |

## Library
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /library | LibraryDashboard.jsx | Library overview | GET stats/ |
| /library/catalog | BookCatalogPage.jsx | Book management | GET/POST books/ |
| /library/issues | BookIssuePage.jsx | Issue/return books | GET/POST issues/ |
| /library/overdue | OverdueBooksPage.jsx | Overdue books | GET issues/overdue/ |

## Inventory
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /inventory | InventoryDashboard.jsx | Stock overview | GET dashboard/ |
| /inventory/items | InventoryItemsPage.jsx | Item management | GET/POST items/ |
| /inventory/transactions | StockTransactionsPage.jsx | Stock transactions | GET/POST transactions/ |
| /inventory/assignments | ItemAssignmentsPage.jsx | Item assignments | GET/POST assignments/ |

## Messaging
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /messages | MessagesPage.jsx | Unified messaging for all roles. Split-panel: thread list (left) + conversation (right). New message modal with role-based recipient picker. Auto-refresh 15s. Mobile-responsive. | GET /api/messaging/threads/, GET /api/messaging/threads/{uuid}/, POST /api/messaging/threads/, POST /api/messaging/threads/{uuid}/reply/, PATCH /api/messaging/threads/{uuid}/read/, GET /api/messaging/recipients/, GET /api/messaging/unread-count/ |

## Parent Portal
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /parent/dashboard | ParentDashboard.jsx | Parent home with rich per-child cards (overview data: attendance, fees, exams, today's status), per-child action buttons, QuickActionGrid, NotificationsFeed | GET my-children/, GET children/{id}/overview/ per child |
| /parent/children/:studentId | ChildOverview.jsx | Child detail | GET children/{id}/overview/ |
| /parent/children/:studentId/attendance | ChildAttendance.jsx | | GET children/{id}/attendance/ |
| /parent/children/:studentId/fees | ChildFees.jsx | | GET children/{id}/fees/ |
| /parent/children/:studentId/timetable | ChildTimetable.jsx | | GET children/{id}/timetable/ |
| /parent/children/:studentId/results | ChildExamResults.jsx | | GET children/{id}/exam-results/ |
| /parent/children/:studentId/report | ChildReport.jsx | View progress report, download PDF | GET reports/student-report/, POST reports/generate-instant/ |
| /parent/children/:studentId/library | ChildLibrary.jsx | Child's book issues (read-only) | GET parents/children/{id}/library/ |
| /parent/children/:studentId/transport | ChildTransport.jsx | Child's route/vehicle/stop assignment (read-only) | GET parents/children/{id}/transport/ |
| /parent/leave | LeaveApplication.jsx | Submit leave | POST leave-requests/ |
| /parent/messages | ParentMessages.jsx | Message teacher | GET messages/threads/ |
| /parent/payment-result | PaymentResultPage.jsx | Payment confirmation | |

## Student Portal
| Route | Component | Description | API Calls |
|-------|-----------|-------------|-----------|
| /student/dashboard | StudentDashboard.jsx | Student home: 4 stat cards (Attendance, Fees, Assignments, Last Exam), two-column layout with timetable (current period highlight), assignments (urgency indicators), recent exam results, quick links (8, incl. Library and Transport), NotificationsFeed | GET portal/dashboard/, GET portal/exam-results/ |
| /student/attendance | StudentAttendance.jsx | View attendance | GET portal/attendance/ |
| /student/fees | StudentFees.jsx | View fees, Kuickpay bill card (`KuickpayBillCard`) | GET portal/fees/, portal/kuickpay-bill/ |
| /student/timetable | StudentTimetable.jsx | View timetable | GET portal/timetable/ |
| /student/results | StudentResults.jsx | View results | GET portal/results/ |
| /student/report | StudentReport.jsx | View own progress report, download PDF | GET reports/student-report/ |
| /student/assignments | StudentAssignments.jsx | View assignments | GET portal/assignments/ |
| /student/library | StudentLibrary.jsx | View own book issues (read-only) | GET portal/library/ |
| /student/transport | StudentTransport.jsx | View own route/vehicle/stop assignment (read-only) | GET portal/transport/ |
| /student/profile | StudentProfileView.jsx | View profile | |
| /student/study-helper | StudentStudyHelper.jsx | AI study assistant | POST portal/study-helper/ |
