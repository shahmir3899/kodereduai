import type { ClassOption } from './attendanceEntry';
import type { FeePayment } from './feeCollect';

// Which students a voucher PDF covers, mirroring the web: chosen rows first, else the rows a
// search/status/category filter left on screen, else the whole class (or school) as a scope so a
// big list never becomes a huge URL.
export function voucherParams(opts: {
  month: number;
  year: number;
  shown: FeePayment[];
  selectedIds: number[];
  filtered: boolean;
  option: ClassOption | null;
  academicYearId?: number | null;
}): Record<string, string | number> {
  const params: Record<string, string | number> = { month: opts.month, year: opts.year, only_unpaid: 1 };
  if (opts.academicYearId) params.academic_year = opts.academicYearId;
  const studentsOf = (rows: FeePayment[]) => [...new Set(rows.map((p) => p.student).filter(Boolean))];
  if (opts.selectedIds.length > 0) {
    params.student_ids = studentsOf(opts.shown.filter((p) => opts.selectedIds.includes(p.id))).join(',');
  } else if (opts.filtered) {
    params.student_ids = studentsOf(opts.shown).join(',');
  } else if (opts.option) {
    if (opts.option.isSession) params.session_class_id = opts.option.id;
    else params.class_id = opts.option.id;
  }
  return params;
}

export function voucherFileName(month: number, year: number, studentOnly = false): string {
  return `fee-vouchers-${year}-${String(month).padStart(2, '0')}${studentOnly ? '-student-copies' : ''}.pdf`;
}

// "Student copies only": the server prints just the Student copy, 6 students per A4 page (half the
// paper), same as the web's button. Only the PDF changes; the preview is the same either way.
export function voucherDownloadParams(params: Record<string, string | number>, studentOnly: boolean): Record<string, string | number> {
  return studentOnly ? { ...params, copies: 'student' } : params;
}

const pad = (n: number) => String(n).padStart(2, '0');

// The school's due day in the voucher month; once that day has passed (printing late), a week from
// today instead, so a parent is never handed a voucher that is already overdue. Same rule as the web.
export function defaultDueDate(year: number, month: number, dueDay: number | null | undefined, today: string) {
  const usual = `${year}-${pad(month)}-${pad(Math.min(Number(dueDay) || 10, 28))}`;
  if (usual >= today) return { date: usual, late: false, usual };
  const t = new Date(`${today}T00:00:00`);
  t.setDate(t.getDate() + 7);
  return { date: `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`, late: true, usual };
}

/**
 * Give students in this print who have no Kuickpay number one, before the PDF is made (a generation
 * run on the web may have stopped before its numbers step). `issueBatch` is one call to
 * voucher_numbers; it is repeated until nothing remains, stopping if a call makes no progress.
 * Returns how many are still missing (normally 0).
 */
export async function issueMissingVoucherNumbers(
  missing: number,
  issueBatch: () => Promise<{ enabled: boolean; remaining: number }>,
  onProgress?: (done: number, total: number) => void,
): Promise<number> {
  let remaining = missing;
  while (remaining > 0) {
    const res = await issueBatch();
    if (!res.enabled || res.remaining >= remaining) return res.remaining;
    remaining = res.remaining;
    onProgress?.(missing - remaining, missing);
  }
  return remaining;
}

export interface VoucherPreview {
  kuickpay?: { enabled: boolean; missing_numbers: number; not_payable: Array<{ student_id: number; reason: string }> };
  count: number;
  school_name: string;
  note: string;
  bank: { bank_name: string; account_number: string } | null;
  vouchers: Array<{
    student_id: number; student_name: string; class_label: string; voucher_number: string; due_date: string;
    kuickpay_number: string; lines: Array<{ label: string; amount: string }>;
    current_total: string; discount: string; previous_unpaid: string; paid: string; total_payable: string;
  }>;
}

// ─── Voucher settings (this school): due day, bank account printed, note ──────────────────
// Same fields and limits as the web's Print Vouchers window and the server's FeeVoucherSettingsView.

export interface VoucherBank { id: number; name: string; bank_name?: string | null; account_number?: string | null }
export interface VoucherSettings {
  due_day: number;
  voucher_bank_account_id?: number | null;
  voucher_note?: string | null;
  bank_accounts?: VoucherBank[];
  kuickpay_enabled?: boolean;
  // Kuickpay on and the super admin has not allowed bank details: the bank box never prints.
  bank_details_locked?: boolean;
}
export interface VoucherSettingsForm { dueDay: number; bankId: number | null; note: string }

export const NOTE_MAX = 150;

export const settingsForm = (s: VoucherSettings): VoucherSettingsForm => ({
  dueDay: Number(s.due_day) || 10, bankId: s.voucher_bank_account_id ?? null, note: s.voucher_note ?? '',
});

export const settingsChanged = (f: VoucherSettingsForm, s: VoucherSettings): boolean => {
  const now = settingsForm(s);
  return f.dueDay !== now.dueDay || f.bankId !== now.bankId || f.note.trim() !== now.note.trim();
};

export function validateSettings(f: VoucherSettingsForm): string | null {
  if (!Number.isInteger(f.dueDay) || f.dueDay < 1 || f.dueDay > 28) return 'Due day must be between 1 and 28.';
  if (f.note.trim().length > NOTE_MAX) return `Note must be ${NOTE_MAX} characters or fewer.`;
  return null;
}

export const settingsPayload = (f: VoucherSettingsForm) => ({
  due_day: f.dueDay, voucher_bank_account_id: f.bankId, voucher_note: f.note.trim(),
});

// "Meezan Bank (0123...)" in the picker, as on the web.
export const bankLabel = (b: VoucherBank) => `${b.name}${b.account_number ? ` (${b.account_number})` : ''}`;

// The web's "Only students who still owe money" box: on by default; off prints everyone in the list.
export const withOnlyUnpaid = (params: Record<string, string | number>, onlyUnpaid: boolean): Record<string, string | number> =>
  ({ ...params, only_unpaid: onlyUnpaid ? 1 : 0 });
