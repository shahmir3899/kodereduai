# API Endpoints Reference

All endpoints require JWT auth (`Authorization: Bearer <token>`) and school context (`X-School-ID: <id>`) unless noted.

Pagination: All list endpoints return `{count, next, previous, results}`. Default page_size=20. Use `?page_size=N`.

Refused deletes: a DELETE that would erase history answers **409** with `{detail}` naming what holds it, e.g. *"Class 5 - A has 3 exams, so it can't be deleted. Mark it inactive instead."* This covers terms, academic years, exam types, class sections (exams or students), exams and exam groups with marks (single and `bulk_delete`, all or nothing), accounts (payments, expenses, income, transfers), discounts and scholarships given to students, fee categories with sign-ups, transport routes and stops with students or attendance, and inventory items and categories with stock movements or hand-outs. See `docs/DELETE_SAFEGUARDS_PLAN.md`.

## Auth
| Method | URL | Description |
|--------|-----|-------------|
| POST | /api/auth/login/ | Login. Body: {username, password}. Returns {access, refresh, user} |
| POST | /api/auth/refresh/ | Refresh token. Body: {refresh}. Returns {access, refresh} |
| GET | /api/auth/me/ | Current user profile with schools list |
| PATCH | /api/auth/me/ | Update profile. Body: {first_name, last_name, phone} |
| POST | /api/auth/change-password/ | Body: {old_password, new_password} |
| POST | /api/auth/switch-school/ | Body: {school_id}. Returns {school_id, school_name, role} |
| POST | /api/auth/register-push-token/ | Body: {token, platform} |
| DELETE | /api/auth/unregister-push-token/ | Deactivate push token |

## Users
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/users/ | List users. Params: search, role, is_active |
| POST | /api/users/ | Create user |
| GET/PUT/DELETE | /api/users/{id}/ | User detail |
| POST | /api/users/{id}/reset_password/ | Admin-triggered password reset for another user. Body: `{mode: 'set'\|'email', new_password?, confirm_password?}` (`mode` defaults to `'set'`). SUPER_ADMIN can target any user; SCHOOL_ADMIN/PRINCIPAL are scoped to their own school and further limited by `ROLE_HIERARCHY` (e.g. a PRINCIPAL can't reset a SCHOOL_ADMIN's password) |
| POST | /api/admin/users/create/ | Super admin user creation |

## Schools (Admin)
| Method | URL | Description |
|--------|-----|-------------|
| GET/POST | /api/admin/schools/ | List/create schools |
| GET/PUT/DELETE | /api/admin/schools/{id}/ | School detail |
| GET | /api/admin/schools/platform_stats/ | Platform-wide statistics |
| GET | /api/admin/schools/demo_insights/ | Demo funnel: credential-emails-sent and demo-school-login counts (total + today/last_3d/last_7d), login role breakdown, recent-activity feed. Cached 60s. See "Demo Insights" in `docs/DEMO_SHOWCASE_DATA.md` |
| POST | /api/admin/schools/{id}/activate/ | Activate school |
| POST | /api/admin/schools/{id}/deactivate/ | Deactivate school |
| GET | /api/admin/schools/{id}/stats/ | School statistics |
| GET | /api/admin/modules/ | Module registry |
| GET/POST | /api/admin/organizations/ | Organizations CRUD |
| GET/POST | /api/admin/memberships/ | Memberships CRUD |

## Schools (Regular)
| Method | URL | Description |
|--------|-----|-------------|
| GET/POST | /api/schools/ | List/create schools |
| GET/PUT/PATCH | /api/schools/{id}/ | School detail |
| GET | /api/schools/current/ | Current school detail |
| GET/PUT | /api/schools/mark_mappings/ | Mark mappings config |
| GET/PUT | /api/schools/register_config/ | Register layout config |
| GET/PUT | /api/schools/exam_config/ | Exam configuration (weighted average toggle). PUT body: `{weighted_average_enabled: bool}`. Admin only |
| POST | /api/schools/upload_asset/ | Upload school logo or letterhead. FormData: `file` (image) + `asset_type` ('logo'\|'letterhead'). Max 5MB, JPG/PNG/WebP/SVG. Admin only |
| DELETE | /api/schools/delete_asset/?asset_type=logo | Delete school logo or letterhead from storage. Admin only |
| GET | /api/schools/completion/ | School setup completion timeline with per-module progress |

## Classes
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/classes/ | search, is_active |
| GET/PUT/DELETE | /api/classes/{id}/ | |

## Students
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/students/ | class_obj, session_class_id, academic_year, search, status, is_active |
| GET/PUT/DELETE | /api/students/{id}/ | |
| POST | /api/students/bulk_create/ | Body: [{name, class_obj, roll_number}] |
| POST | /api/students/bulk-create-accounts/ | Create user accounts for students |
| GET | /api/students/by_class/ | class_id |
| GET | /api/students/{id}/profile_summary/ | |
| GET | /api/students/{id}/attendance_history/ | |
| GET | /api/students/{id}/fee_ledger/ | |
| GET | /api/students/{id}/exam_results/ | |
| GET | /api/students/{id}/enrollment_history/ | |
| GET | /api/students/{id}/ai-profile/ | |
| GET/POST | /api/students/{id}/documents/ | |
| DELETE | /api/students/{id}/documents/{doc_id}/ | |
| POST | /api/students/{id}/create-user-account/ | |

**Students list behavior notes:**
- When `academic_year` is provided, `class_name`, `class_obj`, `roll_number`, and `status` are resolved from `StudentEnrollment` for that academic year.
- `Student.status` is operational snapshot lifecycle; repeat/promotion context is tracked in enrollment and promotion history.

### Student Portal
| Method | URL | Description |
|--------|-----|-------------|
| POST | /api/students/portal/register/ | Self-registration |
| GET | /api/students/portal/dashboard/ | Student dashboard |
| GET | /api/students/portal/attendance/ | View attendance |
| GET | /api/students/portal/fees/ | View fees |
| GET | /api/students/portal/kuickpay-bill/ | Own Kuickpay bill to pay (same shape as the parent child bill; `enabled:false` when the school has no Kuickpay) |
| GET | /api/students/portal/timetable/ | View timetable |
| GET | /api/students/portal/results/ | View results |
| GET | /api/students/portal/assignments/ | View assignments |
| GET | /api/students/portal/library/ | View own book issues (StudentLibraryView) |
| GET | /api/students/portal/transport/ | View own route/vehicle/stop assignment (StudentTransportView) |
| POST | /api/students/portal/study-helper/ | AI Study Helper chat. Body: `{message}`. Hybrid: free-form study help + 8 data lookup tools, conversation history. See BACKEND_APPS.md → AI Chatbot Agents |
| POST | /api/students/admin/generate-invite/ | Generate invite link |

## Attendance
| Method | URL | Params |
|--------|-----|--------|
| POST | /api/attendance/upload-image/ | Multipart: image, class_id. Roles: ADMIN + TEACHER (assigned classes) |
| GET | /api/attendance/ai-status/ | |
| GET/POST | /api/attendance/uploads/ | class_obj, status, date. Roles: ADMIN (all) + TEACHER (assigned classes only) |
| GET | /api/attendance/uploads/{id}/ | |
| GET | /api/attendance/uploads/pending_review/ | |
| POST | /api/attendance/uploads/{id}/confirm/ | Body: {matched_students, date}. Roles: ADMIN + TEACHER (own class uploads) |
| POST | /api/attendance/uploads/{id}/reprocess/ | |
| GET | /api/attendance/uploads/{id}/test_image/ | |
| GET | /api/attendance/records/ | class_obj, student, date, status, academic_year |
| GET | /api/attendance/records/{id}/ | |
| GET | /api/attendance/records/daily_report/ | date, academic_year. `total_students` is everyone enrolled; `expected_count` leaves out students whose class or section is off that day (`off_count`; `off_classes` = `[{reason, classes}]`). Measure attendance against `expected_count`; the present/absent/leave/not-marked counts exclude off classes. `is_off_day` is the whole school only. |
| GET | /api/attendance/records/chronic_absentees/ | |
| GET | /api/attendance/records/accuracy_stats/ | |
| GET | /api/attendance/records/threshold_status/ | Current AI thresholds, auto_tune status, tune_history |
| POST | /api/attendance/records/tune_thresholds/ | Toggle auto_tune, manually update thresholds. Body: {auto_tune_enabled, thresholds} |
| GET | /api/attendance/records/drift_history/ | Params: days (default 30). Returns accuracy snapshots + current drift status |
| GET | /api/attendance/records/mapping_suggestions/ | |
| GET | /api/attendance/records/my_classes/ | Returns classes available for attendance (role-aware: admin=all, teacher=assigned via ClassSubject) |
| POST | /api/attendance/records/bulk_entry/ | Body: {class_id, date, entries: [{student_id, status}]} |

### Attendance Anomalies
| Method | URL | Params |
|--------|-----|--------|
| GET | /api/attendance/anomalies/ | is_resolved, anomaly_type, severity, page_size |
| GET | /api/attendance/anomalies/{id}/ | |
| POST | /api/attendance/anomalies/{id}/resolve/ | Body: {resolution_notes} |

**NOTE:** URLs use underscores (`pending_review`, `daily_report`), not hyphens.

## Finance
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/finance/accounts/ | POST returns the new account's `id` |
| GET/PUT/DELETE | /api/finance/accounts/{id}/ | |
| GET | /api/finance/accounts/balances/ | |
| GET | /api/finance/accounts/balances_all/ | |
| POST | /api/finance/accounts/close_month/ | |
| GET | /api/finance/accounts/closings/ | |
| GET | /api/finance/accounts/recent_entries/ | |
| GET | /api/finance/accounts/ledger/ | account_id (required), date_from, date_to, ordering (asc\|desc, default asc), limit (integer, caps entries returned) |
| POST | /api/finance/accounts/{id}/reopen/ | |
| GET/POST | /api/finance/transfers/ | |
| GET/POST | /api/finance/fee-structures/ | class_obj, academic_year, fee_type |
| POST | /api/finance/fee-structures/bulk_set/ | Body: {items: [{class_id, amount, fee_type?}]}. fee_type per item (default MONTHLY) |
| GET/POST | /api/finance/fee-payments/ | student, class_obj, month, year, status, academic_year, fee_type |
| PATCH | /api/finance/fee-payments/{id}/ | Direct inline record updates. Supports `amount_due`, `previous_balance`, `amount_paid`, `payment_date`, `payment_method`, `receipt_number`, `notes`, `account` |
| POST | /api/finance/fee-payments/generate_monthly/ | Scoped to MONTHLY fee_type only. Body supports `conflict_strategy=skip|update|delete_recreate`. With `batch_offset` (+ optional `batch_size`, default 25, max 50, and `changed_before`): one page-driven batch of the scope's students (ordered by id), returns `{total, done, next_offset, result}`; call again until `next_offset` is null. Without it: runs inline (never queued: production has no queue worker) |
| POST | /api/finance/fee-payments/issue_kuickpay_bills/ | Admin roles. Body `year, month, batch_offset` (+ `batch_size`, `class_id`, `session_class_id`, `academic_year`). Issues that month's Kuickpay bills for scope students who have a monthly row, one batch per call: `{enabled, total, done, next_offset, counts}`. Safe to repeat; `enabled:false` when the school has no live Kuickpay |
| POST | /api/finance/fee-payments/generate_single/ | Body: {student, fee_type, month/year, annual_category or monthly_category, conflict_strategy?}. Uses fee structure amount resolution and monthly carry-forward balance logic |
| POST | /api/finance/fee-payments/generate_onetime_fees/ | Body: {student_ids, fee_types, year, month}. Generates non-MONTHLY fee records |
| GET | /api/finance/fee-payments/monthly_summary/ | month, year, fee_type |
| GET | /api/finance/fee-payments/monthly_summary_all/ | |
| GET | /api/finance/fee-payments/fee_summary/ | month, year, fee_type, class_id, session_class_id, academic_year, annual_category, monthly_category, status. Canonical summary for stat cards — returns totals, status counts, by_class (session-class-aware ordering), by_category. Used by both Fee Overview and Fee Collect pages |
| GET | /api/finance/fee-payments/student_ledger/ | student_id |
| POST | /api/finance/fee-payments/bulk_update/ | Body: {ids, amount_paid, account, payment_method, payment_date}. Supports `mode=pay_full` to set each student's paid amount = their total payable (amount_due + previous_balance) |
| POST | /api/finance/fee-payments/bulk_delete/ | |
| GET | /api/finance/fee-payments/resolve_amount/ | student_id, fee_type. Returns resolved fee amount from fee structure (student override > class default) |
| GET | /api/finance/fee-payments/preview_generation/ | fee_type, class_id, year, month. Dry-run preview of fee generation (counts, amounts, per-student details). MONTHLY also returns `missing_kuickpay_numbers`: existing records in scope with no Kuickpay number (0 when Kuickpay is off) |
| GET | /api/finance/fee-payments/vouchers/ | month, year, class/section filters, student_ids, only_unpaid, due_date. A4 PDF (teachers: own sections). Up to 25 missing Kuickpay numbers are issued inline first; more print "Kuickpay number not available yet" and are counted in `X-Kuickpay-Missing`. `format=json`: preview, plus `kuickpay: {enabled, missing_numbers, not_payable: [{student_id, reason}]}` (read-only) |
| POST | /api/finance/fee-payments/voucher_numbers/ | Same query params and scope as `vouchers` (teachers allowed). Issues one batch (25) of the missing Kuickpay numbers: `{enabled, issued, remaining, counts}`; call until `remaining` is 0 |
| POST | /api/finance/fee-payments/generate_annual_fees/ | Body: {class_id?, annual_category_ids[], year, academic_year?, conflict_strategy?}. `conflict_strategy` supports `skip`, `update`, `delete_recreate` |
| GET/POST | /api/finance/expenses/ | category, date range |
| GET | /api/finance/expenses/category_summary/ | |
| GET/POST | /api/finance/other-income/ | |
| GET/POST | /api/finance/discounts/ | |
| GET/POST | /api/finance/scholarships/ | |
| GET/POST | /api/finance/student-discounts/ | student_id, discount_id, scholarship_id, academic_year, is_active. Returns student discount/scholarship assignments with student_name, class_name, discount_name, scholarship_name |
| POST | /api/finance/student-discounts/bulk_assign/ | Body: {discount_id or scholarship_id, class_id or grade_level, academic_year_id}. Assigns to all active students in class/grade. Returns {created, skipped, total_students} |
| GET/POST | /api/finance/gateway-config/ | |
| GET/POST | /api/finance/online-payments/ | |
| POST | /api/finance/online-payments/initiate/ | |
| POST | /api/finance/online-payments/reconcile/ | |
| GET | /api/finance/reports/ | |
| POST | /api/finance/ai-chat/ | Finance AI chat. Body: `{message}`. Multi-round tool calling (18 tools), conversation history. See BACKEND_APPS.md → AI Chatbot Agents |
| POST | /api/finance/fee-predictor/ | Fee prediction |
| GET | /api/finance/fee-breakdown/{student_id}/ | |
| GET | /api/finance/siblings/{student_id}/ | Sibling detection |
| GET | /api/finance/kuickpay-status/ | Super admin only. Kuickpay settings (present/absent, never values), billers, school mappings (each with `status`: LIVE, SCHOOL_OFF, BILLER_OFF, SERVER_OFF or DETAILS_MISSING), recent payments and callbacks, `check_digit_schemes` |
| POST, PATCH | /api/finance/kuickpay-admin/billers/[{id}/] | Super admin only. name, prefix (digits, max 5), mode, consumer_number_length (max 18), check_digit_scheme, institution_id, credentials_key. Prefix/mode/length/scheme locked once the biller has bills. `is_enabled` read-only here (use set-enabled). No delete. Logged to the activity log |
| POST, PATCH | /api/finance/kuickpay-admin/mappings/[{id}/] | Super admin only. school (create only), biller (when the school has open bills, `current_bills: keep|reissue` is required: keep their numbers, or reissue untouched ones from the new biller now), settlement_account (school's own Bank account, via `KuickpaySchoolMapping.clean()`), due_day 1-28. What vouchers print is the school's own choice (`voucher-settings/`). `is_enabled` read-only here (use set-enabled). No delete. Logged. `due_day` is also saved on the school; left out of a create, the school's own day is used |
| POST | /api/finance/kuickpay-admin/{billers,mappings}/{id}/set-enabled/ | Super admin only. Body `{enabled: bool}`. Switching on runs go-live checks (biller: length/format; PROD also integration on, credentials + amount unit set, HTTPS required; mapping: `KuickpaySchoolMapping.clean()`), else 400 `{problems: [...]}`. Switching off is never blocked. Logged |
| GET | /api/finance/kuickpay-admin/mappings/{id}/switch-preview/ | Super admin only. `{open_bills, untouched, with_payment}` for the school, shown before a biller switch |
| GET | /api/finance/kuickpay-admin/bank-accounts/?school={id} | Super admin only. That school's active Bank accounts, for the mapping form |
| GET, PUT | /api/finance/voucher-settings/ | Fee voucher settings: `due_day` (1-28, also saved on the Kuickpay mapping), `voucher_bank_account_ids` (up to 2 active Bank accounts; a wallet is one whose `bank_name` is Easypaisa or JazzCash), `transfer_proof_number` (needed before an account can be added), `voucher_note` (max 150), `print_kuickpay`, `print_office_line`, `voucher_show: {logo, contact, parent_name, discount, signature}` (may be partial), `voucher_stamp` (`line`/`digital`: what prints while `signature` is on), `stamp_name` (max 24, empty = `stamp_name_default`, the shortened school name), `default_copies` (`both`/`student`), `default_only_unpaid`. Finance roles read, admin/principal write; real changes are logged. Read also returns `bank_accounts` (each with `qr`: rows of `1`/`0` or null, `qr_outdated`, `receives_kuickpay`), `strips_per_page` (3, or 2 with two accounts), `kuickpay_enabled`, `contact_line` and `last_change: {at, by}`. For older phone apps: `voucher_bank_account_id` (the first one, also accepted) and `bank_details_locked` (always false). A teacher reads only `due_day`, `strips_per_page` and the two defaults |
| POST | /api/finance/voucher-settings/sample/ | Admin/principal. PDF of one made-up voucher drawn with the settings sent (same fields as the PUT), over the saved ones. Saves nothing |
| POST, DELETE | /api/finance/voucher-settings/qr/ | Admin/principal. POST multipart `{account, image}`: reads the QR code in the picture and keeps only its content; 400 when none is readable or it holds another account's IBAN. DELETE `?account=`: removes it. Both return the voucher settings. A code stops printing when the account's number or IBAN changes |

**NOTE:** Gateway config is at `/api/finance/gateway-config/` NOT `/api/finance/payment-gateways/`.

## HR
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/hr/departments/ | |
| GET/POST | /api/hr/designations/ | |
| GET/POST | /api/hr/staff/ | department, employment_status, search |
| GET | /api/hr/staff/dashboard_stats/ | |
| GET | /api/hr/staff/next-employee-id/ | |
| POST | /api/hr/staff/bulk-create-accounts/ | |
| POST | /api/hr/staff/{id}/create-user-account/ | Body: {username, password, confirm_password, user_role} |
| POST | /api/hr/staff/{id}/link-user-account/ | Body: {user_id}. Link existing user to staff member |
| POST | /api/hr/staff/{id}/unlink-user-account/ | Unlink user from staff (does not delete user) |
| GET/POST | /api/hr/salary-structures/ | |
| GET | /api/hr/salary-structures/current/ | |
| GET/POST | /api/hr/payslips/ | month, year, status |
| DELETE | /api/hr/payslips/{id}/ | DRAFT only |
| POST | /api/hr/payslips/generate_payslips/ | Sync <50 staff, async 50+ |
| POST | /api/hr/payslips/bulk_delete/ | body: { ids: [...] }, DRAFT only |
| GET | /api/hr/payslips/payroll_summary/ | |
| GET | /api/hr/payslips/{id}/download-pdf/ | Returns PDF file |
| POST | /api/hr/payslips/{id}/approve/ | |
| POST | /api/hr/payslips/{id}/mark_paid/ | |
| GET/POST | /api/hr/leave-policies/ | |
| GET/POST | /api/hr/leave-applications/ | status, staff |
| GET | /api/hr/leave-applications/leave_balance/ | |
| POST | /api/hr/leave-applications/{id}/approve/ | |
| POST | /api/hr/leave-applications/{id}/reject/ | |
| POST | /api/hr/leave-applications/{id}/cancel/ | |
| GET/POST | /api/hr/attendance/ | date, staff |
| POST | /api/hr/attendance/bulk_mark/ | |
| GET | /api/hr/attendance/summary/ | |
| GET | /api/hr/attendance/month/ | year, month (default this month; a future month is refused), department, staff_member, search. One row per person with a cell per day, totals, rate and the change from the month before. Non-admins get their own row only |
| GET | /api/hr/attendance/month_export/ | As month/, plus file=pdf (default) or xlsx |
| GET/POST | /api/hr/appraisals/ | |
| GET | /api/hr/teacher-performance/ | start, end (YYYY-MM-DD; default this month). Admin, principal. Ranked list, no missed items. A whole past month that was frozen returns the snapshot (`snapshot: true`, `frozen_at`) |
| GET | /api/hr/teacher-performance/{staff_id}/ | start, end. Admin, principal. One teacher with per-measure missed items and `info` (not scored) |
| GET | /api/hr/teacher-performance/my/ | start, end. The signed-in teacher's own breakdown; rank and out_of are null when the school hides positions; `{enabled: false}` when switched off for teachers; 404 when not on the report |
| GET/PUT | /api/hr/teacher-performance/config/ | Admin, principal. Weights (must total 100), cut-off time, deadlines, targets, bands, show_rank_to_teachers, enabled |
| GET | /api/hr/teacher-performance/explainer/ | Any staff. Info-button text built from the school's settings; `quickest_wins` for a teacher (this month) unless include_mine=0 |
| POST | /api/hr/teacher-performance/export/ | Admin, principal. Body: {start, end, format: PDF\|XLSX}. Returns the file (Excel adds the information columns) |
| GET/POST | /api/hr/qualifications/ | |
| GET/POST | /api/hr/documents/ | |

## Academics
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/academics/subjects/ | search, is_active |
| POST | /api/academics/subjects/bulk_create/ | |
| GET | /api/academics/subjects/gap_analysis/ | |
| GET/POST | /api/academics/class-subjects/ | session_class, class_obj, academic_year, subject, teacher. Returns flat list (no pagination). POST accepts session_class (preferred) or class_obj. academic_year auto-resolved from session_class or current year. Duplicate check is section-aware. DELETE is soft (sets is_active=False) |
| POST | /api/academics/class-subjects/bulk-assign/ | Body: {session_class (preferred) or class_obj, subjects[], teacher?, periods_per_week}. When session_class is provided, assigns only to that section. When only class_obj provided, assigns to all active session classes for that class in current year. |
| GET | /api/academics/class-subjects/by_class/ | class_id |
| GET | /api/academics/class-subjects/workload_analysis/ | |
| GET/POST | /api/academics/timetable-slots/ | |
| POST | /api/academics/timetable-slots/bulk_create_slots/ | |
| POST | /api/academics/timetable-slots/suggest_slots/ | AI suggest |
| GET/POST | /api/academics/timetable-entries/ | class_obj, day_of_week |
| POST | /api/academics/timetable-entries/auto_generate/ | AI auto-generate. Body accepts {algorithm: 'greedy'|'or_tools'} |
| POST | /api/academics/timetable-entries/bulk_save/ | |
| GET | /api/academics/timetable-entries/by_class/ | class_id |
| GET | /api/academics/timetable-entries/quality_score/ | |
| GET | /api/academics/timetable-entries/teacher_conflicts/ | |
| GET | /api/academics/timetable-entries/my_timetable/ | Teacher's own entries. Params: day (MON/TUE/etc), academic_year |
| POST | /api/academics/ai-chat/ | Academics AI chat. Body: `{message}`. Multi-round tool calling (13 tools), conversation history. See BACKEND_APPS.md → AI Chatbot Agents |
| GET | /api/academics/analytics/ | |

## Academic Sessions
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/sessions/academic-years/ | |
| GET | /api/sessions/academic-years/current/ | |
| POST | /api/sessions/academic-years/{id}/set_current/ | |
| GET | /api/sessions/academic-years/{id}/summary/ | |
| GET/POST | /api/sessions/terms/ | academic_year, is_active. DELETE on a term, academic year or exam type answers 409 while it still holds exams, assessments or report card details (a year: also enrolled students) |
| POST | /api/sessions/terms/import-preview/ | Body: {source_academic_year_id, target_academic_year_id, conflict_mode=skip|update, include_inactive=false}. Returns per-term action preview + counts |
| POST | /api/sessions/terms/import-apply/ | Body: {source_academic_year_id, target_academic_year_id, conflict_mode=skip|update, include_inactive=false}. Applies import and returns created/updated/skipped summary |
| GET/POST | /api/sessions/enrollments/ | academic_year, class_obj, student, status (ACTIVE\|PROMOTED\|REPEAT\|TRANSFERRED\|WITHDRAWN\|GRADUATED) |
| GET | /api/sessions/enrollments/by_class/ | class_id, academic_year |
| POST | /api/sessions/enrollments/bulk_promote/ | Body: {source_academic_year, target_academic_year, promotions:[{student_id, target_class_id?, target_session_class_id?, new_roll_number?, action}]}. action: PROMOTE\|GRADUATE\|REPEAT |
| POST | /api/sessions/enrollments/bulk_reverse_promote/ | Body: {source_academic_year, target_academic_year, student_ids[]} |
| GET | /api/sessions/enrollments/promotion-history/ | academic_year, source_academic_year, target_academic_year, source_class, source_session_class, student_id, event_type |
| POST | /api/sessions/enrollments/correct-single/ | Body: {source_academic_year, target_academic_year, student_id, action, target_class_id?, target_session_class_id?, new_roll_number?, reason?, dry_run?} |
| POST | /api/sessions/enrollments/correct-bulk/ | Body: {source_academic_year, target_academic_year, corrections:[...], dry_run?} |
| POST | /api/sessions/promotion-advisor/ | Body: {academic_year, class_id} |
| POST | /api/sessions/setup-wizard/ | |
| GET | /api/sessions/health/ | |
| POST | /api/sessions/section-allocator/ | |
| GET | /api/sessions/attendance-risk/ | |

**Promotion actions:**
- `PROMOTE` moves students to the target class and marks current enrollment as `PROMOTED`.
- `GRADUATE` marks current enrollment as `GRADUATED` (no target class required).
- `REPEAT` keeps student in same class for the target academic year and marks current enrollment as `REPEAT`.

**Correction behavior notes:**
- `correct-single` / `correct-bulk` support re-opening graduated source rows.
- For a graduated source row with no target enrollment, `PROMOTE` or `REPEAT` can create target-year enrollment during correction.
- `GRADUATE` is allowed without an existing target enrollment (terminal confirmation/update path).
- For `REPEAT`, correction logic normalizes stale promoted targets to same-grade repeat targets and resolves the matching target-year session class where possible.

### Calendar off days
`GET /api/sessions/calendar-entries/day-status/?date_from&date_to` answers for one class (`class_id`, `session_class_id` or `student_id`; a student login uses its own class). With no class, only a whole-school off day makes `is_off_day` true. `audience=staff` asks about staff instead of students. Each day also lists `off_class_ids` and `off_session_class_ids`.
Calendar entries accept `session_class_ids` (sections; preferred over `class_ids`) and return `class_names`: the section names of the entry's own academic year, also in `month-view`. `?session_class_id=` lists only what applies to that section. Editing or deleting an automatic entry (`exam_group` set) locks it against the exam sync.

## Examinations
| Method | URL | Params | Description |
|--------|-----|--------|-------------|
| GET/POST | /api/examinations/exam-types/ | | `is_test`: a class test, not an exam; 400 together with `is_final`. Left out on create, it is guessed from the name. `with_usage=true` adds `usage` to each type: exam, year, removed and question counts, latest date, `can_delete` (admin, principal, manager; left out for other roles) |
| GET | /api/examinations/exam-types/{id}/exams/ | | Exams using the type, newest year first; a group is one row (admin, principal, manager) |
| GET | /api/examinations/paper-parts/ | | Question Parts: every part kind with its fields, the picker groups and the built-in designs: the 20 old types' plus 29 made only of parts (`"new": true`, Phases 5 and 6) (`paper_blocks/parts.py`, `designs.py`) |
| GET/POST | /api/examinations/question-designs/ | | Designs saved for the whole school (parts, content removed). POST: any teacher; body {name, parts, based_on} |
| PATCH/DELETE | /api/examinations/question-designs/{id}/ | | Rename / delete: the teacher who saved it, or an admin / principal |
| GET/POST | /api/examinations/exams/ | academic_year, exam_type, kind (`exam`/`test`), upcoming (`true`: still `SCHEDULED` and starting after today on the school's date, or undated), ungrouped, schedule_published, include_marks_status | POST auto-creates ExamSubjects from class's assigned subjects. Create/update refuse `status` to or from `PUBLISHED` (400): use announce/unpublish results. `marks_entered_count` counts only marks of students in the expected roster (active enrollment, admitted by the exam's last day) |
| POST | /api/examinations/exams/{id}/publish/ | | |
| POST | /api/examinations/exams/{id}/clear_marks/ | | School admin / principal only. Body: `{confirm_name}`, which must equal the exam name exactly (400 otherwise). Removes every mark of the exam, logs `clear_marks` in the admin log, returns `{marks_removed}`. The way to free an exam with marks for DELETE (409 until then) |
| POST | /api/examinations/exams/{id}/generate-comments/ | | Generate AI report card comments. Body: {force: bool}. force=true regenerates all |
| GET | /api/examinations/exams/{id}/results/ | | Includes ai_comment per mark. Admins, teachers and managers (`CanViewExamResults`). Comment calls (`edit-comment/`, `regenerate-comment/`, `generate-comments/`, `cancel-comment-job/`) answer 403 to a manager |
| GET | /api/examinations/exams/{id}/class_summary/ | | |
| GET/POST | /api/examinations/exam-subjects/ | exam, class_obj | Includes `has_marking_scheme` |
| GET/POST/DELETE | /api/examinations/exam-subjects/{id}/marking-scheme/ | | The questions marks are entered for. POST {rows: [{key?, label, title, max}], paper?}. 400 if a question that has marks is removed or its maximum set below a given mark. Same people as marks entry |
| GET | /api/examinations/exams/{id}/marks-missing/ | | Why Announce Results is off: `{exam, missing_count, expected_count, subjects: [{exam_subject, subject_name, missing_count, students: [{id, name, questions_blank}]}]}`. At most 5 students per subject, half-filled ones first. Same people as results; a teacher gets only their own subjects and sections |
| GET | /api/examinations/exam-subjects/{id}/marks-roster/ | | Students whose marks the user may enter for this subject: id, name, roll_number |
| GET/POST | /api/examinations/marks/ | exam_subject, student | |
| GET | /api/examinations/marks/my-classes/ | academic_year | A teacher's classes for marks entry (class teacher or subject teacher): id, name, section, grade_level, session_class_ids (null = whole class). Empty for other roles |
| POST | /api/examinations/marks/bulk_entry/ | | Body: {exam_subject_id, marks: [{student_id, marks_obtained or question_marks {key: marks}, is_absent, remarks}]}. Send only the changed students; the others are left as they are. Marks have at most 2 decimals; a third is refused, not rounded. 200 even when rows are refused: see `errors` |
| GET | /api/examinations/marks/by_student/ | student_id | |
| GET | /api/examinations/marks/download_template/ | exam_subject_id, by_question=1 | by_question adds one column per question |
| GET/POST | /api/examinations/grade-scales/ | | |
| GET | /api/examinations/exams/{id}/results/ | | Now includes `exam_type_weight` in response |
| GET | /api/examinations/report-card/ | student_id, academic_year_id or enrollment_id, term_id | Admins, teachers and managers (read only; `report-card/meta/` and `meta/bulk/` stay admin and class teacher). Enrollment-driven historical report card. Requires `student_id` plus either `academic_year_id` or `enrollment_id`. Returns flat `subjects` array, `grade_scales`, `calculation_mode` (simple\|weighted), and `enrollment_info` with session class vs current class context |
| GET | /api/examinations/report-card/pdf/ | same as report-card, plus template (enhanced\|traditional, default enhanced) | The same card as a PDF built on the server from the report-card payload (`examinations/report_card_pdf.py`). Same permissions as the card; a draft is printed with a DRAFT line. Used by the mobile app's Share PDF; the web still draws its own PDF in the browser. Text is Helvetica, so characters outside Windows-1252 (for example Urdu) are not drawn |
| **NEW CURRICULUM INTEGRATION** | | | |
| GET/POST | /api/examinations/questions/ | subject, exam_type, question_type, difficulty, topics, lesson_plan, search, is_active | Includes `tested_topics` and `tested_topics_details` fields |
| POST | /api/examinations/questions/generate_from_lesson/ | | Generate AI questions from lesson plan. Body: {lesson_plan_id, question_count (5-20), question_type, difficulty_level}. Returns: {questions: [...], message} |
| GET | /api/examinations/questions/by_lesson_plan/ | lesson_plan_id | Get all questions covering lesson plan's topics |
| POST | /api/examinations/questions/{id}/diagram/ | | Diagram Mode: upload/replace a drawn or pasted image for one slot. Multipart body: {slot: question\|option_a\|option_b\|option_c\|option_d\|answer, file}. Returns {slot, <field>_image_url, message} |
| POST | /api/examinations/questions/{id}/remove_diagram/ | | Diagram Mode: clear one slot's image. Body: {slot} |
| GET/POST | /api/examinations/exam-papers/ | class_obj, subject, exam, status, search, is_active | Includes `lesson_plans`, `lesson_plans_details`, `covered_topics`, `question_topics_summary` fields |
| POST | /api/examinations/exam-papers/{id}/link_lesson_plans/ | | Link lesson plans to paper. Body: {lesson_plan_ids: [1,2,3]} |
| GET | /api/examinations/exam-papers/{id}/coverage_stats/ | | Get coverage stats: topics tested, questions per topic, linked lessons |
| POST | /api/examinations/exam-papers/create_from_lessons/ | | Create paper from lesson plans. Body: {lesson_plan_ids, class_id, subject_id, paper_title, instructions, total_marks, duration_minutes} |
| GET | /api/examinations/exam-papers/{id}/generate-pdf/ | | Generate PDF of exam paper |
| GET/POST | /api/examinations/exam-papers/{id}/marking/ | | "Use for marks entry". GET: the paper's questions and the exams it can serve. POST {rows, exam_subjects: [ids]}: saved to all of them or none |
| POST | /api/examinations/paper-uploads/upload-docx/ | | A finished Word or PDF paper. Multipart {file (.docx or .pdf, 10 MB, 15 PDF pages), class_obj, subject, ai}. A Word file or a PDF of English text is read without AI unless ai=1; an Urdu, mixed or scanned PDF uses AI. Read in the background: poll `paper-uploads/group-status/?group_id=…&total_pages=1`; a page's `free: true` there means it was read (or tried) without AI, so "Read with AI" can be offered. The file is not kept |
| GET/POST | /api/examinations/paper-uploads/ai-status/ | | {available, detail}: whether "Read with AI" can be used. Off for an hour after Gemini answers 401, 402 or 403; meanwhile upload-docx refuses (400) a file that needs AI. POST (super admin only) asks Google again |
| POST | /api/examinations/paper-uploads/inspect-docx/ | | Which class and subject a Word or PDF paper is for, guessed from its heading and name. Multipart {file}. Returns {class_obj, subject}, null when it cannot tell. Saves nothing |
| GET | /api/examinations/exam-papers/exam-status/ | group or for_exam | Which subjects of an exam have a paper. Each row's `state`: missing, empty, draft, ready |
| POST | /api/examinations/exam-papers/review-questions/ | | Grammar/spelling review. Body: {questions: [text1, text2]} |
| **WORKSHEETS (NEW — 2026-09)** | | | |
| GET/POST | /api/examinations/worksheets/ | class_obj, subject, status, tested_topics, search, is_active | List/create worksheets. No exam/total_marks/duration_minutes fields (unlike exam-papers) |
| GET/PATCH/DELETE | /api/examinations/worksheets/{id}/ | | Delete is soft (is_active=False) |
| POST | /api/examinations/worksheets/ensure-draft/ | | Create or resume a server-backed draft. Body: {draft_id?, class_obj, subject?, title, instructions?, structure?, render_options?} |
| POST | /api/examinations/worksheets/{id}/autosave/ | | Autosave draft metadata + manual items. Body: {title?, instructions?, structure?, render_options?, tested_topics?, manual_items: [{question_id?, item_order, section_key, marks_override?, question_text, question_type, ...}]}. Full manual_items list replaces existing items each call, same as exam-papers' autosave/manual_questions |
| POST | /api/examinations/worksheets/{id}/duplicate/ | | Clone a worksheet (with its items) as a new DRAFT — for reusing one worksheet across sections of the same class |
| GET | /api/examinations/worksheets/{id}/generate-pdf/ | | Generate branded PDF (no answer key — worksheets are usually ungraded) |
| GET | /api/examinations/worksheets/{id}/generate-docx/ | | Generate branded DOCX |
| POST | /api/examinations/worksheet-uploads/upload-image/ | | Upload a worksheet image and trigger OCR extraction (same PaperOCRProcessor pipeline as paper-uploads). Multipart body: {image, class_obj?, subject?, group_id?, page_number?} |
| GET | /api/examinations/worksheet-uploads/{id}/ | | Poll extraction status (PENDING/PROCESSING/EXTRACTED/REVIEWED/CONFIRMED/FAILED) |
| POST | /api/examinations/worksheet-uploads/{id}/confirm/ | | Link a confirmed upload to a worksheet. Body: {worksheet_id}. Requires upload status=EXTRACTED |
| **MONTHLY ASSESSMENTS** | | | |
| GET/POST | /api/examinations/student-term-assessment/ | student_id, academic_year, month (all required, GET) | Single student/month upsert (Student Profile "Assessment" tab, and roster page's per-row save). POST body: {student, academic_year, month, ...12 rating fields (1-5\|null), teacher_remark, principal_remark}. Non-admin saves never overwrite an existing principal_remark |
| GET | /api/examinations/student-term-assessment/roster/ | academic_year, month, session_class or class_obj | One row per enrolled student, merging in that month's existing assessment (if any) |
| POST | /api/examinations/student-term-assessment/bulk-save/ | | Bulk upsert for a class/month. Body: {academic_year, month, session_class\|class_obj, assessments: [{student, ...rating fields, teacher_remark, principal_remark}]}. Returns {created, updated, errors, results} |
| POST | /api/examinations/student-term-assessment/ai-remark/ | | Draft a Teacher/Principal remark from ratings. Body: {ratings: {field_label: 1-5}, remark_type: 'teacher'\|'principal'}. Returns {remark, fallback}; 400 if no ratings are set |

### Automatic exam off days
`POST /api/examinations/exam-groups/off-day-preview/` (admin): body `academic_year`, `exam_type`, `end_date`, `date_sheet`; returns `between`, `after` (lists of `{date, sections}`) and `suggested`. Saves nothing.
Exam lists, date sheets and messages name a class as its academic year does (`class_name`, e.g. "Junior 1", "Class 2 - B") and list classes by level. `GET exam-groups/{id}/date-sheet/` also sends `class_order` per class for sorting.

`POST exams/`, `exams/bulk-test-preview/` and `exams/bulk-test-apply/` accept an optional `session_class` beside `class_obj`: a section of a split class gets an exam of its own; left out, or for the only section of a class, it is a whole-class exam. `PATCH exams/{id}/` ignores it.

`wizard-create` and `PATCH exam-groups/{id}/` accept `auto_off_days` and `off_after_last_paper`. When `wizard-create` omits `auto_off_days`, it is on unless the exam type's name is a test (monthly, weekly, test, quiz, assessment).

## LMS Topics (Curriculum Coverage)
| Method | URL | Params | Description |
|--------|-----|--------|-------------|
| GET/POST | /api/lms/topics/ | chapter_id, book_id, class_id, subject_id, **coverage (taught_only\|tested_only\|both\|uncovered)** | **NEW:** Detailed serializer with is_covered, is_tested, test_question_count, lesson_plan_count, linked resources |

## Notifications
| Method | URL | Description |
|--------|-----|-------------|
| GET/POST | /api/notifications/templates/ | Notification templates |
| GET | /api/notifications/logs/ | Logs. Params: channel, status, event_type |
| GET/POST | /api/notifications/preferences/ | User preferences |
| GET/PUT | /api/notifications/config/ | School config (single object, NOT paginated). Includes smart_scheduling_enabled, absence_notification_enabled, fee_reminder_enabled, fee_overdue_enabled, exam_result_enabled, daily_absence_summary_enabled, transport_notification_enabled fields |
| GET | /api/notifications/my/ | My in-app notifications (paginated). Params: event_type, page_size |
| GET | /api/notifications/unread-count/ | Unread count |
| POST | /api/notifications/{id}/mark-read/ | Mark as read |
| POST | /api/notifications/mark-all-read/ | Mark all read |
| POST | /api/notifications/send/ | Send notification to single recipient |
| POST | /api/notifications/broadcast/ | Broadcast notification to all users of a role. Body: {event_type, channel, recipient_type, title, body, context?}. recipient_type: PARENT\|TEACHER\|STAFF\|SCHOOL_ADMIN\|PRINCIPAL\|MANAGER\|finance manager\|STUDENT. Returns {sent, failed, skipped, total_recipients} |
| GET | /api/notifications/analytics/ | Analytics. Params: days (7\|30\|90, default=all time) |
| POST | /api/notifications/ai-chat/ | Parent Communication AI chat. Body: `{message}`. Multi-round tool calling (15 tools), conversation history. See BACKEND_APPS.md → AI Chatbot Agents |

### In-App Notifications — what exists and what each sends
| # | Trigger | Recipients | When | Receipent |
|---|---|---|---|---|
| 1 | Student Absent (`trigger_absence_notification`) | SCHOOL_ADMIN, PRINCIPAL (up to 5) | Whenever attendance record is saved as ABSENT (upload, manual bulk entry, face attendance); per absent student | Active school memberships for SCHOOL_ADMIN/PRINCIPAL roles (max 5) |
| 2 | Class Teacher Fee Pending (`trigger_class_teacher_fee_pending`) | Class teacher (per active class assignment) | Celery beat on 10th and 15th of month at 09:00 | `ClassTeacherAssignment.teacher.user` for each class with pending fees |
| 3 | Class Teacher Attendance Pending (`trigger_class_teacher_attendance_pending`) | Class teacher (per active class assignment) | Celery beat daily at 11:00 when class attendance is still unmarked | `ClassTeacherAssignment.teacher.user` only when class day is not OFF day and teacher status is PRESENT |
| 4 | Lesson Plan Published (`trigger_lesson_plan_published`) | Students in the lesson plan class | On `POST /api/lms/lesson-plans/{id}/publish/` | Active students in class with linked user accounts |
| 5 | Daily School Report (`trigger_daily_school_report`) | SCHOOL_ADMIN, PRINCIPAL | Celery beat daily at 17:00 | Active school memberships for SCHOOL_ADMIN/PRINCIPAL roles |
| 6 | General Announcement (`trigger_general`) | Caller-supplied users (default admins+teachers) | Ad-hoc/manual trigger | Explicit `recipient_users` list or default role-filtered users |

## Messaging
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/messaging/threads/ | List user's message threads (with unread counts) |
| POST | /api/messaging/threads/ | Create new thread + first message. Body: `{recipient_user_id, message, student_id?, subject?, message_type?}` |
| GET | /api/messaging/threads/{uuid}/ | Get thread detail with all messages (auto-marks as read) |
| POST | /api/messaging/threads/{uuid}/reply/ | Reply to thread. Body: `{message}` |
| PATCH | /api/messaging/threads/{uuid}/read/ | Mark thread as read |
| GET | /api/messaging/recipients/ | Role-based available recipients list |
| GET | /api/messaging/unread-count/ | Total unread count for badge |

**Recipient rules:** Admins → any staff. Teachers → parents/students of their classes + admins. Staff → admins. Parents → teachers of their children's classes.

## Parents
| Method | URL | Description |
|--------|-----|-------------|
| POST | /api/parents/register/ | Parent self-registration |
| GET | /api/parents/my-children/ | My children |
| GET | /api/parents/children/{student_id}/overview/ | Child overview |
| GET | /api/parents/children/{student_id}/attendance/ | Child attendance |
| GET | /api/parents/children/{student_id}/fees/ | Child fees |
| GET | /api/parents/children/{student_id}/kuickpay-bill/ | Child's Kuickpay bill to pay |
| POST | /api/parents/children/{student_id}/pay-fee/ | Pay fee |
| GET | /api/parents/children/{student_id}/timetable/ | Child timetable |
| GET | /api/parents/children/{student_id}/exam-results/ | Child results |
| GET | /api/parents/children/{student_id}/library/ | Child's book issues (ChildLibraryView, ownership-verified) |
| GET | /api/parents/children/{student_id}/transport/ | Child's route/vehicle/stop assignment (ChildTransportView, ownership-verified) |
| GET/POST | /api/parents/leave-requests/ | Leave requests |
| GET | /api/parents/messages/threads/ | Message threads |
| POST | /api/parents/messages/ | Send message (**POST only**) |
| POST | /api/parents/messages/{id}/read/ | Mark read |

### Parent Admin
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/parents/admin/parents/ | List parents |
| POST | /api/parents/admin/link-child/ | Link parent-child |
| DELETE | /api/parents/admin/unlink-child/{id}/ | Unlink |
| POST | /api/parents/admin/generate-invite/ | Generate invite |
| GET | /api/parents/admin/leave-requests/ | All leave requests |
| POST | /api/parents/admin/leave-requests/{id}/review/ | Review leave |

## Admissions
| Method | URL | Params |
|--------|-----|--------|
| GET/POST | /api/admissions/enquiries/ | status, search, class_applied |
| GET/PUT/DELETE | /api/admissions/enquiries/{id}/ | |
| POST | /api/admissions/enquiries/{id}/update-status/ | Body: {status} |
| POST | /api/admissions/enquiries/batch-convert/ | Body includes optional generate_fees (bool), fee_types (list of FeeType choices). When generate_fees=true, creates FeePayment records during conversion |
| GET/POST | /api/admissions/enquiries/{id}/notes/ | |
| GET | /api/admissions/followups/today/ | |
| GET | /api/admissions/followups/overdue/ | |

## LMS
| Method | URL | Description |
|--------|-----|-------------|
| GET/POST | /api/lms/books/ | Books. Params: class_id, subject_id, language |
| GET | /api/lms/books/{id}/tree/ | Full curriculum tree (book + chapters + topics) |
| POST | /api/lms/books/{id}/bulk_toc/ | Bulk create chapters/topics from pasted TOC. Body: {toc_text} |
| POST | /api/lms/books/{id}/ocr_toc/ | **NEW (Phase 2)** OCR a TOC page image → extracted text + structured lines. FormData: image (JPEG/PNG/WebP). Returns {text, lines: [{id, line_number, text, confidence, mappedAs}], language} |
| POST | /api/lms/books/{id}/parse_toc/ | **NEW (Phase 1)** Parse and preview TOC text. Body: {toc_text}. Returns preview structure with parsed chapters/topics and validation warnings |
| POST | /api/lms/books/{id}/suggest_toc/ | **NEW (Phase 1)** AI suggest TOC structure from raw text. Body: {raw_text}. Returns {suggestions: [{text, type, confidence, reason}]} via Groq LLM with rule-based fallback |
| POST | /api/lms/books/{id}/apply_toc/ | **NEW (Phase 1)** Apply final TOC structure to book (create/update chapters/topics). Body: {chapters: [{title, topics: [{title, ...}]}]}. Returns {created_chapters, updated_chapters, created_topics, status} |
| GET | /api/lms/books/for_class_subject/ | Books for class+subject. Params: class_id, subject_id |
| GET | /api/lms/books/syllabus_progress/ | Topic coverage progress. Params: class_id, subject_id |
| GET/POST | /api/lms/chapters/ | Chapters. Params: book_id |
| GET/POST | /api/lms/topics/ | Topics. Params: chapter_id, book_id |
| GET/POST | /api/lms/lesson-plans/ | Lesson plans. Params: class_id, subject_id, teacher_id, status, academic_year |
| GET | /api/lms/lesson-plans/by_class/ | Params: class_id |
| POST | /api/lms/lesson-plans/bulk_create/ | Bulk draft lesson plans for a date range. Body: date_from, date_to, skip_saturday, on_conflict (skip or error), school, class_obj, subject, teacher, optional academic_year, title_template (placeholder `{{date}}`), shared text/topic fields. Skips school OFF days (calendar + Sundays) and optionally Saturdays. Max 35 days. |
| POST | /api/lms/lesson-plans/{id}/publish/ | Publish lesson plan |
| POST | /api/lms/lesson-plans/generate/ | AI-generate lesson plan. Body: {topic_ids, lesson_date, duration_minutes} |
| GET/POST | /api/lms/assignments/ | Assignments. Params: class_obj, subject, status, assignment_type. assignment_type values: HOMEWORK, DIARY, PROJECT, CLASSWORK, LAB. Body fields: requires_submission (bool, default true; auto-false for DIARY), due_date (required when requires_submission=true, nullable for DIARY) |
| POST | /api/lms/assignments/{id}/publish/ | Publish |
| POST | /api/lms/assignments/{id}/close/ | Close |
| GET | /api/lms/assignments/{id}/submissions/ | Submissions for assignment |
| GET/POST | /api/lms/submissions/ | All submissions. POST returns 400 if assignment.requires_submission=false |
| POST | /api/lms/submissions/{id}/grade/ | Grade submission |

## Transport
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/transport/dashboard/ | Dashboard stats (total_routes, total_vehicles, students_assigned, today_attendance) |
| GET/POST | /api/transport/routes/ | Routes |
| GET | /api/transport/routes/{id}/students/ | Route students |
| GET/POST | /api/transport/stops/ | Stops. Params: route (or route_id) |
| GET/POST | /api/transport/vehicles/ | Vehicles |
| GET/POST | /api/transport/assignments/ | Assignments |
| POST | /api/transport/assignments/bulk_assign/ | Bulk assign |
| GET/POST | /api/transport/attendance/ | Params: date, route |
| POST | /api/transport/attendance/bulk_mark/ | Bulk mark |
| POST | /api/transport/journey/start/ | Start journey |
| POST | /api/transport/journey/end/ | End journey |
| POST | /api/transport/journey/update/ | Location update |
| GET | /api/transport/journey/track/{student_id}/ | Track student |
| GET | /api/transport/journey/history/{student_id}/ | Journey history |
| GET | /api/transport/journey/active/ | Active journeys |

## Library
| Method | URL | Description |
|--------|-----|-------------|
| GET/PUT | /api/library/config/ | Library configuration |
| GET | /api/library/stats/ | Library statistics |
| GET/POST | /api/library/categories/ | Book categories |
| GET/POST | /api/library/books/ | Books. Params: category, search |
| GET | /api/library/books/search/ | Search books |
| POST | /api/library/books/{id}/issue/ | Issue book |
| GET/POST | /api/library/issues/ | Book issues |
| GET | /api/library/issues/overdue/ | Overdue books |
| POST | /api/library/issues/{id}/return_book/ | Return book |

## Hostel
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/hostel/dashboard/ | Occupancy dashboard |
| GET/POST | /api/hostel/hostels/ | Hostels |
| GET/POST | /api/hostel/rooms/ | Rooms. Params: hostel |
| GET/POST | /api/hostel/allocations/ | Allocations |
| POST | /api/hostel/allocations/{id}/vacate/ | Vacate room |
| GET/POST | /api/hostel/gate-passes/ | Gate passes. Params: status |
| POST | /api/hostel/gate-passes/{id}/approve/ | Approve |
| POST | /api/hostel/gate-passes/{id}/reject/ | Reject |
| POST | /api/hostel/gate-passes/{id}/checkout/ | Checkout |
| POST | /api/hostel/gate-passes/{id}/return/ | Return |

## Inventory
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/inventory/dashboard/ | Stock dashboard |
| GET/POST | /api/inventory/categories/ | Categories |
| GET/POST | /api/inventory/vendors/ | Vendors |
| GET/POST | /api/inventory/items/ | Items. Params: category |
| GET | /api/inventory/items/low_stock/ | Low stock items |
| GET/POST | /api/inventory/assignments/ | Assignments |
| GET | /api/inventory/assignments/by-user/{user_id}/ | By user |
| POST | /api/inventory/assignments/{id}/return/ | Return item |
| GET/POST | /api/inventory/transactions/ | Transactions. Params: item, transaction_type |

## Reports
| Method | URL | Description |
|--------|-----|-------------|
| POST | /api/reports/generate/ | Generate report (PDF async, XLSX sync) |
| GET | /api/reports/list/ | Report list (last 50) |
| GET | /api/reports/student-report/ | On-screen student progress report (JSON, same data as the STUDENT_COMPREHENSIVE PDF). `student_id`, `academic_year`, `date_from`, `date_to`. Admin any, teacher own scope, parent own children, student self |
| GET | /api/reports/{report_id}/download/ | Download report file |

**NOTE:** Reports endpoint is `/api/reports/list/` and `/api/reports/generate/`, NOT `/api/reports/`.

### Custom Letters (Letter Composer)
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/reports/custom-letters/ | List saved letters. Params: template_type, limit |
| POST | /api/reports/custom-letters/ | Create/save a letter |
| GET | /api/reports/custom-letters/{id}/ | Retrieve single letter |
| PUT | /api/reports/custom-letters/{id}/ | Update letter |
| DELETE | /api/reports/custom-letters/{id}/ | Delete letter |
| GET | /api/reports/custom-letters/templates/ | Get available letter templates (7 types) |
| POST | /api/reports/custom-letters/prefill/ | Prefill template placeholders with employee data. Body: {template_body, employee_id} |
| POST | /api/reports/custom-letters/generate-pdf/ | Generate letter PDF (sync). Body: {letter_id} OR {recipient, subject, body_text, line_spacing} |
| POST | /api/reports/custom-letters/ai-draft/ | AI-draft letter content. Body: {prompt, template_type?, employee_context?}. Returns {subject, body_text} |

**NOTE:** Letter Composer is under the HR module in the frontend. Permission: ADMIN_ROLES + MANAGER. PDF uses school letterhead from `school.letterhead_url` as background. AI draft uses Groq LLM with fallback to template matching.

## Tasks
| Method | URL | Description |
|--------|-----|-------------|
| GET | /api/tasks/tasks/ | Background task list |
| GET | /api/tasks/tasks/{celery_task_id}/ | Task detail |
| GET | /api/tasks/ai-insights/ | Top 10 cross-module AI insights + generated_at timestamp |

**NOTE:** Tasks endpoint is nested: `/api/tasks/tasks/`, NOT `/api/tasks/`.

## Face Attendance
| Method | URL | Description |
|--------|-----|-------------|
| POST | /api/face-attendance/upload-image/ | Upload image to Supabase. Body: multipart/form-data with `image` field. Returns {url} |
| POST | /api/face-attendance/sessions/ | Create session. Body: {class_obj, date, image_url}. Dispatches Celery task, returns immediately |
| GET | /api/face-attendance/sessions/ | List sessions. Params: class_obj, date, status, page_size |
| GET | /api/face-attendance/sessions/{id}/ | Session detail with detections array and class_students |
| GET | /api/face-attendance/sessions/pending_review/ | Sessions with status=NEEDS_REVIEW (auto-recovers stuck PROCESSING sessions > 5 min) |
| POST | /api/face-attendance/sessions/{id}/confirm/ | Confirm attendance. Body: {present_student_ids, removed_detection_ids?, manual_additions?, corrections?}. Creates AttendanceRecords |
| POST | /api/face-attendance/sessions/{id}/reprocess/ | Re-run face pipeline on existing image |
| POST | /api/face-attendance/enroll/ | Enroll student face. Body: {student_id, image_url}. Dispatches async embedding generation |
| GET | /api/face-attendance/enrollments/ | List face embeddings. Params: class_id, student_id, page_size |
| DELETE | /api/face-attendance/enrollments/{id}/ | Soft-delete face embedding (sets is_active=False) |
| GET | /api/face-attendance/status/ | Face recognition availability, thresholds, enrollment count |

**NOTE:** Session IDs are UUIDs, not integers. Enrollment uses async Celery task — response returns task_id for tracking.

## Assistant (Aura): learning loop

Other `/api/assistant/` endpoints (conversations, stream, actions, voice) are not listed in this file yet; see `backend/assistant/urls.py`.

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/assistant/feedback/ | Thumbs on one of the caller's own assistant replies. Body: {message_id, rating (1 or -1), reason?}. 404 if the message is not the caller's in the active school. One row per person per message (a new rating replaces the old). Students/parents: rating stored, text never stored |
| GET | /api/assistant/insights/ | Grouped "Aura could not do this" requests. SCHOOL_ADMIN/PRINCIPAL: own school only (`?school=` ignored); SUPER_ADMIN: all schools. Others: 403. Params: days (7/30/90), kind, agent, role, status, school (super admin only). Returns groups (counts for 7/30 days, roles/agents/languages/kinds, 30-day trend, up to 3 redacted examples), satisfaction {up, down}, filters; super admin also gets schools |
| PATCH | /api/assistant/insights/groups/{id}/ | Owner decision on a group. Body: {status (new/planned/built/wont_do), note, baseline_question_id}. SUPER_ADMIN only |

**NOTE:** insights endpoints are not hidden when a school switches the assistant off. Rows are deleted 90 days after creation (daily Celery Beat task).
