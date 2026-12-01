# Mobile app and web API coverage

Generated 2026-12-01 by `python scripts/mobile_api_gap.py` (rerun it after each batch).
The web calls **728** distinct endpoints. The mobile app calls **604** of them (**124 not called**). Mobile-only endpoints (the web never calls them): **27**.

A call whose URL is a bare variable is not seen (none exist today, checked 2026-11-02); nested template strings are handled. This file is a reference; the plan is `MOBILE_WEB_BALANCE_PLAN.md`.

## 1. Endpoints only the mobile app uses (goal: zero)

These are calls the web never makes. For each, the aim is to replace it with an endpoint the web already uses, unless the phone truly needs something new (push token, driver tracking).

| Endpoint | What it is for | Mobile file | Replace with |
|---|---|---|---|
| `DELETE /api/auth/unregister-push-token/` | Phone push notifications | services/api.ts | Cannot: the web has no push. Keep (signed off 2026-11-01). |
| `DELETE /api/finance/income-categories/{}/` |  | services/api.ts |  |
| `GET /api/admissions/followups/{}/` | Admissions follow-ups | services/api.ts | Likely a false positive: web calls `followups/today` and `followups/overdue` literally. Check. |
| `GET /api/attendance/records/register_data/` |  | services/api.ts |  |
| `GET /api/bootstrap/teacher-dashboard/` |  | services/api.ts |  |
| `GET /api/messaging/unread-count/` |  | services/api.ts |  |
| `GET /api/notifications/logs/` |  | services/api.ts |  |
| `GET /api/parents/admin/leave-requests/` |  | services/api.ts |  |
| `GET /api/reports/list/` |  | services/api.ts |  |
| `GET /api/schools/directory/` |  | services/api.ts |  |
| `GET /api/transport/route-journey/active/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |
| `GET /api/transport/route-journey/history/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |
| `GET /api/transport/route-journey/track/{}/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |
| `PATCH /api/finance/fee-structures/{}/` |  | services/api.ts |  |
| `PATCH /api/finance/income-categories/{}/` |  | services/api.ts |  |
| `PATCH /api/finance/other-income/{}/` |  | services/api.ts |  |
| `PATCH /api/parents/admin/leave-requests/{}/review/` |  | services/api.ts |  |
| `POST /api/academics/class-subjects/` |  | services/api.ts |  |
| `POST /api/admissions/enquiries/{}/notes/` |  | services/api.ts |  |
| `POST /api/auth/register-push-token/` | Phone push notifications | services/api.ts | Cannot: the web has no push. Keep (signed off 2026-11-01). |
| `POST /api/examinations/exam-groups/{}/update-date-by-subject/` |  | services/api.ts |  |
| `POST /api/examinations/questions/{}/remove_diagram/` |  | services/api.ts |  |
| `POST /api/hr/qualifications/` |  | services/api.ts |  |
| `POST /api/lms/lesson-plans/bulk_create/` |  | services/api.ts |  |
| `POST /api/transport/route-journey/end/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |
| `POST /api/transport/route-journey/start/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |
| `POST /api/transport/route-journey/update/` | Driver bus tracking (start, update, end, active, history) | services/api.ts | The web already has `transport/route-journey/*` with the same purpose. Candidate to switch to it. |

## 2. Coverage by feature (plain words)

Each row groups related endpoints. "Used" is how many of the web's endpoints for that feature the mobile app also calls.

| Area | Feature | Used | Status | Note |
|---|---|---|---|---|
| Academic sessions | Academic calendar | 6 of 9 | Mostly used |  |
| Academic sessions | Academic years | 6 of 6 | Fully used |  |
| Academic sessions | Enrollments and promotion | 1 of 12 | Partly used | Web only (promotion) |
| Academic sessions | Risk scores | 2 of 2 | Fully used |  |
| Academic sessions | Sections | 7 of 7 | Fully used |  |
| Academic sessions | Session health | 2 of 2 | Fully used |  |
| Academic sessions | Setup wizard | 0 of 1 | Not used | Web only |
| Academic sessions | Terms | 6 of 6 | Fully used |  |
| Academics | AI analytics | 0 of 2 | Not used | Version 2 |
| Academics | AI assistant | 3 of 3 | Fully used |  |
| Academics | Class teachers | 6 of 6 | Fully used |  |
| Academics | Periods and breaks | 4 of 6 | Mostly used |  |
| Academics | Subjects | 5 of 6 | Mostly used |  |
| Academics | Subjects of each class | 4 of 7 | Partly used |  |
| Academics | Timetable | 10 of 11 | Mostly used |  |
| Admissions | Conversion likelihood | 1 of 1 | Fully used |  |
| Admissions | Enquiries | 8 of 8 | Fully used |  |
| Attendance | Anomalies | 2 of 2 | Fully used |  |
| Attendance | Daily attendance and register | 4 of 11 | Partly used |  |
| Attendance | Face attendance | 10 of 20 | Partly used | Capture and review built; devices and live feed are version 2 |
| Attendance | Photo register (OCR, parked) | 4 of 8 | Partly used | Parked (OCR switched off) |
| Content | Assignments | 10 of 10 | Fully used |  |
| Content | Curriculum | 23 of 24 | Mostly used |  |
| Content | Curriculum content blocks | 10 of 11 | Mostly used | Version 2 |
| Content | Lesson plans | 9 of 11 | Mostly used |  |
| Dashboard | Admin dashboard | 1 of 1 | Fully used |  |
| Dashboard | Leadership insights | 1 of 1 | Fully used |  |
| Exams | Academic risk | 1 of 1 | Fully used |  |
| Exams | Exam groups and date sheets | 12 of 13 | Mostly used |  |
| Exams | Exam subjects | 4 of 4 | Fully used |  |
| Exams | Exam types | 4 of 4 | Fully used |  |
| Exams | Exams | 18 of 18 | Fully used |  |
| Exams | Grade scale | 4 of 4 | Fully used |  |
| Exams | Marks entry | 2 of 4 | Partly used |  |
| Exams | Paper photo scan | 3 of 3 | Fully used |  |
| Exams | Question bank | 7 of 7 | Fully used |  |
| Exams | Question papers | 15 of 15 | Fully used |  |
| Exams | Report cards | 4 of 4 | Fully used |  |
| Exams | Skills and behaviour assessment | 5 of 5 | Fully used |  |
| Exams | Student responses | 2 of 2 | Fully used |  |
| Exams | Worksheets | 12 of 12 | Fully used |  |
| Finance | AI assistant | 3 of 3 | Fully used |  |
| Finance | Accounts and ledger | 12 of 12 | Fully used |  |
| Finance | Discounts and scholarships | 12 of 12 | Fully used |  |
| Finance | Expense and income categories | 6 of 6 | Fully used |  |
| Finance | Expenses | 5 of 5 | Fully used |  |
| Finance | Fee categories | 10 of 10 | Fully used |  |
| Finance | Fee collection | 16 of 16 | Fully used |  |
| Finance | Fee setup | 3 of 4 | Mostly used |  |
| Finance | Financial reports | 1 of 1 | Fully used |  |
| Finance | Other income | 3 of 3 | Fully used |  |
| Finance | Transfers between accounts | 4 of 4 | Fully used |  |
| HR | Departments | 8 of 8 | Fully used |  |
| HR | Leave policies | 4 of 4 | Fully used |  |
| HR | Payroll and payslips | 11 of 11 | Fully used |  |
| HR | Performance reviews | 4 of 4 | Fully used |  |
| HR | Salary | 4 of 4 | Fully used |  |
| HR | Staff attendance | 3 of 3 | Fully used |  |
| HR | Staff directory | 15 of 15 | Fully used |  |
| HR | Staff documents | 8 of 8 | Fully used |  |
| HR | Staff leave | 6 of 6 | Fully used |  |
| HR | Staff risk | 1 of 1 | Fully used |  |
| Hostel | Gate passes | 6 of 6 | Fully used |  |
| Hostel | Hostel overview | 1 of 1 | Fully used |  |
| Hostel | Hostels | 4 of 4 | Fully used |  |
| Hostel | Room allocations | 3 of 3 | Fully used |  |
| Hostel | Rooms | 4 of 4 | Fully used |  |
| Inventory | AI suggestions | 0 of 1 | Not used |  |
| Inventory | Inventory overview | 1 of 1 | Fully used |  |
| Inventory | Items given to staff | 3 of 3 | Fully used |  |
| Inventory | Items, categories, vendors | 12 of 13 | Mostly used |  |
| Inventory | Reorder prediction | 1 of 1 | Fully used |  |
| Inventory | Stock movements | 2 of 2 | Fully used |  |
| Library | Book catalog | 8 of 8 | Fully used |  |
| Library | Issue and return | 4 of 4 | Fully used |  |
| Library | Library overview | 1 of 1 | Fully used |  |
| Library | Library settings | 2 of 2 | Fully used |  |
| Messages | Staff messages | 5 of 6 | Mostly used |  |
| Notifications | AI assistant | 1 of 1 | Fully used |  |
| Notifications | Automatic notification settings | 0 of 3 | Not used | Web only |
| Notifications | Delivery analytics | 0 of 1 | Not used | Version 2 |
| Notifications | Digest | 0 of 1 | Not used | Version 2 |
| Notifications | My inbox | 4 of 5 | Mostly used |  |
| Notifications | Preferences | 0 of 1 | Not used | No web screen either |
| Notifications | Send to a group | 2 of 2 | Fully used |  |
| Notifications | Send to one person | 1 of 1 | Fully used |  |
| Notifications | Templates | 1 of 4 | Partly used | Web only (management) |
| Other | Background tasks | 4 of 5 | Mostly used | Internal |
| Other | User guide progress | 0 of 7 | Not used | Web only |
| Other | examinations paper-blocks | 1 of 1 | Fully used |  |
| Other | examinations paper-parts | 1 of 1 | Fully used |  |
| Other | examinations paper-pictures | 4 of 4 | Fully used |  |
| Other | examinations question-designs | 4 of 4 | Fully used |  |
| Other | finance fee-enrollments | 4 of 6 | Mostly used |  |
| Other | finance kuickpay-admin | 0 of 8 | Not used |  |
| Other | finance kuickpay-status | 0 of 1 | Not used |  |
| Other | finance voucher-settings | 2 of 2 | Fully used |  |
| Other | hr teacher-performance | 6 of 7 | Mostly used |  |
| Parents | Parent admin tools | 9 of 9 | Fully used |  |
| Parents | Parent sign-up | 1 of 1 | Fully used |  |
| Parents | Parent: leave requests | 3 of 3 | Fully used |  |
| Parents | Parent: messages (old) | 0 of 1 | Not used | Replaced by staff messages |
| Parents | Parent: my children | 10 of 10 | Fully used |  |
| Reports | Letters | 8 of 9 | Mostly used | Built (letter composer) |
| Reports | Report PDFs | 2 of 3 | Mostly used | Partly: finance and student reports built |
| School settings | Attendance settings | 1 of 5 | Partly used | Web only |
| School settings | Exam settings | 1 of 1 | Fully used |  |
| School settings | School logo and letterhead | 2 of 2 | Fully used |  |
| School settings | School lookup | 1 of 1 | Fully used |  |
| School settings | School profile | 2 of 2 | Fully used |  |
| School settings | Setup completion | 1 of 1 | Fully used |  |
| Settings | Users and roles | 4 of 6 | Mostly used |  |
| Sign in | Change password | 1 of 1 | Fully used |  |
| Sign in | Forgot password | 3 of 3 | Fully used |  |
| Sign in | Login | 1 of 1 | Fully used |  |
| Sign in | My profile | 4 of 4 | Fully used |  |
| Sign in | Switch school | 1 of 1 | Fully used |  |
| Students | Bulk import and accounts | 1 of 2 | Partly used | Web only |
| Students | Classes | 4 of 4 | Fully used |  |
| Students | Leaving and re-admission | 12 of 13 | Mostly used | Web only (checklist) |
| Students | Remove and restore | 1 of 1 | Fully used |  |
| Students | Student list and form | 3 of 3 | Fully used |  |
| Students | Student portal (own view) | 15 of 15 | Fully used |  |
| Students | Student profile and actions | 23 of 25 | Mostly used |  |
| Super admin | Activity log | 0 of 1 | Not used | Not for mobile |
| Super admin | Brochure | 0 of 4 | Not used | Not for mobile |
| Super admin | Memberships | 0 of 4 | Not used | Not for mobile |
| Super admin | Organizations | 0 of 4 | Not used | Not for mobile |
| Super admin | Schools | 0 of 11 | Not used | Not for mobile (super admin) |
| Transport | Boarding attendance | 2 of 2 | Fully used |  |
| Transport | Routes and stops | 9 of 10 | Mostly used | Version 2 |
| Transport | Student transport | 4 of 4 | Fully used |  |
| Transport | Transport overview | 1 of 1 | Fully used |  |
| Transport | Vehicles | 5 of 5 | Fully used |  |

## 3. Web endpoints the mobile app does not call

### Academic sessions: Academic calendar (3)

- `GET /api/sessions/calendar-entries/coverage/`
- `GET /api/sessions/calendar-entries/holiday-suggestions/`
- `GET /api/sessions/calendar-entries/planning/`

### Academic sessions: Enrollments and promotion (11)

- `GET /api/sessions/enrollments/by_class/`
- `GET /api/sessions/enrollments/promotion-history-pairs/`
- `GET /api/sessions/enrollments/promotion-history/`
- `POST /api/sessions/enrollments/bulk_promote/`
- `POST /api/sessions/enrollments/bulk_reverse_promote/`
- `POST /api/sessions/enrollments/correct-bulk/`
- `POST /api/sessions/enrollments/correct-single/`
- `POST /api/sessions/enrollments/promotion-targets-apply/`
- `POST /api/sessions/enrollments/promotion-targets-preview/`
- `POST /api/sessions/promotion-advisor/`
- `POST /api/sessions/section-allocator/`

### Academic sessions: Setup wizard (1)

- `POST /api/sessions/setup-wizard/`

### Academics: AI analytics (2)

- `GET /api/academics/analytics/`
- `PATCH /api/academics/analytics/`

### Academics: Periods and breaks (2)

- `POST /api/academics/timetable-slots/bulk_create_slots/`
- `POST /api/academics/timetable-slots/suggest_slots/`

### Academics: Subjects (1)

- `GET /api/academics/subjects/gap_analysis/`

### Academics: Subjects of each class (3)

- `GET /api/academics/class-subjects/by_class/`
- `GET /api/academics/class-subjects/workload_analysis/`
- `POST /api/academics/class-subjects/bulk-assign/`

### Academics: Timetable (1)

- `POST /api/academics/timetable-entries/auto_generate/`

### Attendance: Daily attendance and register (7)

- `GET /api/attendance/records/accuracy_stats/`
- `GET /api/attendance/records/daily_report/`
- `GET /api/attendance/records/drift_history/`
- `GET /api/attendance/records/mapping_suggestions/`
- `GET /api/attendance/records/monthly_bulk/`
- `GET /api/attendance/records/threshold_status/`
- `POST /api/attendance/records/tune_thresholds/`

### Attendance: Face attendance (10)

- `GET /api/face-attendance/devices/`
- `GET /api/face-attendance/live/events/`
- `GET /api/face-attendance/sessions/`
- `GET /api/face-attendance/status/`
- `PATCH /api/face-attendance/devices/{}/`
- `POST /api/face-attendance/devices/`
- `POST /api/face-attendance/devices/{}/rotate_key/`
- `POST /api/face-attendance/live/events/{}/confirm/`
- `POST /api/face-attendance/live/events/{}/feedback/`
- `POST /api/face-attendance/live/match/`

### Attendance: Photo register (OCR, parked) (4)

- `DELETE /api/attendance/uploads/{}/`
- `GET /api/attendance/ai-status/`
- `GET /api/attendance/uploads/{}/`
- `POST /api/attendance/uploads/{}/reprocess/`

### Content: Curriculum (1)

- `GET /api/lms/topics/{}/standards/`

### Content: Curriculum content blocks (1)

- `GET /api/lms/content-blocks/{}/`

### Content: Lesson plans (2)

- `GET /api/lms/lesson-plans/my_classes/`
- `GET /api/lms/lesson-plans/{}/`

### Exams: Exam groups and date sheets (1)

- `DELETE /api/examinations/exam-groups/{}/`

### Exams: Marks entry (2)

- `GET /api/examinations/marks/download_template/`
- `PATCH /api/examinations/marks/{}/`

### Finance: Fee setup (1)

- `POST /api/finance/fee-structures/`

### Inventory: AI suggestions (1)

- `POST /api/inventory/ai-suggest/`

### Inventory: Items, categories, vendors (1)

- `GET /api/inventory/items/{}/`

### Messages: Staff messages (1)

- `PATCH /api/messaging/threads/{}/read/`

### Notifications: Automatic notification settings (3)

- `GET /api/notifications/config/`
- `POST /api/notifications/run/`
- `PUT /api/notifications/config/`

### Notifications: Delivery analytics (1)

- `GET /api/notifications/analytics/`

### Notifications: Digest (1)

- `GET /api/notifications/digest/`

### Notifications: My inbox (1)

- `POST /api/notifications/mark-read-bulk/`

### Notifications: Preferences (1)

- `GET /api/notifications/preferences/`

### Notifications: Templates (3)

- `DELETE /api/notifications/templates/{}/`
- `PATCH /api/notifications/templates/{}/`
- `POST /api/notifications/templates/`

### Other: Background tasks (1)

- `GET /api/tasks/ai-jobs/`

### Other: User guide progress (7)

- `GET /api/guide/progress/mine/`
- `GET /api/guide/progress/overview/`
- `GET /api/guide/progress/overview/export/`
- `GET /api/guide/progress/user/{}/`
- `POST /api/guide/progress/step/`
- `POST /api/guide/progress/sync/`
- `POST /api/guide/progress/video/`

### Other: finance fee-enrollments (2)

- `DELETE /api/finance/fee-enrollments/{}/`
- `PATCH /api/finance/fee-enrollments/{}/`

### Other: finance kuickpay-admin (8)

- `GET /api/finance/kuickpay-admin/bank-accounts/`
- `GET /api/finance/kuickpay-admin/mappings/{}/switch-preview/`
- `PATCH /api/finance/kuickpay-admin/billers/{}/`
- `PATCH /api/finance/kuickpay-admin/mappings/{}/`
- `POST /api/finance/kuickpay-admin/billers/`
- `POST /api/finance/kuickpay-admin/billers/{}/set-enabled/`
- `POST /api/finance/kuickpay-admin/mappings/`
- `POST /api/finance/kuickpay-admin/mappings/{}/set-enabled/`

### Other: finance kuickpay-status (1)

- `GET /api/finance/kuickpay-status/`

### Other: hr teacher-performance (1)

- `PUT /api/hr/teacher-performance/config/`

### Parents: Parent: messages (old) (1)

- `POST /api/parents/messages/`

### Reports: Letters (1)

- `GET /api/reports/custom-letters/{}/`

### Reports: Report PDFs (1)

- `POST /api/reports/generate/`

### School settings: Attendance settings (4)

- `GET /api/schools/mark_mappings/`
- `GET /api/schools/register_config/`
- `PUT /api/schools/mark_mappings/`
- `PUT /api/schools/register_config/`

### Settings: Users and roles (2)

- `POST /api/users/{}/remove_photo/`
- `POST /api/users/{}/upload_photo/`

### Students: Bulk import and accounts (1)

- `POST /api/students/bulk_create/`

### Students: Leaving and re-admission (1)

- `GET /api/student-exits/{}/`

### Students: Student profile and actions (2)

- `POST /api/students/{}/documents/`
- `POST /api/students/{}/purge/`

### Super admin: Activity log (1)

- `GET /api/admin/activity-log/`

### Super admin: Brochure (4)

- `GET /api/admin/brochure/download-pdf/`
- `GET /api/admin/brochure/preview/`
- `GET /api/admin/brochure/sections/`
- `PATCH /api/admin/brochure/sections/{}/`

### Super admin: Memberships (4)

- `DELETE /api/admin/memberships/{}/`
- `GET /api/admin/memberships/`
- `PATCH /api/admin/memberships/{}/`
- `POST /api/admin/memberships/`

### Super admin: Organizations (4)

- `DELETE /api/admin/organizations/{}/`
- `GET /api/admin/organizations/`
- `PATCH /api/admin/organizations/{}/`
- `POST /api/admin/organizations/`

### Super admin: Schools (11)

- `GET /api/admin/schools/`
- `GET /api/admin/schools/bundles/`
- `GET /api/admin/schools/demo_insights/`
- `GET /api/admin/schools/platform_stats/`
- `PATCH /api/admin/schools/{}/`
- `POST /api/admin/schools/`
- `POST /api/admin/schools/bulk_reassign_org/`
- `POST /api/admin/schools/bulk_toggle/`
- `POST /api/admin/schools/{}/activate/`
- `POST /api/admin/schools/{}/apply_bundle/`
- `POST /api/admin/schools/{}/deactivate/`

### Transport: Routes and stops (1)

- `GET /api/transport/routes/{}/`
