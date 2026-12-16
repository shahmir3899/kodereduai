# Backend Django Apps Reference

## 19 Apps Overview

| App | Purpose | Key Models |
|-----|---------|------------|
| core | Multi-tenancy infrastructure | Middleware, Permissions, Storage |
| users | Auth & user management | User, DevicePushToken |
| schools | Tenant management | Organization, School, UserSchoolMembership |
| students | Student management | Class, Student, StudyHelperMessage |
| attendance | AI-powered attendance | AttendanceUpload, AttendanceRecord, AttendanceFeedback |
| academic_sessions | Academic periods | AcademicYear, Term, StudentEnrollment |
| academics | Subjects & timetable | Subject, ClassSubject, TimetableSlot, TimetableEntry |
| examinations | Exams & marks | ExamType, Exam, ExamSubject, StudentMark, GradeScale |
| finance | Fee management | Account, FeeStructure, FeePayment, Expense, Discount |
| hr | Staff management | StaffMember, SalaryStructure, Payslip, LeaveApplication |
| admissions | CRM workflow | AdmissionEnquiry, AdmissionNote |
| notifications | Communication | NotificationTemplate, NotificationLog, SchoolNotificationConfig |
| parents | Parent portal | ParentProfile, ParentChild, ParentLeaveRequest, ParentMessage |
| lms | Learning management | LessonPlan, Assignment, AssignmentSubmission |
| transport | Transport & GPS | TransportRoute, TransportVehicle, TransportAttendance |
| library | Library management | BookCategory, Book, BookIssue |
| hostel | Hostel management | Hostel, Room, HostelAllocation, GatePass |
| inventory | Inventory tracking | InventoryItem, Vendor, StockTransaction |
| face_attendance | Camera-based face attendance | FaceAttendanceSession, StudentFaceEmbedding, FaceDetectionResult |

---

## core — Multi-tenancy Infrastructure

Provides cross-cutting concerns, plus a few flat audit/tracking tables (not full model versioning — see each model's docstring).

### AdminActionLog
Audit trail for super-admin actions in the Platform Administration dashboard (school activate/deactivate, org/membership delete, password resets, etc).
| Field | Type | Notes |
|-------|------|-------|
| actor | FK → User | Nullable — whoever performed the action |
| action | CharField | e.g. `bulk_reassign_org` |
| target_type, target_id, target_repr | CharField | Denormalized so the entry stays readable after the target is deleted |
| metadata | JSONField | Nullable |
| created_at | DateTimeField | Auto |

### LoginEvent
One row per successful JWT login (web + mobile both hit `CustomTokenObtainPairSerializer`). Generic, not demo-specific — today's only consumer is the SuperAdmin dashboard's `demo_insights` endpoint, which filters `school_id == settings.DEMO_SCHOOL_ID` to report demo-login volume/role-split/frequency (see `docs/DEMO_SHOWCASE_DATA.md`).
| Field | Type | Notes |
|-------|------|-------|
| user | FK → User | Nullable |
| username, role | CharField | Denormalized — survive user/membership changes |
| school_id | IntegerField | Nullable |
| ip_address | GenericIPAddressField | Nullable |
| created_at | DateTimeField | Auto, indexed with `school_id` |

### TenantMiddleware (core/middleware.py)
Resolves school context for every request:
1. `X-School-ID` header (primary)
2. Subdomain detection
3. User's default school membership

Populates: `request.tenant_school`, `request.tenant_school_id`, `request.tenant_schools`

### Permissions (core/permissions.py)
- **IsSuperAdmin** — SUPER_ADMIN role only
- **IsSchoolAdmin** — SCHOOL_ADMIN, PRINCIPAL, or SUPER_ADMIN
- **HasSchoolAccess** — User has membership in the school
- **CanConfirmAttendance** — Admin only (confirms AI-processed attendance)
- **IsParent / IsStudent** — Role via UserSchoolMembership
- **CanViewStudentRecords** — Read access to Students/Classes limited to ADMIN_ROLES + TEACHER, MANAGER; blocks STAFF/DRIVER/PARENT/STUDENT reads (replaces `IsSchoolAdminOrReadOnly` on the Students app)
- **CanViewStudentData** — Student attendance and marks: ADMIN_ROLES + TEACHER
- **CanViewExamResults** — Exam results and report cards, read requests only: ADMIN_ROLES + TEACHER + MANAGER (2026-12-16, `docs/MANAGER_RESULTS_PLAN.md`)
- **get_parent_children_ids(request)** — Shared helper (lazy-imports `parents.models`) returning the requesting Parent's linked student IDs; used to scope Library/Transport querysets to a parent's own children
- **ModuleAccessMixin** — Checks school's `enabled_modules`

### Role Hierarchy
```
SUPER_ADMIN → can create: SCHOOL_ADMIN, PRINCIPAL, MANAGER, TEACHER, STAFF, DRIVER
SCHOOL_ADMIN → can create: PRINCIPAL, MANAGER, TEACHER, STAFF, DRIVER
PRINCIPAL → can create: MANAGER, TEACHER, STAFF, DRIVER
```

### Storage (core/storage.py)
**SupabaseStorageService** — Lazy-initialized Supabase client with 120s httpx timeout.
Path format: `attendance/{school_id}/{class_id}/{timestamp}_{uuid}.ext`

### Pagination: FlexiblePageNumberPagination — Default page_size=20, max=100
### Mixins: SchoolScopedMixin — Auto-filters querysets by school

---

## users — Auth & User Management

### User (extends AbstractUser)
| Field | Type | Notes |
|-------|------|-------|
| id | AutoField | PK |
| username | CharField | Unique |
| email | EmailField | |
| first_name, last_name | CharField | |
| role | CharField | SUPER_ADMIN, SCHOOL_ADMIN, PRINCIPAL, MANAGER, TEACHER, STAFF, DRIVER |
| phone | CharField | Optional |
| profile_photo_url | URLField | Optional |
| school | FK → School | Legacy link (nullable) |
| organization | FK → Organization | Nullable |
| is_active | BooleanField | |
| created_at, updated_at | DateTimeField | Auto |

### DevicePushToken
| Field | Type | Notes |
|-------|------|-------|
| user | FK → User | |
| token | CharField | Expo push token |
| platform | CharField | ios, android, web |
| is_active | BooleanField | |

---

## schools — Multi-tenancy

### Organization
id, name, created_at

### School
| Field | Type | Notes |
|-------|------|-------|
| id | AutoField | |
| name | CharField | |
| subdomain | SlugField | Unique |
| logo | URLField | Nullable — uploaded via `/api/schools/upload_asset/` |
| letterhead_url | URLField | Nullable — uploaded via `/api/schools/upload_asset/` |
| address, contact_email, contact_phone | Various | |
| whatsapp_sender_id | CharField | |
| enabled_modules | JSONField | `{attendance: true, finance: true, ...}` — controls feature gating |
| mark_mappings | JSONField | `{PRESENT: ["P","✓"], ABSENT: ["A","X"], ...}` |
| register_config | JSONField | `{orientation, data_start_col, roll_number_col, ...}` |
| ai_config | JSONField | AI pipeline config: thresholds, providers, auto-tune settings |
| exam_config | JSONField | `{weighted_average_enabled: false}` — per-school exam calculation toggle |
| organization | FK → Organization | Nullable |
| is_active | BooleanField | |

### UserSchoolMembership
| Field | Type | Notes |
|-------|------|-------|
| user | FK → User | |
| school | FK → School | |
| role | CharField | Per-school role (can differ from User.role) |
| is_default | BooleanField | Default school for this user |

**Unique constraint:** (user, school)

---

## students — Student Management

### Class
| Field | Type | Notes |
|-------|------|-------|
| school | FK → School | |
| name | CharField | e.g., "Class 1A" |
| section | CharField | e.g., "A" |
| grade_level | IntegerField | Numeric level |
| is_active | BooleanField | |

### Student
| Field | Type | Notes |
|-------|------|-------|
| school | FK → School | |
| class_obj | FK → Class | Current class |
| roll_number | CharField | Display roll number |
| name | CharField | Full name |
| admission_number | CharField | |
| admission_date, date_of_birth | DateField | Nullable |
| gender, blood_group | CharField | |
| address | TextField | |
| parent_phone, parent_name | CharField | |
| guardian_name, guardian_relation, guardian_phone, guardian_email | Various | |
| is_active | BooleanField | |
| status | CharField | ACTIVE, SUSPENDED, WITHDRAWN, TRANSFERRED, GRADUATED |
| user | FK → User | Nullable — linked portal account |

**Student status semantics (important):**
- `Student.is_active` controls record activity.
- `Student.status` is a snapshot lifecycle (for operational states like graduated/withdrawn/transferred/suspended).
- Repeat decisions are tracked in `StudentEnrollment.status` and promotion history events (`REPEATED`), not on `Student.status`.

### StudyHelperMessage
student(FK), role (user/assistant), content, created_at — AI chat history

---

## attendance — AI-Powered Attendance

### AttendanceUpload
| Field | Type | Notes |
|-------|------|-------|
| school | FK → School | |
| class_obj | FK → Class | |
| date | DateField | Attendance date |
| academic_year | FK → AcademicYear | |
| image_url | URLField | Main image (Supabase) |
| status | CharField | PROCESSING → REVIEW_REQUIRED → CONFIRMED (or FAILED) |
| ai_output_json | JSONField | Raw AI output |
| ocr_raw_text | TextField | Raw OCR text |
| structured_table_json | JSONField | Table extraction result |
| confidence_score | FloatField | |
| matched_students | JSONField | `[{student_id, name, status, confidence}]` |
| unmatched_entries | JSONField | `[{raw_text, possible_matches}]` |
| error_message | TextField | |
| created_by, confirmed_by | FK → User | |

### AttendanceRecord
| Field | Type | Notes |
|-------|------|-------|
| school | FK → School | |
| student | FK → Student | |
| date | DateField | |
| status | CharField | PRESENT, ABSENT, LATE, LEAVE |
| source | CharField | AI, MANUAL |
| upload | FK → AttendanceUpload | Nullable |
| academic_year | FK → AcademicYear | |
| notification_sent | BooleanField | |

**Unique constraint:** (school, student, date)

### AttendanceFeedback
upload(FK), student(FK), original_status, corrected_status, correction_type (false_positive/false_negative/roll_mismatch/mark_misread/name_mismatch), notes, created_by(FK)

---

## academic_sessions — Academic Periods

### AcademicYear
school(FK), name, start_date, end_date, is_current (only one per school), is_active

### Term
school(FK), academic_year(FK), name, term_type (TERM/SEMESTER/QUARTER), order, start_date, end_date, is_current

### StudentEnrollment
| Field | Type | Notes |
|-------|------|-------|
| school | FK → School | |
| student | FK → Student | |
| academic_year | FK → AcademicYear | |
| class_obj | FK → Class | |
| roll_number | CharField | **Session-scoped** roll number |
| status | CharField | ACTIVE, PROMOTED, REPEAT, TRANSFERRED, WITHDRAWN, GRADUATED |

**Key concept:** Roll numbers are session-scoped via enrollment, not on Student directly.

---

### SchoolCalendarEntry: who an off day covers
`classes` (master classes) plus `session_classes`, which narrows a listed class to some of its sections. Always decide with `calendar_rules.entry_covers`. `exam_group` marks an entry made by the exam sync; `is_locked` means a person edited or deleted it, so the sync leaves it alone.

## academics — Subjects & Timetable

### Subject
school(FK), name, code, description, is_active

### ClassSubject
school(FK), academic_year(FK), session_class(FK → SessionClass, nullable), class_obj(FK → Class), subject(FK), teacher(FK → StaffMember, nullable), periods_per_week, is_active

**Key changes (2026-04):** `session_class` FK added for section-level subject assignment. Unique constraint changed from `(school, class_obj, subject)` to `(school, academic_year, session_class, subject)`. Deletes are soft (is_active=False). API list endpoint returns a flat list (no pagination). `class_section` and `session_class_display` are emitted as computed fields. Backfill migration clones rows across sections of the same master class. Records with no academic_year are considered orphaned and should be deleted.

### TimetableSlot
school(FK), name, start_time, end_time, slot_type (PERIOD/BREAK/ASSEMBLY), order, is_active

**Note:** Deletes are soft (is_active=False). Supports `is_active` filter param.

### TimetableEntry
school(FK), class_obj(FK), slot(FK), day_of_week (0=Mon..6=Sun), subject(FK, nullable), teacher(FK, nullable)

---

## examinations — Exams & Marks

### ExamType
school(FK), name, weight, is_final, is_test, is_active

`is_test` says whether exams of this type are exams or class tests (never together with `is_final`). Every exam follows its type: lists (`?kind=`), off-day default, the report card's automatic exam, promotion advice and session health use it. Plan: `docs/EXAM_OR_TEST_PLAN.md`.

### Exam
school(FK), exam_type(FK), academic_year(FK), term(FK nullable), name, start_date, end_date, is_published

### ExamSubject
exam(FK), subject(FK), class_obj(FK), max_marks, passing_marks, exam_date, teacher(FK nullable), marking_paper(FK ExamPaper nullable), marking_scheme(JSON nullable)

`marking_scheme` is the list of questions marks are entered for: `[{key, label, title, max}]`, copied from a paper so editing the paper later cannot disturb marks already given. Marks by question open only when the maximums add up to the subject's `total_marks`; nothing is scaled. Rules: `examinations/marking.py`, plan `docs/WORD_PAPER_QUESTION_MARKS_PLAN.md`.

### StudentMark
school(FK), exam_subject(FK), student(FK), marks_obtained, question_marks(JSON nullable), is_absent, remarks

`question_marks` is `{question key: marks}`. `marks_obtained` stays the one total that results, report cards and ranks read. A half-filled student keeps the total they had; saving a different total (Excel, Aura, an old app) removes that student's question marks.

### GradeScale
school(FK), name, min_percentage, max_percentage, grade_point

### Question (NEW M2M: tested_topics)
school(FK), subject(FK), exam_type(FK nullable), question_text, question_image_url(nullable), question_type (MCQ/SHORT/ESSAY/TRUE_FALSE), difficulty_level (EASY/MEDIUM/HARD), marks, option_a, option_b, option_c, option_d, option_a_image_url(nullable), option_b_image_url(nullable), option_c_image_url(nullable), option_d_image_url(nullable), correct_answer, answer_text, answer_image_url(nullable), **tested_topics(M2M → lms.Topic)**, created_by(FK), is_active, created_at, updated_at

**NEW:** `tested_topics` links each question to the curriculum topics it tests. Supports AI question generation by lesson plan topics.

**Diagram Mode (Paper Builder):** `question_image_url`, `option_a_image_url`…`option_d_image_url`, and `answer_image_url` each hold a Supabase Storage URL for a drawn (canvas) or pasted figure attached to that slot — set only via `POST /questions/{id}/diagram/` (never through the create/update serializer), never embedded inline in `question_text`'s HTML. `question_image_url` and the four option URLs render as their own image in both PDF and DOCX export (`paper_export_layout.py` → `pdf_generator.py`/`docx_generator.py`); `answer_image_url` is stored for a future answer-key export and isn't rendered anywhere yet, matching `answer_text`'s current (also unexported) status. See [FRONTEND_COMPONENTS.md](FRONTEND_COMPONENTS.md) for `DiagramCanvas.jsx`.

### ExamPaper (NEW M2M: lesson_plans)
school(FK), exam(FK nullable), exam_subject(FK nullable), class_obj(FK), subject(FK), paper_title, instructions, total_marks, duration_minutes, questions(M2M through PaperQuestion), **lesson_plans(M2M → lms.LessonPlan)**, status (DRAFT/READY/PUBLISHED), generated_by(FK), is_active, created_at, updated_at

**NEW:** `lesson_plans` links papers to lesson plans they assess. Computed properties:
- `covered_topics` — Topics tested via questions in this paper
- `question_topics_summary` — Question count per topic

### PaperQuestion
exam_paper(FK), question(FK), question_order, marks_override(nullable), created_at

**Unique constraint:** (exam_paper, question)

### Worksheet (NEW — 2026-09)
school(FK), class_obj(FK), subject(FK, **nullable**), title, tested_topics(M2M → lms.Topic), instructions, structure(JSON), render_options(JSON), status (DRAFT/READY/PUBLISHED), source (MANUAL/SCAN/BANK), questions(M2M through WorksheetItem), created_by(FK), is_active, created_at, updated_at

Deliberate sibling of `ExamPaper`, not a special case of it — a worksheet is practice/homework with no exam-lifecycle semantics, so it carries no `exam`/`exam_subject`/`total_marks`/`duration_minutes` fields at all (not just nullable versions of them). `subject` is nullable to allow cross-subject/general-revision sheets. `structure`/`render_options` use the exact same shape as `ExamPaper.structure`/`render_options`, so PDF/DOCX export (`paper_export_layout.py`) shares its section/numbering logic between the two models via a `_build_blocks()` helper rather than duplicating it. No answer-key export (scoped out deliberately — worksheets are usually ungraded).

**Endpoints:** `GET/POST /api/examinations/worksheets/`, `GET/PATCH/DELETE /worksheets/{id}/`, `POST /worksheets/ensure-draft/`, `POST /worksheets/{id}/autosave/`, `POST /worksheets/{id}/duplicate/`, `GET /worksheets/{id}/generate-pdf/`, `GET /worksheets/{id}/generate-docx/` — same ensure-draft/autosave/export contract as `ExamPaper`, see `docs/API_ENDPOINTS.md`.

**Frontend:** [WorksheetsPage.jsx](../frontend/src/pages/examinations/WorksheetsPage.jsx) (list) and [WorksheetBuilderPage.jsx](../frontend/src/pages/examinations/WorksheetBuilderPage.jsx) (create/edit — manual composer reusing `RichTextEditor`'s Diagram Mode, question-bank attach via `QuestionBankPicker`, and image-scan import), under Content Creation → Worksheets (`/academics/worksheets`).

### WorksheetItem (NEW — 2026-09)
worksheet(FK), question(FK → examinations.Question, **reused as-is, no separate worksheet-only question model**), item_order, section_key, marks_override(nullable — worksheets are usually ungraded), item_snapshot(JSON), created_at

Through model for `Worksheet.questions`, mirroring `PaperQuestion`'s field names and `get_marks()`/`get_question_data()` methods on purpose, so the shared export-layout code (`paper_export_layout._build_blocks`) can treat either model's rows identically.

**Unique constraint:** (worksheet, question)

### WorksheetUpload (NEW — 2026-09)
school(FK), worksheet(FK, SET_NULL nullable — linked after confirmation), uploaded_by(FK), image_url, group_id(UUID, nullable), page_number, context_class(FK nullable), context_subject(FK nullable), ai_extracted_json(JSON), extraction_confidence, extraction_notes, status (PENDING/PROCESSING/EXTRACTED/REVIEWED/CONFIRMED/FAILED), error_message, created_at, processed_at

Kept as its own model rather than a nullable `worksheet` FK bolted onto `PaperUpload` (would blur "exam paper capture" and "worksheet capture" in one table). The OCR extraction itself (`PaperOCRProcessor`, Google Vision + Groq) is fully shared with the exam-paper scan pipeline — only this thin Django model and its Celery task (`process_worksheet_upload_ocr`) differ, and deliberately skip the multi-page continuation-context building `process_paper_upload_ocr` does (worksheets are almost always single-page). See `docs/ATTENDANCE_PIPELINE.md` for the unrelated (parked) attendance OCR pipeline — this reuses the *examinations* app's OCR processor, not that one.

**Endpoints:** `POST /api/examinations/worksheet-uploads/upload-image/`, `GET /worksheet-uploads/{id}/` (poll), `POST /worksheet-uploads/{id}/confirm/` — same contract as `paper-uploads/`, minus the feedback-learning-loop write (`PaperFeedback` is scoped to `PaperUpload`; worksheets don't get an equivalent, matching the "no answer key" scoping decision for this feature).

### StudentTermAssessment
school(FK), student(FK), academic_year(FK), term(FK nullable — reserved for a future whole-term row, unused by the current monthly workflow), month (1-12), listening/speaking/writing/reading/participation/confidence/social_skills (1-5, nullable), discipline/respect/teamwork/class_participation/responsibility (1-5, nullable), teacher_remark, principal_remark, updated_by(FK, SET_NULL), created_at, updated_at

**Unique constraint:** (student, academic_year, month) — one row per student per month per academic year.

Teacher/admin-entered monthly skill & behaviour snapshot, feeding the Skills Assessment / Behaviour Evaluation / Remarks sections of the student comprehensive report (`reports.generators.student`, see `docs/STUDENT_REPORT_DATA_MAP.md` §6). Entered via `/assessments` (class roster) or the Student Profile "Assessment" tab (single student); see `examinations/views.py`'s `StudentTermAssessment*` views. Non-admin (teacher) saves never overwrite an existing `principal_remark`. `examinations/ai_comments_service.py::generate_term_assessment_remark()` drafts a Teacher/Principal remark from a student's current ratings via Groq (rule-based fallback if unconfigured/unreachable), exposed at `POST student-term-assessment/ai-remark/`.

---

### Exam off days (`exam_off_days.py`)
With `ExamGroup.auto_off_days`, a section is off on school days between its first and last paper (and to the end of the exam with `off_after_last_paper`). `sync_exam_off_days(school, year)` rebuilds them and must be called after any code that changes a paper's date. It never touches past days, hand-made off days, locked entries or days whose register is already marked.

## finance — Fee Management & Accounting

### FeeType Choices
`MONTHLY`, `ANNUAL`, `ADMISSION`, `BOOKS`, `FINE`

### Account
school(FK), name, account_type (CASH/BANK/MOBILE), description, is_default, is_active

### FeeStructure
school(FK), name, class_obj(FK nullable), student(FK SET_NULL nullable), amount, fee_type (FeeType, default=MONTHLY), academic_year(FK), frequency (MONTHLY/QUARTERLY/ANNUAL/ONE_TIME)

### FeePayment
school(FK), academic_year(FK nullable), student(FK SET_NULL nullable), fee_type (FeeType, default=MONTHLY), annual_category(FK nullable), monthly_category(FK nullable), month, year, amount_due, previous_balance, base_monthly_fee(nullable), amount_paid, status (PAID/PARTIAL/UNPAID/ADVANCE), payment_date(nullable), payment_method, receipt_number, notes, collected_by(FK nullable), account(FK nullable), created_at, updated_at

**Unique constraint:** (school, student, month, year, fee_type, annual_category, monthly_category)

**Notes:**
- `resolve_fee_amount(student, fee_type='MONTHLY')` accepts fee type + category inputs and is used by the single-fee generation flow.
- `generate_single` creates one record using the same structure-based logic as bulk generation; for MONTHLY fees it adds carried-forward `previous_balance` to the resolved base amount.
- `FeePayment.save()/delete()` skip MonthlyClosing lock for month=0 records (used by non-MONTHLY fee types).
- Updating a FeePayment recalculates `status`; when a record becomes `UNPAID`, payment metadata such as `payment_date`, `account`, and `receipt_number` is cleared.

**Financial Record Safety:** FeePayment, FeeStructure, OnlinePayment, and StudentDiscount use `on_delete=SET_NULL` on student ForeignKeys. Deleting a student preserves all financial records (student field becomes NULL, displayed as "Deleted Student" in the UI).

**Delete safety (RESTRICT):** links from records that hold history to the setup records they hang off use `on_delete=RESTRICT`, so deleting the setup record is refused (409 via `core.views.custom_exception_handler`) instead of erasing the history: Exam/ExamGroup/StudentTermAssessment/ReportCardOverride → Term, AcademicYear, ExamType; Exam → SessionClass; SessionClass/StudentDiscount/HostelAllocation/TransportAssignment → AcademicYear; Transfer → Account; StudentDiscount → Discount/Scholarship; StudentFeeEnrollment → fee categories; TransportAssignment/TransportAttendance → route, stop; StockTransaction/ItemAssignment → InventoryItem. RESTRICT, not PROTECT, so deleting a whole school still works. Checks that depend on the data (an exam with marks, a section with students, an account with payments) sit in the views (`core.views.DeleteBlocked`). See `docs/DELETE_SAFEGUARDS_PLAN.md`.

### Expense
school(FK), category(FK nullable), amount, date, description, recorded_by(FK nullable), account(FK nullable), is_sensitive, created_at, updated_at

**Audit Trail:** `recorded_by` (WHO recorded it), `created_at` (WHEN created), `updated_at` (WHEN last modified), `date` (business date)

**Safeguards:** 
- Period lock: Cannot modify/delete expenses in closed months
- Audit compliance (v2.1+): `recorded_by` REQUIRED — validated in model.save(). Error if NULL: "recorded_by user is required for all expenses"
- Legacy data: 18 records from seed data (Feb 11, 2026) have NULL recorded_by; documented as test-only limitation

**Note:** Automatically set `recorded_by=request.user` via API. Only use direct ORM for test/seed data that will be cleaned during production refresh.

### OtherIncome
school(FK), category(FK nullable), amount, date, description, recorded_by(FK nullable), account(FK nullable), is_sensitive, created_at, updated_at

**Audit Trail:** Same as Expense. `recorded_by` REQUIRED on all new records (v2.1+).

**Legacy data:** 1 record from seed data (Feb 11, 2026) has NULL recorded_by; documented as test-only limitation.

### Transfer
school(FK), from_account(FK), to_account(FK), amount, date, description, recorded_by(FK nullable), is_sensitive, created_at, updated_at

**Audit Trail:** Same as Expense/OtherIncome. `recorded_by` REQUIRED on all new records (v2.1+).

**Safeguards:**
- Period lock: Cannot modify/delete transfers in closed months
- Audit compliance: `recorded_by` REQUIRED — validated in model.save()
- Data quality: 100% compliant (0 NULL recorded_by) — API enforcement worked from day 1


school(FK), academic_year(FK nullable), name, discount_type (PERCENTAGE/FIXED), value, applies_to (ALL/GRADE_LEVEL/CLASS/STUDENT/SIBLING), target_grade_level(nullable), target_class(FK nullable), start_date, end_date, is_active, max_uses, stackable

### Scholarship
school(FK), academic_year(FK nullable), name, description, scholarship_type (MERIT/NEED/SPORTS/STAFF_CHILD/OTHER), coverage (FULL/PERCENTAGE/FIXED), value, max_recipients, is_active

### StudentDiscount
school(FK), student(FK SET_NULL nullable), discount(FK nullable), scholarship(FK nullable), academic_year(FK), approved_by(FK nullable), approved_at, is_active, notes

### PaymentGatewayConfig
school(FK), provider (JAZZCASH/EASYPAISA), config(JSON), is_active, is_default

### OnlinePayment
school(FK), student(FK SET_NULL nullable), fee_payment(FK), amount, order_id, provider, status, gateway_response(JSON)

---

## hr — Staff Management

### StaffDepartment
school(FK), name, description, is_active

### StaffDesignation
school(FK), name, department(FK), is_active

### StaffMember
school(FK), user(FK), first_name, last_name, email, phone, gender, date_of_birth, photo_url, employee_id, department(FK), designation(FK), employment_type (FULL_TIME/PART_TIME/CONTRACT), employment_status (ACTIVE/ON_LEAVE/TERMINATED/RESIGNED), date_of_joining, date_of_leaving, is_active

### SalaryStructure
staff(FK), basic_salary, allowances(JSON), deductions(JSON), effective_from, is_current

### Payslip
school(FK), staff(FK), salary_structure(FK), month, year, basic_amount, allowances(JSON), deductions(JSON), net_amount, status (DRAFT/APPROVED/PAID), approved_by(FK), paid_date

### LeavePolicy
school(FK), name, leave_type, days_per_year, carry_forward, is_active

### LeaveApplication
school(FK), staff(FK), leave_policy(FK), start_date, end_date, reason, status (PENDING/APPROVED/REJECTED/CANCELLED), reviewed_by(FK)

### StaffAttendance
school(FK), staff(FK), date, status (PRESENT/ABSENT/LATE/LEAVE), check_in, check_out

### PerformanceAppraisal
school(FK), staff(FK), academic_year(FK), review_period, scores(JSON), comments, overall_rating, reviewed_by(FK), status

### TeacherPerformanceConfig
school(OneToOne), weights(JSON, total 100), attendance_cutoff_time (default 11:00), marks_deadline_days, grading_deadline_days, message_reply_hours, homework_per_week, papers_per_month, content_blocks_per_month, bands(JSON), show_rank_to_teachers, enabled (teachers can see their own score), updated_by(FK). Created with defaults on first read.

### TeacherPerformanceSnapshot
school(FK), staff_member(FK), period_start, period_end, overall_score, rank, out_of, breakdown(JSON: the full per-teacher result), config_used(JSON), computed_at. Unique (school, staff_member, period_start, period_end). Written by the monthly freeze (`hr.tasks.freeze_teacher_performance`, Beat 03:15 on the 1st; manual `run_scheduled_jobs --teacher-performance`).

### Teacher performance report (hr/performance/)
`periods.py` (calendar, leave, pro-rating), `metrics.py` (ten scored measures, whole-school grouped queries), `info.py` (information-only figures), `scoring.py`, `explain.py`, `service.py` (compute), `snapshots.py` (freeze / read / notify), `export.py` (PDF, Excel). Plan: `docs/TEACHER_PERFORMANCE_PLAN.md`. Related new columns: `attendance.AttendanceRecord.marked_by`, `examinations.StudentMark.entered_by`, `lms.ContentBlock.created_by`, and `core.UserActiveDay` (one row per user per day, written on sign-in and token refresh).

### Permissions (hr/permissions.py)
- **IsManagerOrAdminOrReadOnly** — Full write access for ADMIN_ROLES + MANAGER; read-only otherwise (renamed from `IsHRManagerOrAdminOrReadOnly`)
- **CanManageOwnLeaveApplication** — Leave self-service: HR_WRITE_ROLES get full CRUD; a TEACHER may only `create`/`cancel` their own `LeaveApplication` (object-level check on `obj.staff_member.user_id`), and cannot approve/reject. `LeaveApplicationViewSet.get_queryset()` additionally scopes a TEACHER to their own applications, and `perform_create()` forces `staff_member` to the requesting teacher's `staff_profile`.

---

## admissions — CRM Workflow

### AdmissionEnquiry
school(FK), student_name, parent_name, contact_phone, email, class_applied(FK nullable), status (ENQUIRY/FOLLOWUP/VISIT/ADMITTED/REJECTED/WITHDRAWN), source, notes, academic_year(FK), created_by(FK)

### AdmissionNote
enquiry(FK), note, created_by(FK), created_at

**Key:** `batch-convert` action converts enquiries directly into Student records. Accepts optional `generate_fees` (bool) and `fee_types` (list of FeeType choices, e.g. `["MONTHLY", "ADMISSION"]`) parameters to auto-create FeePayment records during conversion.

---

## notifications — Communication System

### Dispatch architecture

Inline (request-time) sends go through `NotificationEngine.send()` in `notifications/engine.py`: render template → check `SchoolNotificationConfig` + per-user `NotificationPreference` → dispatch to the channel handler (`channels/in_app.py`, `channels/whatsapp.py`, `channels/email.py`, `channels/expo.py`) → write a `NotificationLog` row. Successful `IN_APP` sends fan out to `PUSH` automatically.

Scheduled / batched sends are Celery Beat tasks defined in `CELERY_BEAT_SCHEDULE` (see `config/settings.py`). They iterate active schools and call into the same trigger functions, so all per-school config toggles and recipient resolvers apply uniformly. **Production needs `ENABLE_CELERY=true` and `ENABLE_CELERY_BEAT=true` in `render.yaml`** — otherwise none of the scheduled tasks below fire and the `/notifications?tab=Settings` toggles do nothing automated.

Admin/principal recipient resolution (`notifications/recipients.py::get_admin_users`) spans the **entire Organization**: branch-scoped notifications still reach org-level admins whose `UserSchoolMembership` row sits on a sibling school. Per-student parent resolution goes through `ParentChild` links; per-student user resolution goes through `StudentProfile.user_profile`.

### NotificationTemplate
school(FK), name, event_type (FEE_DUE/ABSENCE/EXAM/GENERAL), channel (IN_APP/EMAIL/WHATSAPP/PUSH), subject_template, body_template (supports `{{amount}}`, `{{month}}`), is_active

**Usage notes:**
- Manual Send/Broadcast endpoints accept explicit `title`/`body`; these take priority over template rendering.
- Template rendering is fallback behavior in `NotificationEngine` when explicit body is not provided.
- Templates are primarily authored for manual sends and reusable admin broadcasts; automation flows may optionally reuse them.

### NotificationLog
school(FK), template(FK nullable), channel, event_type, recipient_type, recipient_identifier, title, body, status (PENDING/SENT/DELIVERED/FAILED/READ), metadata(JSON), sent_at

**Operational APIs:**
- `POST /api/notifications/broadcast/preview/` returns filtered recipient count + samples before send.
- `POST /api/notifications/broadcast/` supports optional targeting filters: `class_obj_id`, `session_class_id`, `academic_year_id`.

### SchoolNotificationConfig
school(OneToOne), whatsapp_enabled, in_app_enabled, email_enabled, push_enabled(deprecated — push follows in_app_enabled), quiet_hours_start/end, fee_reminder_day, daily_absence_summary_time, smart_scheduling_enabled

**Trigger toggles (all BooleanField, default=True unless noted):**
- `absence_notification_enabled` — WhatsApp to parent + IN_APP to admins when student marked absent
- `fee_reminder_enabled` — WhatsApp to parents with unpaid/partial fees (monthly, 5th)
- `fee_overdue_enabled` — WhatsApp to parents with fully unpaid fees from prior month (weekly Monday)
- `exam_result_enabled` — WhatsApp to parent when exam result published (trigger unwired — future)
- `daily_absence_summary_enabled` — legacy flag (default=False); replaced by `daily_report_enabled`
- `transport_notification_enabled` — transport update push/in-app (bus departed, arriving, completed)
- `class_teacher_fee_reminder_enabled` — IN_APP to each class teacher listing pending-fee students (10th & 15th)
- `lesson_plan_notification_enabled` — IN_APP to students in a class when a lesson plan is published
- `daily_report_enabled` — IN_APP daily school report to SCHOOL_ADMIN + PRINCIPAL at 5 PM

---

### In-App Notification Reference (all channels=IN_APP)

| Trigger function | Recipients | Who receives (selection rule) | Event type | When fired | Config flag |
|---|---|---|---|---|---|
| `trigger_absence_notification` | SCHOOL_ADMIN, PRINCIPAL (org-wide) | All active SCHOOL_ADMIN/PRINCIPAL memberships across sibling schools in the same Organization (deduped by user) | `ABSENCE` | Whenever attendance record is saved as ABSENT (upload confirm, manual bulk entry, face attendance). The per-student fan-out is suppressed at request time when smart scheduling is enabled — the `scheduled-absence-in-app-digest` Beat task consolidates them at 08:00/09:00/10:00. | `absence_notification_enabled` |
| `trigger_class_teacher_fee_pending` | Class teacher (one per class) | Active `ClassTeacherAssignment` users for that school/class; one notification per assignment with pending fees | `FEE_DUE` | Celery beat: 10th & 15th of month at 09:00 | `class_teacher_fee_reminder_enabled` |
| `trigger_class_teacher_attendance_pending` | Class teacher (one per class) | Active `ClassTeacherAssignment` users where teacher has staff status PRESENT and class attendance is still unmarked by 11:00 on non-OFF day | `GENERAL` | Celery beat: daily at 11:00 | — |
| `trigger_lesson_plan_published` | All students in the class (with user accounts) | Active students in lesson plan class where linked user account exists | `GENERAL` | LessonPlan publish action (`POST /api/lms/lesson-plans/{id}/publish/`) | `lesson_plan_notification_enabled` |
| `trigger_daily_school_report` | SCHOOL_ADMIN, PRINCIPAL | Active school memberships with role in SCHOOL_ADMIN/PRINCIPAL | `GENERAL` | Celery beat: daily at 17:00 | `daily_report_enabled` |
| `trigger_general` | Caller-supplied users (default: all admins+teachers) | Explicit `recipient_users` list or default role-filtered users in school | `GENERAL` | Ad-hoc / manual announcements | — |

**trigger_absence_notification body:**
> "Ahmed Ali was marked absent on 21 April 2026"
> Title: "Absence: Ahmed Ali (Class 5A)"

**trigger_class_teacher_fee_pending body:**
> "Dear Ayesha Khan, following fee are still pending:
> 1. Student Name (5000)
> 2. Student Name (1900)
> 3. Student Name (1200)"
> Title: "Fee Pending — Class 5A (April 2026)"

**trigger_class_teacher_attendance_pending body (11:00 reminder):**
> "Dear Ayesha Khan, you are class teacher of class 5A, Please mark attendance"
> Title: "Attendance Reminder - 5A"

**trigger_lesson_plan_published body:**
> "A new Mathematics lesson plan has been published for 21 April 2026.
> Objectives: …" (first 200 chars)
> Title: "New Lesson Plan: [plan title]"

**trigger_daily_school_report body (5 PM daily):**
> "Daily School Report — School Name (21 April 2026)
> 📋 Student Attendance
>   Present: 120  |  Absent: 8  |  Total: 128  |  Rate: 93.8%
> 📚 Lesson Plans
>   Published: 5  |  Draft: 2
> 💰 Fee Status (this month)
>   Students with pending/partial fees: 34
> 🏖 Staff Leave
>   Staff on approved leave today: 1"
> Title: "Daily Report — 21 April 2026"

### NotificationPreference
school(FK), user(FK nullable), student(FK nullable), channel, event_type, is_enabled

---

## messaging — Internal Messaging

### MessageThread
id(UUID PK), school(FK), message_type (ADMIN_STAFF/TEACHER_PARENT/TEACHER_STUDENT/GENERAL), student(FK nullable), subject, created_by(FK), is_active, created_at, updated_at

### ThreadParticipant
thread(FK), user(FK), last_read_at, joined_at. Unique: (thread, user)

### Message
thread(FK), sender(FK), body, created_at

**Key:** Thread-based messaging system. Admins can message any staff. Teachers can message parents/students of classes they teach (validated via ClassSubject). Recipients endpoint returns role-filtered available contacts. Thread reuse: if a thread already exists between same two users + same student context, messages are appended.

---

## parents — Parent Portal

### ParentProfile
user(OneToOne), phone, address

### ParentChild
parent(FK → ParentProfile), student(FK), relationship

### ParentLeaveRequest
school(FK), parent(FK), student(FK), start_date, end_date, reason, status (PENDING/APPROVED/REJECTED), reviewed_by(FK)

### ParentMessage
school(FK), thread_id(UUID), sender(FK), recipient(FK), content, is_read, read_at

---

## lms — Learning Management

### Book
school(FK), class_obj(FK), subject(FK), title, author, publisher, edition, language (en/ur/ar/sd/ps/pa/other), description, is_active, created_at, updated_at

### Chapter
book(FK), title, chapter_number, description, is_active, created_at, updated_at
Unique: (book, chapter_number)

### Topic
chapter(FK), title, topic_number, description, estimated_periods (default 1), is_active, created_at, updated_at
Unique: (chapter, topic_number)

**NEW Properties:**
- `is_covered` — Has active lesson plans teaching this topic
- `is_tested` — Has active questions testing this topic
- `test_question_count` — Count of active test questions
- `lesson_plan_count` — Count of active lesson plans

**NEW Reverse Relations:**
- `test_questions` (from examinations.Question.tested_topics)
- `exam_papers` (via test_questions → PaperQuestion → ExamPaper)

### LessonPlan
school(FK), academic_year(FK), class_obj(FK), subject(FK), teacher(FK), title, description, objectives, lesson_date, duration_minutes (default 40), materials_needed, teaching_methods, planned_topics (M2M → Topic), display_text (computed), content_mode (TOPICS/FREEFORM), ai_generated (bool), status (DRAFT/PUBLISHED), is_active

**NEW (Phase 1.4 - Curriculum Integration):**
- **Reverse relation:** `exam_papers` (from examinations.ExamPaper.lesson_plans) — Papers that assess this lesson

### Assignment
school(FK), academic_year(FK), class_obj(FK), subject(FK), teacher(FK), title, description, instructions, assignment_type (HOMEWORK/PROJECT/CLASSWORK/LAB), due_date, total_marks, attachments_allowed, status (DRAFT/PUBLISHED/CLOSED), is_active

### AssignmentSubmission
assignment(FK), student(FK), school(FK), submission_text, file_url, file_name, submitted_at, status (PENDING/SUBMITTED/LATE/GRADED/RETURNED), marks_obtained, feedback, graded_by(FK), graded_at
Unique: (assignment, student)

---

## transport — Transport & GPS

### TransportRoute
school(FK), name, description, is_active

### TransportStop
route(FK), name, latitude, longitude, order, pickup_time, drop_time

### TransportVehicle
school(FK), registration_number, vehicle_type, capacity, driver_name, driver_phone, is_active

### TransportAssignment
school(FK), student(FK), route(FK), stop(FK), vehicle(FK nullable), academic_year(FK)

### TransportAttendance
school(FK), student(FK), route(FK), date, boarding_status (BOARDED/NOT_BOARDED/ABSENT), direction (PICKUP/DROP)

---

## library — Library Management

### BookCategory
school(FK), name, description, is_active

### Book
school(FK), category(FK), title, author, isbn, publisher, total_copies, available_copies, location, is_active

### BookIssue
school(FK), book(FK), student(FK nullable), staff(FK nullable), issue_date, due_date, return_date, fine_amount, status (ISSUED/RETURNED/OVERDUE/LOST)

### LibraryConfiguration
school(OneToOne), max_books_per_student, loan_period_days, fine_per_day

---

## hostel — Hostel Management

### Hostel
school(FK), name, hostel_type (BOYS/GIRLS/MIXED), warden(FK → StaffMember nullable), capacity, is_active

### Room
hostel(FK), room_number, floor, capacity, current_occupancy, room_type, is_active

### HostelAllocation
school(FK), student(FK), room(FK), start_date, end_date, status (ACTIVE/VACATED)

### GatePass
school(FK), student(FK), reason, out_date, expected_return, actual_return, status (PENDING/APPROVED/REJECTED/OUT/RETURNED), approved_by(FK)

---

## inventory — Inventory Tracking

### InventoryCategory
school(FK), name, description, is_active

### Vendor
school(FK), name, contact_person, phone, email, address, is_active

### InventoryItem
school(FK), category(FK), name, sku, unit, current_stock, minimum_stock, unit_price, location, is_active

### ItemAssignment
school(FK), item(FK), assigned_to(FK → User), quantity, assigned_date, return_date, status (ASSIGNED/RETURNED)

### StockTransaction
school(FK), item(FK), transaction_type (PURCHASE/ISSUE/RETURN/ADJUSTMENT), quantity, unit_price, total_amount, vendor(FK nullable), reference_number, remarks, date, recorded_by(FK)

---

## reports — Report Generation & Letter Composer

### GeneratedReport
school(FK), report_type (ATTENDANCE_DAILY/ATTENDANCE_MONTHLY/ATTENDANCE_TERM/FEE_COLLECTION/FEE_DEFAULTERS/FEE_RECEIPT/STUDENT_PROGRESS/CLASS_RESULT/STUDENT_COMPREHENSIVE), title, parameters(JSON), file_url, file_content(Binary nullable), format (PDF/XLSX), generated_by(FK nullable), created_at

**Key:** PDF reports generated async via Celery (BackgroundTask). XLSX reports generated synchronously. Report generators in `reports/generators/` — attendance, fee, academic, student modules.

### CustomLetter
school(FK), recipient(TextField max 500), subject(CharField max 200), body_text(TextField), line_spacing (single/1.5/double), template_type (custom/experience/termination/warning/appreciation/leave_approval/salary_increment/transfer), created_by(FK nullable), created_at, updated_at

**Key:** Letter Composer feature for HR. 7 built-in templates with `{placeholder}` support (employee_name, employee_id, department, designation, date_of_joining, school_name). PDF generation uses school `letterhead_url` as full-page background via reportlab canvas. AI draft endpoint uses Groq LLM to generate letter content from natural language prompts.

---

## face_attendance — Camera-Based Face Attendance

Uses `face_recognition` (dlib) for face detection, embedding generation, and class-scoped matching. Runs parallel to the existing OCR attendance pipeline. See `docs/FACE_ATTENDANCE.md` for full architecture.

### FaceAttendanceSession
id(UUID PK), school(FK), class_obj(FK), academic_year(FK nullable), date, status (UPLOADING/PROCESSING/NEEDS_REVIEW/CONFIRMED/FAILED), error_message, image_url, total_faces_detected, faces_matched, faces_flagged, faces_ignored, thresholds_used(JSON), celery_task_id, created_by(FK), confirmed_by(FK nullable), confirmed_at(nullable), created_at, updated_at

### StudentFaceEmbedding
student(FK), school(FK), embedding(Binary — 128-d numpy float64), embedding_version, source_image_url, quality_score, is_active, created_at

### FaceDetectionResult
session(FK), face_index, bounding_box(JSON), face_crop_url, quality_score, embedding(Binary nullable), matched_student(FK nullable), confidence, match_status (AUTO_MATCHED/FLAGGED/IGNORED/MANUALLY_MATCHED/REMOVED), match_distance(nullable), alternative_matches(JSON), created_at

---

## AI Chatbot Agents

Four LLM-powered chatbot agents provide natural language interfaces across the platform. All use **Groq LLM (llama-3.3-70b-versatile)** with multi-round tool calling (up to 3 rounds per query) and conversation history (last 10 messages).

### Architecture: Multi-Round Tool Calling
```
User message → Build [system prompt + last 10 history messages + user message]
  → LLM responds
    → JSON tool call? → Execute tool → Append result → LLM again (up to 3 rounds)
    → Plain text? → Return as final answer
```
All agents use dict-based dispatch for tool execution. When an entity is not found, agents suggest similar names ("Did you mean: ...?").

---

### 1. Finance AI Chat
**File:** `backend/finance/ai_agent.py` — **Class:** `FinanceAIAgent`
**Endpoint:** `POST /api/finance/ai-chat/`
**History model:** `FinanceAIChatMessage`

**18 Tools:**
| # | Tool | Purpose |
|---|------|---------|
| 1 | `get_fee_collection_summary` | Collection stats for a month/year |
| 2 | `get_pending_fees` | Students with unpaid fees (by class) |
| 3 | `get_expense_summary` | Expenses grouped by category |
| 4 | `get_account_balances` | All account balances |
| 5 | `get_class_fee_comparison` | Fee collection compared across classes |
| 6 | `get_student_fee_history` | Individual student fee records |
| 7 | `get_daily_transactions` | Payments + expenses for a date |
| 8 | `get_income_vs_expense` | Revenue vs expense breakdown for a period |
| 9 | `get_fee_structure` | Fee amounts per class/type |
| 10 | `get_payment_method_analysis` | CASH vs BANK vs ONLINE breakdown |
| 11 | `get_scholarships_summary` | Active scholarships + recipient counts |
| 12 | `get_discounts_impact` | Total discounts by type + beneficiaries |
| 13 | `get_online_payment_status` | Online payment success/failure rates |
| 14 | `get_monthly_closing_status` | Which months are closed/open |
| 15 | `get_fee_defaulters` | Chronic defaulters (2+ months unpaid) |
| 16 | `get_collection_trend` | Month-over-month collection trend |
| 17 | `get_transfer_history` | Inter-account transfers |
| 18 | `get_top_expenses` | Largest expenses by amount |

---

### 2. Parent Communication AI Chat
**File:** `backend/notifications/ai_agent.py` — **Class:** `ParentCommunicationAgent`
**Endpoint:** `POST /api/notifications/ai-chat/`
**History model:** `NotificationAIChatMessage`

**15 Tools:**
| # | Tool | Purpose |
|---|------|---------|
| 1 | `get_student_info` | Basic student details |
| 2 | `get_attendance_summary` | Attendance % and absent days |
| 3 | `get_fee_status` | Pending/paid fees |
| 4 | `draft_message` | Draft a parent notification |
| 5 | `get_class_list` | All classes in school |
| 6 | `get_exam_performance` | Marks, grades, pass/fail per exam |
| 7 | `get_assignment_status` | Pending/submitted/graded assignments |
| 8 | `get_detailed_attendance` | Day-by-day attendance with absence dates |
| 9 | `get_transport_status` | Route, stop, boarding history |
| 10 | `get_class_teacher_info` | Teacher names per subject for a class |
| 11 | `get_communication_preferences` | Channel opt-in/opt-out for a student |
| 12 | `get_leave_requests` | Parent leave requests for a student |
| 13 | `get_financial_aid_status` | Scholarships/discounts applied |
| 14 | `get_notification_history` | Past notifications sent to a student |
| 15 | `get_curriculum_progress` | Recent/upcoming lessons for a class |

**Cross-app imports:** examinations, lms, transport, academics, hr, parents, finance

---

### 3. Academics AI Chat
**File:** `backend/academics/ai_engine.py` — **Class:** `AcademicsAIAgent`
**Endpoint:** `POST /api/academics/ai-chat/`
**History model:** `AcademicsAIChatMessage`

**13 Tools:**
| # | Tool | Purpose |
|---|------|---------|
| 1 | `get_class_schedule` | Full timetable for a class |
| 2 | `get_teacher_schedule` | Teacher's weekly timetable |
| 3 | `get_subject_distribution` | Subjects and teachers per class |
| 4 | `get_free_periods` | Available slots for a class or teacher |
| 5 | `get_teacher_workload` | Periods per week per teacher |
| 6 | `get_class_overview` | All classes with student counts |
| 7 | `get_quality_score` | Timetable quality score (5 metrics) — wraps `TimetableQualityScorer` |
| 8 | `find_substitute` | Find cover for absent teacher — wraps `SubstituteTeacherFinder` |
| 9 | `get_curriculum_gaps` | Missing subjects/periods/teachers — wraps `CurriculumGapAnalyzer` |
| 10 | `resolve_conflict` | Alternative slots/teachers/swaps — wraps `ConflictResolver` |
| 11 | `get_workload_analysis` | Overloaded/underloaded teachers — wraps `WorkloadAnalyzer` |
| 12 | `get_room_usage` | Room occupancy + empty rooms |
| 13 | `compare_schedules` | Side-by-side class or teacher comparison |

Tools 7-11 wrap existing algorithm classes defined in the same file (`TimetableQualityScorer`, `SubstituteTeacherFinder`, `CurriculumGapAnalyzer`, `ConflictResolver`, `WorkloadAnalyzer`).

---

### 4. Study Helper AI Chat
**File:** `backend/students/study_helper_service.py` — **Class:** `StudyHelperService`
**Endpoint:** `POST /api/students/portal/study-helper/`
**History model:** `StudyHelperMessage`

**Hybrid architecture:** Combines free-form study help (explanations, quizzes, study tips) with data lookup tools. Content safety filters on input and output.

**8 Tools:**
| # | Tool | Purpose |
|---|------|---------|
| 1 | `get_my_marks` | Student's exam results (filterable by exam/subject) |
| 2 | `get_my_assignments` | Pending/submitted/graded assignments |
| 3 | `get_topic_details` | Book chapters and topics for a subject |
| 4 | `get_my_attendance` | Attendance record for last N days |
| 5 | `get_exam_schedule` | Upcoming exam dates and subjects |
| 6 | `get_lesson_materials` | Lesson plan attachments for a subject |
| 7 | `get_grade_targets` | Marks needed for each grade |
| 8 | `get_teacher_feedback` | Feedback from graded submissions |

**Context enrichment:** System prompt includes student's weak subjects (lowest marks), upcoming exams (next 14 days), and class/section info.

**Safety features:** Input regex filtering for unsafe content, output safety check, rate limiting (20 msgs/hour), max 500 char input.
