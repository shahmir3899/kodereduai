// Pure logic for generating fee records (bulk and single); port of FeeGenerationSurface.jsx,
// CreateSingleFeeModal and the rules in backend/finance (GenerateMonthly/Annual/SingleFee
// serializers, generation_planner). Admin and principal only. These create real fee rows for
// students, so every bulk run is previewed first and confirmed with the numbers.

import type { ClassOption } from './attendanceEntry';

export type GenKind = 'MONTHLY' | 'ANNUAL';
export type Conflict = 'skip' | 'update' | 'delete_recreate';

export const CONFLICTS: Array<{ value: Conflict; label: string; hint: string }> = [
  { value: 'skip', label: 'Keep existing records', hint: 'Only students with no record yet get one.' },
  { value: 'update', label: 'Update existing records', hint: 'Changes the amount on unpaid records to the new amount.' },
  { value: 'delete_recreate', label: 'Delete and recreate', hint: 'Removes unpaid records and makes them again. Paid records are never touched.' },
];

export const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

export interface Preview {
  will_create: number;
  already_exist: number;
  no_fee_structure: number;
  total_amount: string;
  has_more?: boolean;
  // Annual only: the first 50 records that would be made.
  students?: PreviewStudent[];
  not_enrolled?: number;
  // Monthly: students with this month's record but no Kuickpay number (a run stopped before step 2).
  missing_kuickpay_numbers?: number;
  // One entry per fee type picked (server, 2026-11-26).
  categories?: PreviewFee[];
}

export interface PreviewStudent {
  student_id: number;
  student_name: string;
  category?: string | null;
  amount: string | number;
}

export interface PreviewFee {
  id: number;
  name: string;
  billing_mode: 'ALL' | 'ENROLLED';
  in_scope: number;
  enrolled: number | null;
  will_create: number;
  total_amount: string;
}

// "Koder Kids: 3 new, PKR 4,200 (3 of 4 students enrolled)" per fee, shown when several fees run
// together or one is optional, so the school sees what each adds and who an optional fee skips.
export function perFeeLines(p: Preview): string[] {
  const fees = p.categories ?? [];
  if (fees.length < 2 && !fees.some((c) => c.billing_mode === 'ENROLLED')) return [];
  return fees.map((c) => {
    const who = c.billing_mode === 'ENROLLED' ? ` (${c.enrolled ?? 0} of ${c.in_scope} students enrolled)` : ' (all students)';
    return `${c.name}: ${c.will_create} new, PKR ${Math.round(Number(c.total_amount)).toLocaleString()}${who}`;
  });
}

export interface BulkForm {
  kind: GenKind;
  month: number;
  year: number;
  classOption: number | null; // null = every class
  categories: number[];
  conflict: Conflict;
}

export const emptyBulkForm = (now = new Date()): BulkForm => ({
  kind: 'MONTHLY', month: now.getMonth() + 1, year: now.getFullYear(), classOption: null, categories: [], conflict: 'skip',
});

export const yearOptions = (now = new Date()) => [now.getFullYear() - 1, now.getFullYear(), now.getFullYear() + 1, now.getFullYear() + 2];

// A section wins over its master class, as on the server; never send both.
function scope(option: ClassOption | undefined) {
  if (!option) return {};
  return option.isSession ? { session_class_id: option.id } : { class_id: option.id };
}

// Query for the read-only preview. Annual records have month 0.
export function previewParams(f: BulkForm, option: ClassOption | undefined, academicYearId?: number | null) {
  return {
    fee_type: f.kind,
    year: f.year,
    month: f.kind === 'MONTHLY' ? f.month : 0,
    ...scope(option),
    ...(academicYearId ? { academic_year: academicYearId } : {}),
    ...(f.kind === 'MONTHLY' ? { monthly_categories: f.categories.join(',') } : { annual_categories: f.categories.join(',') }),
  };
}

export function validateBulk(f: BulkForm, preview: Preview | undefined): string | null {
  if (f.categories.length === 0) return f.kind === 'MONTHLY' ? 'Choose at least one monthly category.' : 'Choose at least one annual category.';
  if (!preview) return 'Wait for the preview.';
  if (preview.will_create <= 0 && preview.already_exist <= 0) return 'There are no records to generate for this selection.';
  return null;
}

export function buildBulkPayload(f: BulkForm, option: ClassOption | undefined, academicYearId?: number | null) {
  return {
    year: f.year,
    ...(f.kind === 'MONTHLY' ? { month: f.month, monthly_category_ids: f.categories } : { annual_category_ids: f.categories }),
    ...scope(option),
    ...(academicYearId ? { academic_year: academicYearId } : {}),
    conflict_strategy: f.conflict,
  };
}

// `withNoFee` false when the screen shows the skipped students as their own warning line.
export function previewText(p: Preview, withNoFee = true): string {
  const parts = [
    `${p.will_create} new record${p.will_create === 1 ? '' : 's'}`,
    p.already_exist > 0 ? `${p.already_exist} already exist` : '',
    withNoFee && p.no_fee_structure > 0 ? `${p.no_fee_structure} student${p.no_fee_structure === 1 ? ' has' : 's have'} no fee set` : '',
  ].filter(Boolean);
  const total = Number(p.total_amount);
  return `${parts.join(', ')}${total > 0 ? `. Total PKR ${Math.round(total).toLocaleString()}.` : '.'}`;
}

// Amber line in the preview: these students get nothing from this run.
export function skippedText(p: Preview): string | null {
  const n = p.no_fee_structure ?? 0;
  if (n <= 0) return null;
  return `${n} student${n === 1 ? ' has' : 's have'} no fee structure and will be skipped.`;
}

// Annual preview list: "Ali Khan · Admission · PKR 5,000".
export function previewStudentLine(s: PreviewStudent): string {
  return `${s.student_name} · ${s.category || '—'} · PKR ${Math.round(Number(s.amount)).toLocaleString()}`;
}

export function confirmText(f: BulkForm, className: string, p: Preview): string {
  const when = f.kind === 'MONTHLY' ? `${MONTH_NAMES[f.month - 1]} ${f.year}` : `${f.year}`;
  return `${f.kind === 'MONTHLY' ? 'Monthly' : 'Annual'} fees for ${className || 'every class'}, ${when}.\n${previewText(p)}\n${CONFLICTS.find((c) => c.value === f.conflict)?.label}.`;
}

// Port of formatGenerationResult: the server answers 200 with the counts when it ran at once, or
// 202 when it went to a background task.
export function resultText(status: number, data: { message?: string; result?: Record<string, number> } | undefined): string {
  const r = data?.result;
  if (status === 202 || r?.created == null) return data?.message ?? 'Fee generation started. It finishes in the background.';
  return [
    `Created ${r.created} records.`,
    (r.updated ?? 0) > 0 ? `Updated ${r.updated}.` : '',
    (r.deleted_recreated ?? 0) > 0 ? `Recreated ${r.deleted_recreated}.` : '',
    (r.skipped ?? 0) > 0 ? `Skipped ${r.skipped}.` : '',
    (r.protected_conflict ?? 0) > 0 ? `${r.protected_conflict} protected record${r.protected_conflict === 1 ? '' : 's'} left unchanged.` : '',
    (r.no_fee_structure ?? 0) > 0 ? `${r.no_fee_structure} students have no fee set.` : '',
  ].filter(Boolean).join(' ');
}

// ─── Single record ─────────────────────────────────────────────────────────────────────────

export interface SingleForm {
  student: number | null;
  kind: GenKind;
  month: number;
  year: number;
  category: number | null;
  conflict: Conflict;
  // Money received when the record is made (optional), as on the web's Create Fee Record form.
  received: string;
  account: number | null;
  method: string;
  paidDate: string;
  notes: string;
}

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

export const emptySingleForm = (now = new Date()): SingleForm => ({
  student: null, kind: 'MONTHLY', month: now.getMonth() + 1, year: now.getFullYear(), category: null, conflict: 'skip',
  received: '', account: null, method: 'CASH', paidDate: isoDay(now), notes: '',
});

// The amount typed as received: blank means nothing received.
export const receivedAmount = (f: Pick<SingleForm, 'received'>): number => {
  const t = f.received.trim();
  return t === '' ? 0 : Number(t);
};

// `structureAmount` is what the fee structure gives this student for the category: a number, null when
// no fee is set (the server refuses the record), or undefined while it is still loading.
export function validateSingle(f: SingleForm, structureAmount?: number | null): string | null {
  if (!f.student) return 'Choose the student.';
  if (!f.category) return f.kind === 'MONTHLY' ? 'Choose the monthly category.' : 'Choose the annual category.';
  if (f.year < 2020 || f.year > 2100) return 'Choose a year.';
  if (structureAmount === null) return 'No fee is set for this student and category. Set it in Fee setup first.';
  const paid = receivedAmount(f);
  if (!Number.isFinite(paid) || paid < 0) return 'Enter the amount received as a number, or leave it empty.';
  if (paid > 0) {
    if (!f.account) return 'Choose the account the money goes into.';
    if (!/^\d{4}-\d{2}-\d{2}$/.test(f.paidDate)) return 'Choose the payment date.';
    // An annual fee is exactly the structure amount; a monthly one can also carry a balance from before.
    if (f.kind === 'ANNUAL' && structureAmount != null && paid > structureAmount) return 'The amount received is more than the fee.';
  }
  return null;
}

// 'PKR 3,000 · this student's own fee' / 'PKR 3,000 · the class's fee'.
export function structureText(amount: number | null | undefined, source: string | null | undefined): string {
  if (amount == null) return 'No fee is set for this student and category.';
  const who = source === 'student_override' ? "this student's own fee" : "the class's fee";
  return `PKR ${Math.round(amount).toLocaleString()} · ${who}`;
}

// The server wants the matching category field only: monthly with a month, annual with month 0.
export function buildSinglePayload(f: SingleForm, academicYearId?: number | null) {
  return {
    student: f.student,
    fee_type: f.kind,
    year: f.year,
    month: f.kind === 'MONTHLY' ? f.month : 0,
    ...(f.kind === 'MONTHLY' ? { monthly_category: f.category } : { annual_category: f.category }),
    ...(academicYearId ? { academic_year: academicYearId } : {}),
    conflict_strategy: f.conflict,
    ...(f.notes.trim() ? { notes: f.notes.trim() } : {}),
    ...(receivedAmount(f) > 0
      ? { amount_paid: receivedAmount(f), account: f.account, payment_method: f.method, payment_date: f.paidDate }
      : {}),
  };
}

// What the server did for one record. It answers 200 or 201 with created, updated or skipped and its own
// words, so "already exists" is never reported as a new record.
export function singleResultText(data: { created?: boolean; updated?: boolean; skipped?: boolean; message?: string } | undefined, receivedNow = 0): string {
  if (data?.created) return receivedNow > 0 ? `Fee record created, with PKR ${Math.round(receivedNow).toLocaleString()} received.` : 'Fee record created.';
  if (data?.updated) return data.message ?? 'Existing fee record updated.';
  if (data?.skipped) return data.message ?? 'A record already exists, so nothing was changed.';
  return data?.message ?? 'Done.';
}

// ─── One student: class first, duplicate check, structure amount ──────────────────────────

// Class lists read best in roll order: "2" before "10", rolls before students with none, then by name.
export function sortByRoll<T extends { name: string; roll_number?: string | null }>(rows: T[]): T[] {
  const key = (r: T) => (r.roll_number ?? '').trim();
  return [...rows].sort((a, b) => {
    const ra = key(a);
    const rb = key(b);
    if (!ra !== !rb) return ra ? -1 : 1;
    const byRoll = ra.localeCompare(rb, undefined, { numeric: true, sensitivity: 'base' });
    return byRoll || a.name.localeCompare(b.name);
  });
}

// Same query as the web's CreateSingleFeeModal: is there already a record for this student, fee type,
// period and category? Null until all four are chosen.
export function duplicateCheckParams(f: Pick<SingleForm, 'student' | 'kind' | 'month' | 'year' | 'category'>): Record<string, unknown> | null {
  if (!f.student || !f.category || !f.year) return null;
  return {
    student_id: f.student, fee_type: f.kind, month: f.kind === 'MONTHLY' ? f.month : 0, year: f.year, page_size: 1,
    ...(f.kind === 'MONTHLY' ? { monthly_category: f.category } : { annual_category: f.category }),
  };
}

// "A monthly fee record already exists for this student for Tuition, December 2026."
export function duplicateText(f: Pick<SingleForm, 'kind' | 'month' | 'year'>, categoryName?: string | null): string {
  const when = f.kind === 'MONTHLY' ? `${MONTH_NAMES[f.month - 1]} ${f.year}` : `${f.year}`;
  return `${f.kind === 'MONTHLY' ? 'A monthly' : 'An annual'} fee record already exists for this student${categoryName ? ` for ${categoryName}` : ''}, ${when}.`;
}

// Value and label for the read-only "Fee from structure" field.
export function structureField(amount: number | null | undefined, source: string | null | undefined, loading: boolean): { value: string; source: string | null; missing: boolean } {
  if (loading) return { value: 'Checking…', source: null, missing: false };
  if (amount === undefined) return { value: '', source: null, missing: false };
  if (amount === null) return { value: 'No fee set', source: null, missing: true };
  return {
    value: `PKR ${Math.round(amount).toLocaleString()}`,
    source: source === 'student_override' ? 'Student-specific fee' : 'From class fee structure',
    missing: false,
  };
}

// "Generate another": keep class, kind, period, category and the conflict choice; clear the student
// and everything about the money received.
export function nextStudentForm(f: SingleForm, now = new Date()): SingleForm {
  const blank = emptySingleForm(now);
  return { ...f, student: null, received: '', account: f.account, method: f.method, paidDate: blank.paidDate, notes: '' };
}

// Vouchers for the one student just generated (monthly only).
export function studentVoucherParams(student: number, month: number, year: number, academicYearId?: number | null): Record<string, string | number> {
  return { month, year, only_unpaid: 1, student_ids: String(student), ...(academicYearId ? { academic_year: academicYearId } : {}) };
}

// ─── Opening Generate Fee Records from Fee Collection (C1, C2) ─────────────────────────────

export interface GenerateStart {
  mode: 'bulk' | 'single';
  month: number | null;
  year: number | null;
  classOption: number | null;
  student: number | null;
  studentName: string | null;
}

// fee-generate?mode=single&student=…&name=…&month=…&year=…&class=… (all optional).
export function generateRouteParams(s: Partial<GenerateStart>): Record<string, string> {
  const out: Record<string, string> = {};
  if (s.mode === 'single') out.mode = 'single';
  if (s.student) out.student = String(s.student);
  if (s.studentName) out.name = s.studentName;
  if (s.month) out.month = String(s.month);
  if (s.year) out.year = String(s.year);
  if (s.classOption) out.class = String(s.classOption);
  return out;
}

// The screen reads these once. Anything malformed is dropped; a student means the One student tab.
export function parseGenerateParams(p: Record<string, string | string[] | undefined>): GenerateStart {
  const str = (v?: string | string[]) => (Array.isArray(v) ? v[0] : v) ?? '';
  const num = (v?: string | string[]) => {
    const n = Number(str(v));
    return Number.isInteger(n) && n > 0 ? n : null;
  };
  const month = num(p.month);
  const year = num(p.year);
  const student = num(p.student);
  return {
    mode: str(p.mode) === 'single' || student ? 'single' : 'bulk',
    month: month && month <= 12 ? month : null,
    year: year && year >= 2000 && year <= 2100 ? year : null,
    classOption: num(p.class),
    student,
    studentName: student ? str(p.name).trim() || null : null,
  };
}

// The class list option a fee record belongs to: its section when the list has sections, else its class.
export function classOptionForRecord(
  r: { session_class_id?: number | null; class_obj_id?: number | null },
  options: Array<{ id: number; isSession: boolean }>,
): number | null {
  const bySection = r.session_class_id != null ? options.find((o) => o.isSession && o.id === r.session_class_id) : undefined;
  if (bySection) return bySection.id;
  const byClass = r.class_obj_id != null ? options.find((o) => !o.isSession && o.id === r.class_obj_id) : undefined;
  return byClass?.id ?? null;
}
