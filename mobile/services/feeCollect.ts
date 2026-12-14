// Pure logic for the Collect Payments screen; port of frontend/src/pages/fee-collection
// (feeUtils.js filterPayments, FeeCollectPage.jsx, FeeModals.jsx PaymentModal).

export type FeeStatus = 'UNPAID' | 'PARTIAL' | 'PAID' | 'ADVANCE';
export type FeeTypeTab = 'MONTHLY' | 'ANNUAL' | 'ALL';

// Money received through Kuickpay on a fee record, worded by the server (finance/kuickpay/received.py)
// so every role and both apps show the same text. null/absent when nothing came in that way.
export interface KuickpayReceived {
  gateway: string;
  received: string;
  coverage: 'FULL' | 'PARTIAL';
  label: string;
  reference_text: string;
  payments: Array<{ reference: string; receipt: string; date: string; amount: string }>;
}

export interface FeePayment {
  id: number;
  student: number;
  student_name: string;
  student_roll?: string | number | null;
  class_name?: string;
  class_obj_id?: number | null;
  session_class_id?: number | null;
  session_class_label?: string | null;
  fee_type: string;
  fee_type_display?: string;
  annual_category_name?: string | null;
  monthly_category_name?: string | null;
  month: number;
  year: number;
  previous_balance?: number | string | null;
  amount_due: number | string;
  amount_paid: number | string;
  status: FeeStatus;
  payment_date?: string | null;
  payment_method?: string | null;
  receipt_number?: string | null;
  account?: number | null;
  account_name?: string | null;
  collected_by_name?: string | null;
  notes?: string | null;
  kuickpay?: KuickpayReceived | null;
  // The Kuickpay consumer number to quote when paying this month's fee; null where none applies.
  kuickpay_consumer_number?: string | null;
}

export const PAYMENT_METHODS = [
  { value: 'CASH', label: 'Cash' },
  { value: 'BANK_TRANSFER', label: 'Bank Transfer' },
  { value: 'ONLINE', label: 'Online Payment' },
  { value: 'OTHER', label: 'Other' },
] as const;

export const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

const num = (v: number | string | null | undefined) => Number(v ?? 0) || 0;

// What is still owed on a record. amount_due already includes any carry-forward balance.
export function balanceOf(p: Pick<FeePayment, 'amount_due' | 'amount_paid'>): number {
  return Math.max(0, num(p.amount_due) - num(p.amount_paid));
}

export function formatMoney(n: number): string {
  return `PKR ${Math.round(n).toLocaleString()}`;
}

export interface FeeFilters {
  masterClassId?: number | null;
  sessionClassId?: number | null;
  status?: string;
  // A category name as feeLabel gives it (for example Tuition Fee).
  category?: string;
  search?: string;
}

// Fees are per section: match the section when both sides know it, so 5-A and 5-B never merge
// under their shared master class.
export function filterPayments(list: FeePayment[], f: FeeFilters): FeePayment[] {
  const q = (f.search || '').trim().toLowerCase();
  return list.filter((p) => {
    if (f.sessionClassId != null && p.session_class_id != null) {
      if (p.session_class_id !== f.sessionClassId) return false;
    } else if (f.masterClassId != null && p.class_obj_id != null) {
      if (p.class_obj_id !== f.masterClassId) return false;
    }
    if (f.status && p.status !== f.status) return false;
    if (f.category && feeLabel(p) !== f.category) return false;
    if (q) {
      const hit = (p.student_name || '').toLowerCase().includes(q) || String(p.student_roll ?? '').toLowerCase().includes(q);
      if (!hit) return false;
    }
    return true;
  });
}

const TYPE_ORDER: Record<string, number> = { MONTHLY: 0, ANNUAL: 1, ADMISSION: 2, BOOKS: 3, FINE: 4 };

// By class, then roll, then student (keeping one student's fees together), monthly before annual.
export function sortPayments(list: FeePayment[]): FeePayment[] {
  return [...list].sort((a, b) => {
    const ca = (a.session_class_label || a.class_name || '').localeCompare(b.session_class_label || b.class_name || '');
    if (ca !== 0) return ca;
    const ra = parseInt(String(a.student_roll ?? ''), 10) || 0;
    const rb = parseInt(String(b.student_roll ?? ''), 10) || 0;
    if (ra !== rb) return ra - rb;
    if (a.student !== b.student) return (a.student_name || '').localeCompare(b.student_name || '');
    return (TYPE_ORDER[a.fee_type] ?? 9) - (TYPE_ORDER[b.fee_type] ?? 9);
  });
}

export function summarize(list: FeePayment[]) {
  let due = 0;
  let paid = 0;
  const count = { UNPAID: 0, PARTIAL: 0, PAID: 0, ADVANCE: 0 } as Record<FeeStatus, number>;
  for (const p of list) {
    due += num(p.amount_due);
    paid += num(p.amount_paid);
    count[p.status] = (count[p.status] ?? 0) + 1;
  }
  return { due, paid, pending: Math.max(0, due - paid), count };
}

// A student's fees for the period, one card (web Collect Payments groups the same way).
export interface StudentFeeGroup {
  key: string;
  student: number;
  student_name: string;
  student_roll?: string | number | null;
  class_label: string;
  rows: FeePayment[];
  due: number;
  paid: number;
  balance: number;
}

// Group only when the list holds more than one fee type (e.g. Tuition + Koder Kids); a school with
// a single fee keeps one plain card per record.
export function shouldGroupByStudent(list: FeePayment[]): boolean {
  return new Set(list.map((p) => feeLabel(p))).size > 1;
}

// Keeps the list order (sortPayments already puts a student's rows together).
export function groupByStudent(list: FeePayment[]): StudentFeeGroup[] {
  const groups: StudentFeeGroup[] = [];
  const byKey = new Map<string, StudentFeeGroup>();
  for (const p of list) {
    const key = String(p.student);
    let g = byKey.get(key);
    if (!g) {
      g = {
        key, student: p.student, student_name: p.student_name, student_roll: p.student_roll,
        class_label: p.session_class_label || p.class_name || '', rows: [], due: 0, paid: 0, balance: 0,
      };
      byKey.set(key, g);
      groups.push(g);
    }
    g.rows.push(p);
    g.due += num(p.amount_due);
    g.paid += num(p.amount_paid);
    g.balance += balanceOf(p);
  }
  return groups;
}

// One status for a student's card: the shared one, else MIXED.
export function groupStatus(g: StudentFeeGroup): FeeStatus | 'MIXED' {
  const statuses = new Set(g.rows.map((r) => r.status));
  return statuses.size === 1 ? g.rows[0].status : 'MIXED';
}

// What a fee is called on a card: its category, else its type.
export function feeLabel(p: FeePayment): string {
  return p.monthly_category_name || p.annual_category_name || p.fee_type_display || p.fee_type;
}

// Only an unpaid or part-paid record takes a payment; an advance (overpaid) one is left alone.
export function canRecordPayment(p: Pick<FeePayment, 'status'>): boolean {
  return p.status === 'UNPAID' || p.status === 'PARTIAL';
}

export interface PaymentForm {
  amount: string;
  method: string;
  account: number | null;
  date: string;
  receipt: string;
  notes: string;
}

export function emptyPaymentForm(balance: number, today: string, defaultAccount: number | null = null): PaymentForm {
  return { amount: balance > 0 ? String(balance) : '', method: 'CASH', account: defaultAccount, date: today, receipt: '', notes: '' };
}

// null when fine. The amount is what is received now, so it can't be more than what is owed.
export function validatePayment(form: PaymentForm, balance: number, today: string): string | null {
  const t = form.amount.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(t) || Number(t) <= 0) return 'Enter the amount received';
  if (Number(t) > balance) return `Amount is more than the balance (${formatMoney(balance)})`;
  if (!form.account) return 'Please select an account';
  if (!form.date) return 'Please pick the payment date';
  if (form.date > today) return 'The payment date cannot be in the future';
  return null;
}

// The API stores the TOTAL received on the record (amount_paid), not the new instalment. So the
// request carries what was already paid plus what is received now.
export function buildPaymentPatch(p: Pick<FeePayment, 'amount_paid'>, form: PaymentForm) {
  const total = Math.round((num(p.amount_paid) + Number(form.amount)) * 100) / 100;
  return {
    amount_paid: total,
    payment_method: form.method,
    account: form.account,
    payment_date: form.date,
    receipt_number: form.receipt.trim(),
    notes: form.notes.trim(),
  };
}

// "Account: Meezan Bank  ·  By: ali  ·  2026-12-02" for a fee with money received: where the
// money went and who took it, as the web fee table shows. null when nothing was received.
export function receivedLine(p: Pick<FeePayment, 'amount_paid' | 'account_name' | 'collected_by_name' | 'payment_date'>): string | null {
  if (num(p.amount_paid) <= 0) return null;
  return [
    `Account: ${p.account_name || 'not set'}`,
    p.collected_by_name ? `By: ${p.collected_by_name}` : '',
    p.payment_date || '',
  ].filter(Boolean).join('  ·  ');
}

// Edit payment: corrects a fee that already has money on it (the web's click-to-edit cells).
// Unlike Record payment, the amount is the TOTAL received, so it can be lowered or set to 0.
// An advance (overpaid) record is left alone, as on the web.
export const canEditPayment = (p: Pick<FeePayment, 'amount_paid' | 'status'>): boolean => num(p.amount_paid) > 0 && p.status !== 'ADVANCE';

// Money confirmed through Kuickpay can never be edited away (the server refuses it too).
export const kuickpayFloor = (p: Pick<FeePayment, 'kuickpay'>): number => num(p.kuickpay?.received);

export interface EditPaymentForm {
  received: string;
  due: string;
  previousBalance: string;
  method: string;
  account: number | null;
  date: string;
  receipt: string;
  notes: string;
}

const money = (v: number | string | null | undefined) => String(Math.round(num(v) * 100) / 100);

export function editPaymentForm(p: FeePayment, today: string): EditPaymentForm {
  return {
    received: money(p.amount_paid),
    due: money(p.amount_due),
    previousBalance: money(p.previous_balance),
    method: p.payment_method || 'CASH',
    account: p.account ?? null,
    date: p.payment_date || today,
    receipt: p.receipt_number || '',
    notes: p.notes || '',
  };
}

const AMOUNT = /^\d+(\.\d{1,2})?$/;

// null when fine. canEditDue: admin and principal may also correct the amount due and previous balance.
export function validateEditPayment(form: EditPaymentForm, p: FeePayment, today: string, canEditDue: boolean): string | null {
  if (!AMOUNT.test(form.received.trim())) return 'Enter the amount received (0 to reverse it)';
  if (canEditDue && !AMOUNT.test(form.due.trim())) return 'Enter the amount due';
  if (canEditDue && !AMOUNT.test(form.previousBalance.trim())) return 'Enter the previous balance (0 if none)';
  const received = Number(form.received);
  const floor = kuickpayFloor(p);
  if (floor > 0 && received < floor) return `Cannot be less than ${formatMoney(floor)}, already paid through Kuickpay`;
  if (received > 0 && !form.account) return 'Please select an account';
  if (received > 0 && !form.date) return 'Please pick the payment date';
  if (form.date && form.date > today) return 'The payment date cannot be in the future';
  return null;
}

export function buildEditPatch(form: EditPaymentForm, canEditDue: boolean): Record<string, unknown> {
  return {
    amount_paid: Number(form.received),
    payment_method: form.method,
    ...(form.account ? { account: form.account } : {}),
    ...(form.date ? { payment_date: form.date } : {}),
    receipt_number: form.receipt.trim(),
    notes: form.notes.trim(),
    ...(canEditDue ? { amount_due: Number(form.due), previous_balance: Number(form.previousBalance) } : {}),
  };
}

export function statusTone(s: FeeStatus): 'success' | 'warning' | 'error' | 'info' {
  return s === 'PAID' ? 'success' : s === 'PARTIAL' ? 'warning' : s === 'ADVANCE' ? 'info' : 'error';
}

// The latest month Fee Collection opens: next month, so schools can print its vouchers before it starts.
export function feeCollectLatestMonth(current: { year: number; month: number }): { year: number; month: number } {
  return current.month === 12 ? { year: current.year + 1, month: 1 } : { year: current.year, month: current.month + 1 };
}

// Where Fee Collection opens when another screen sends it there (e.g. "Open Fee Collection" after
// generating): ?month=&year=&class=. Read once; anything missing, malformed or past `latest` is ignored.
export function collectStartFromParams(
  params: { month?: string | string[]; year?: string | string[]; class?: string | string[] },
  current: { year: number; month: number },
  latest: { year: number; month: number },
): { ym: { year: number; month: number }; classId: number | null } {
  const num = (v?: string | string[]) => {
    const n = Number(Array.isArray(v) ? v[0] : v);
    return Number.isInteger(n) && n > 0 ? n : null;
  };
  const month = num(params.month);
  const year = num(params.year);
  const valid = month != null && year != null && month <= 12 && year >= 2000
    && (year < latest.year || (year === latest.year && month <= latest.month));
  return { ym: valid ? { year, month } : current, classId: num(params.class) };
}

// One year-month step, never past `current` (the latest month a screen allows: usually this month,
// next month on Fee Collection so next month's vouchers can be printed).
export function stepFeeMonth(
  year: number, month: number, delta: number, current: { year: number; month: number },
): { year: number; month: number } {
  const index = year * 12 + (month - 1) + delta;
  const next = { year: Math.floor(index / 12), month: (((index % 12) + 12) % 12) + 1 };
  return next.year * 12 + next.month > current.year * 12 + current.month ? { ...current } : next;
}

// The status chips: Advance means overpaid, as on the web's filter.
export type StatusTab = 'ALL' | FeeStatus;
export const STATUS_TABS: Array<{ value: StatusTab; label: string }> = [
  { value: 'ALL', label: 'All' },
  { value: 'UNPAID', label: 'Unpaid' },
  { value: 'PARTIAL', label: 'Partial' },
  { value: 'PAID', label: 'Paid' },
  { value: 'ADVANCE', label: 'Advance' },
];

// The categories present in the loaded list (Tuition Fee, Annual Fee ...), so the filter offers only
// what can match.
export function categoryOptions(list: FeePayment[]): string[] {
  return Array.from(new Set(list.map(feeLabel).filter(Boolean))).sort((a, b) => a.localeCompare(b));
}

// A phone deletes only a record with nothing paid on it. One with a payment is money history and
// stays on the web, where the full delete exists.
export function canDeleteFee(p: Pick<FeePayment, 'status' | 'amount_paid'>): boolean {
  return p.status === 'UNPAID' && num(p.amount_paid) === 0;
}

// "Ali Raza: Tuition Fee, November 2026" for a confirmation.
export function feeDescription(p: FeePayment): string {
  const when = p.month ? `${MONTH_NAMES[p.month - 1] ?? ''} ${p.year}` : String(p.year);
  return `${p.student_name}: ${feeLabel(p)}, ${when.trim()}`;
}

// The "received via Kuickpay" line for a fee record, or null. A single payment also shows the day it was paid.
export function kuickpayNote(f: { kuickpay?: KuickpayReceived | null }): { label: string; reference: string; tone: 'success' | 'info' } | null {
  const k = f.kuickpay;
  if (!k) return null;
  let reference = k.reference_text;
  if (k.payments.length === 1) {
    const [y, m, d] = k.payments[0].date.split('-').map(Number);
    reference += `  ·  ${d} ${MONTH_NAMES[m - 1].slice(0, 3)} ${y}`;
  }
  return { label: k.label, reference, tone: k.coverage === 'FULL' ? 'success' : 'info' };
}

// ── Bulk actions (admin and principal) ───────────────────────────────────────
// The web can also set one paid amount for every selected record; that is left off the phone,
// where one wrong number would change many records. "Pay in full" and "Delete" are the two bulk actions.

// Records a bulk "pay in full" may touch: still owing something. A paid record is left alone, so its
// original account, method and collector are not overwritten.
export const payableIds = (rows: FeePayment[], selected: number[]): number[] =>
  rows.filter((r) => selected.includes(r.id) && canRecordPayment(r) && balanceOf(r) > 0).map((r) => r.id);

// The server deletes whatever it is given (it refuses only a closed month or a Kuickpay payment), so
// the phone sends only records with nothing paid, as the single delete does.
export const deletableIds = (rows: FeePayment[], selected: number[]): number[] =>
  rows.filter((r) => selected.includes(r.id) && canDeleteFee(r)).map((r) => r.id);

export function bulkPayTotal(rows: FeePayment[], ids: number[]): number {
  return rows.filter((r) => ids.includes(r.id)).reduce((sum, r) => sum + balanceOf(r), 0);
}

export function validateBulkPay(account: number | null, ids: number[]): string | null {
  if (ids.length === 0) return 'Nothing selected can be paid: those records are already paid.';
  if (!account) return 'Choose the account the money goes into.';
  return null;
}

export function bulkPayPayload(ids: number[], account: number, method: string) {
  return { pay_full: true, ids, account, payment_method: method };
}

const records = (n: number) => `${n} fee record${n === 1 ? '' : 's'}`;

export const bulkPayText = (count: number, total: number, accountName: string, methodLabel: string) =>
  `${records(count)} will be marked as fully paid, ${formatMoney(total)} in all, by ${methodLabel} into ${accountName}.`;

export const bulkDeleteFeesText = (count: number) => `${records(count)} with nothing paid will be deleted. This cannot be undone.`;

// What was left out of a bulk action because it did not qualify.
export const skippedNote = (selected: number, acted: number): string => {
  const left = selected - acted;
  return left > 0 ? ` ${left} left out.` : '';
};

export function bulkPayResultText(data: unknown): string {
  const d = data as { updated?: number; errors?: string[] } | null;
  const n = d?.updated ?? 0;
  const errs = d?.errors ?? [];
  return errs.length ? `${records(n)} marked as paid. ${errs.length} could not be: ${errs[0]}` : `${records(n)} marked as paid.`;
}

export function bulkDeleteFeesResultText(data: unknown): string {
  const d = data as { deleted?: number; errors?: string[] } | null;
  const n = d?.deleted ?? 0;
  const errs = d?.errors ?? [];
  return errs.length ? `${records(n)} deleted. ${errs.length} could not be: ${errs[0]}` : `${records(n)} deleted.`;
}
