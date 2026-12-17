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

// "Student copies only": the server prints just the Student copy, two per strip (half the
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

// ─── What a voucher shows ─────────────────────────────────────────────────────────────────

export interface VoucherShow { logo: boolean; contact: boolean; parent_name: boolean; discount: boolean; signature: boolean }

// Same defaults as the server (schools.models.default_finance_config).
export const SHOW_DEFAULTS: VoucherShow = { logo: true, contact: false, parent_name: true, discount: true, signature: true };

export const SHOW_OPTIONS: Array<{ key: Exclude<keyof VoucherShow, 'signature'>; label: string; hint?: string }> = [
  { key: 'logo', label: 'School logo' },
  { key: 'contact', label: 'School phone and address' },
  { key: 'parent_name', label: 'Father/guardian name' },
  { key: 'discount', label: 'Discount on its own line', hint: 'Off: each fee prints after its discount. The total is the same.' },
];

// What prints for the school's approval. 'none' is voucher_show.signature off, as older versions of this app know it.
export type StampChoice = 'line' | 'digital' | 'none';
export const STAMP_OPTIONS: Array<{ value: StampChoice; label: string }> = [
  { value: 'line', label: 'Signature / Stamp line' }, { value: 'digital', label: 'Digital stamp' }, { value: 'none', label: 'Nothing' },
];
export const STAMP_NAME_MAX = 24;
export interface VoucherStamp { name: string; date: string }

// Rough letter widths (share of the font size), enough to space capitals around the seal.
const WIDTHS: Record<string, number> = { I: 0.28, ' ': 0.28, '.': 0.28, '-': 0.33, M: 0.83, W: 0.94 };

/** Where each letter sits on the seal's ring, in degrees from the top (or bottom). Long names shrink. Same as the web. */
export function stampLetters(text: string, size: number, radius: number, maxDegrees: number, top = true) {
  const degrees = (ch: string, s: number) => ((((WIDTHS[ch] ?? 0.7) + 0.08) * s) / radius) * (180 / Math.PI);
  const full = [...text].reduce((sum, ch) => sum + degrees(ch, size), 0);
  const fitted = size * Math.min(1, maxDegrees / (full || 1));
  let angle = -Math.min(full, maxDegrees) / 2;
  return [...text].map((ch) => {
    const half = degrees(ch, fitted) / 2;
    angle += half;
    const at = angle;
    angle += half;
    return { ch, size: fitted, angle: top ? at : -at, y: top ? -radius : radius };
  });
}

export interface VoucherRow {
  student_id: number; student_name: string; parent_name?: string; class_label: string; voucher_number: string; due_date: string;
  kuickpay_number: string; kuickpay_on?: boolean; lines: Array<{ label: string; amount: string }>;
  current_total: string; discount: string; previous_unpaid: string; paid: string; total_payable: string;
}

export interface AccountBox { id: number; title: string; lines: string[]; qr: string[] | null }

// The parts of a voucher that are the same for every student.
export interface VoucherPrintData {
  school_name: string;
  note: string;
  // One box per printed account, and the line asking for the transfer screenshot.
  accounts?: AccountBox[];
  transfer_line?: string;
  logo?: string | null;
  contact?: string;
  office_line?: boolean;
  stamp?: VoucherStamp | null;
  show?: Partial<VoucherShow>;
  kuickpay?: { enabled: boolean; missing_numbers: number; not_payable: Array<{ student_id: number; reason: string }> };
}

export interface VoucherPreview extends VoucherPrintData {
  count: number;
  strips_per_page?: number;
  vouchers: VoucherRow[];
}

// ─── Voucher settings (this school) ───────────────────────────────────────────────────────
// Same fields and limits as the web's Settings > Finance tab and the server's FeeVoucherSettingsView.

export type VoucherCopies = 'both' | 'student';
export interface VoucherBank {
  id: number; name: string; bank_name?: string | null; account_title?: string | null; account_number?: string | null; iban?: string | null;
  qr?: string[] | null; // rows of '1' (dark) and '0'
  qr_outdated?: boolean; // the account number changed after the QR code was added
  receives_kuickpay?: boolean;
}
export interface VoucherSettingsForm {
  due_day: number;
  voucher_bank_account_ids: number[];
  transfer_proof_number: string;
  voucher_note: string;
  print_kuickpay: boolean;
  print_office_line: boolean;
  voucher_show: VoucherShow;
  voucher_stamp: 'line' | 'digital';
  stamp_name: string;
  default_copies: VoucherCopies;
  default_only_unpaid: boolean;
}
// A teacher gets only the due day, the page size and the two print defaults.
export interface VoucherSettings extends Partial<Omit<VoucherSettingsForm, 'due_day' | 'voucher_show' | 'voucher_note'>> {
  due_day: number;
  voucher_note?: string | null;
  voucher_show?: Partial<VoucherShow>;
  bank_accounts?: VoucherBank[];
  kuickpay_enabled?: boolean;
  strips_per_page?: number;
  contact_line?: string;
  stamp_name_default?: string;
  last_change?: { at: string; by: string } | null;
}

// The note box stops at this many characters, as the server does.
export const NOTE_MAX = 150;
export const MAX_ACCOUNTS = 2;
// Saved as Bank accounts with this bank name (finance.vouchers.WALLETS).
export const WALLETS = ['Easypaisa', 'JazzCash'];

const walletOf = (b: VoucherBank) => WALLETS.find((w) => w.toLowerCase() === (b.bank_name ?? '').trim().toLowerCase());

/** "HBL Main (1234)", or "Easypaisa: Office (0345...)", as on the web. */
export function accountLabel(b: VoucherBank): string {
  const number = b.account_number || b.iban;
  const wallet = walletOf(b);
  const name = wallet && !b.name.toLowerCase().includes(wallet.toLowerCase()) ? `${wallet}: ${b.name}` : b.name;
  return number ? `${name} (${number})` : name;
}

/** The box one account gets on the voucher; the same text as finance.vouchers.account_box. */
export function accountBox(b: VoucherBank): AccountBox {
  const wallet = walletOf(b);
  return {
    id: b.id, title: wallet ?? 'Bank transfer', qr: b.qr ?? null,
    lines: [
      !wallet && b.bank_name,
      b.account_title && `Title: ${b.account_title}`,
      b.account_number && `${wallet ? 'Number' : 'A/C'}: ${b.account_number}`,
      b.iban && `IBAN: ${b.iban}`,
    ].filter((line): line is string => !!line),
  };
}

export interface NewAccount { type: string; bank_name: string; account_title: string; account_number: string; iban: string }

/** A normal Bank account for Finance > Accounts, so a transfer into it is recorded like any other. null = not filled in yet. */
export function newAccountPayload(f: NewAccount) {
  const bank = f.type === 'Bank';
  const bankName = bank ? f.bank_name.trim() : f.type;
  const title = f.account_title.trim();
  const number = f.account_number.trim();
  const iban = bank ? f.iban.trim() : '';
  if (!bankName || !title || !(number || iban)) return null;
  return {
    name: `${bankName} ${(number || iban).replace(/[^A-Za-z0-9]/g, '').slice(-4)}`, account_type: 'BANK',
    bank_name: bankName, account_title: title, account_number: number, iban,
  };
}

/** Students on one A4 page: two accounts need more room. */
export const studentsPerPage = (strips: number | undefined, studentOnly: boolean) => (strips || 3) * (studentOnly ? 2 : 1);

/** The dark squares of a QR code as one SVG path, joined along each row. */
export const qrPath = (rows: string[]): string =>
  rows.map((row, y) => [...row.matchAll(/1+/g)].map((m) => `M${m.index} ${y}h${m[0].length}v1h-${m[0].length}z`).join('')).join('');

export const settingsForm = (s: VoucherSettings): VoucherSettingsForm => ({
  due_day: Number(s.due_day) || 10,
  voucher_bank_account_ids: s.voucher_bank_account_ids ?? [],
  transfer_proof_number: s.transfer_proof_number ?? '',
  voucher_note: s.voucher_note ?? '',
  print_kuickpay: s.print_kuickpay ?? true,
  print_office_line: s.print_office_line ?? false,
  voucher_show: { ...SHOW_DEFAULTS, ...s.voucher_show },
  voucher_stamp: s.voucher_stamp ?? 'line',
  stamp_name: s.stamp_name ?? '',
  default_copies: s.default_copies ?? 'both',
  default_only_unpaid: s.default_only_unpaid ?? true,
});

export const stampChoice = (form: VoucherSettingsForm): StampChoice => (form.voucher_show.signature ? form.voucher_stamp : 'none');
export const stampPatch = (form: VoucherSettingsForm, choice: StampChoice): Partial<VoucherSettingsForm> => ({
  voucher_show: { ...form.voucher_show, signature: choice !== 'none' },
  voucher_stamp: choice === 'none' ? form.voucher_stamp : choice,
});

/** Only what differs from the saved settings, in the shape the API takes; {} when nothing changed. */
export function changedSettings(form: VoucherSettingsForm, settings: VoucherSettings): Record<string, unknown> {
  const saved = settingsForm(settings);
  const changes: Record<string, unknown> = {};
  for (const key of Object.keys(saved) as Array<keyof VoucherSettingsForm>) {
    if (key === 'voucher_show') {
      const show = (Object.keys(SHOW_DEFAULTS) as Array<keyof VoucherShow>)
        .filter((k) => form.voucher_show[k] !== saved.voucher_show[k]).map((k) => [k, form.voucher_show[k]]);
      if (show.length) changes.voucher_show = Object.fromEntries(show);
    } else if (key === 'voucher_note' || key === 'transfer_proof_number' || key === 'stamp_name') {
      if (form[key].trim() !== saved[key].trim()) changes[key] = form[key].trim();
    } else if (key === 'voucher_bank_account_ids') {
      if (form[key].join() !== saved[key].join()) changes[key] = form[key];
    } else if (form[key] !== saved[key]) changes[key] = form[key];
  }
  return changes;
}

const chosenAccounts = (accounts: VoucherBank[] = [], ids: number[] = []) =>
  ids.map((id) => accounts.find((b) => b.id === id)).filter((b): b is VoucherBank => !!b);

/** What prints, one line each, for the print sheet. null for a teacher, who is not told. */
export function printedLines(s: VoucherSettings): string[] | null {
  if (!s.bank_accounts) return null;
  const lines: string[] = [];
  if (s.kuickpay_enabled && s.print_kuickpay !== false) lines.push('Kuickpay number');
  const accounts = chosenAccounts(s.bank_accounts, s.voucher_bank_account_ids);
  accounts.forEach((b) => lines.push(`${walletOf(b) ? '' : 'Bank transfer: '}${accountLabel(b)}${b.qr ? ', with QR code' : ''}`));
  if (accounts.length && s.transfer_proof_number) lines.push(`Transfer screenshots go to ${s.transfer_proof_number}`);
  if (!lines.length) lines.push('Pay at the school accounts office');
  else if (s.print_office_line) lines.push('"You can also pay at the office"');
  if (s.voucher_note) lines.push(`Note: ${s.voucher_note}`);
  return lines;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** The made-up voucher beside the settings; the same figures as the server's sample PDF. */
export function sampleVoucher(
  form: VoucherSettingsForm, settings: VoucherSettings, school: { name?: string; logo?: string | null } | undefined, today: string,
): { v: VoucherRow; data: VoucherPrintData } {
  const discount = 500;
  const own = form.voucher_show.discount;
  const tuition = own ? 5000 : 5000 - discount;
  const kuickpay = form.print_kuickpay && !!settings.kuickpay_enabled;
  const accounts = chosenAccounts(settings.bank_accounts, form.voucher_bank_account_ids).map(accountBox);
  const proof = form.transfer_proof_number.trim();
  return {
    v: {
      student_id: 0, student_name: 'Sample Student', parent_name: 'Sample Parent', class_label: 'Class 1', voucher_number: 'SAMPLE',
      due_date: `${today.slice(0, 7)}-${pad(form.due_day)}`,
      lines: [{ label: 'Tuition', amount: String(tuition) }, { label: 'Transport', amount: '1500' }],
      current_total: String(tuition + 1500), discount: own ? String(discount) : '0', previous_unpaid: '2000', paid: '1000', total_payable: '7000',
      kuickpay_number: kuickpay ? '0000000000000' : '', kuickpay_on: kuickpay,
    },
    data: {
      school_name: school?.name ?? '', logo: school?.logo, contact: settings.contact_line, note: form.voucher_note.trim(),
      stamp: stampChoice(form) === 'digital' ? {
        name: (form.stamp_name.trim() || settings.stamp_name_default || school?.name || '').toUpperCase(),
        date: `${today.slice(8, 10)} ${MONTHS[Number(today.slice(5, 7)) - 1]} ${today.slice(0, 4)}`,
      } : null,
      show: form.voucher_show, office_line: form.print_office_line,
      accounts, transfer_line: accounts.length && proof ? `Send the fee transfer screenshot and this voucher via WhatsApp to ${proof}. Without the screenshot, the fee may not be marked as paid.` : '',
    },
  };
}

// The web's "Only students who still owe money" box: on by default; off prints everyone in the list.
export const withOnlyUnpaid = (params: Record<string, string | number>, onlyUnpaid: boolean): Record<string, string | number> =>
  ({ ...params, only_unpaid: onlyUnpaid ? 1 : 0 });
