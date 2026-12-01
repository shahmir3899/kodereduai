import { voucherFileName, voucherParams } from '../services/feeVouchers';
import type { FeePayment } from '../services/feeCollect';

const row = (id: number, student: number) => ({ id, student, student_name: `S${student}`, fee_type: 'MONTHLY', month: 11, year: 2026, amount_due: 100, amount_paid: 0, status: 'UNPAID' }) as FeePayment;
const shown = [row(1, 10), row(2, 10), row(3, 11), row(4, 12)];
const base = { month: 11, year: 2026, shown, selectedIds: [] as number[], filtered: false, option: null, academicYearId: 5 };

describe('voucherParams', () => {
  it('sends chosen rows as unique student ids', () => {
    expect(voucherParams({ ...base, selectedIds: [1, 2, 4] })).toEqual({ month: 11, year: 2026, only_unpaid: 1, academic_year: 5, student_ids: '10,12' });
  });

  it('sends what is on screen when a filter is on', () => {
    expect(voucherParams({ ...base, filtered: true }).student_ids).toBe('10,11,12');
  });

  it('sends a section scope instead of ids for a whole class', () => {
    const p = voucherParams({ ...base, option: { id: 7, label: '5-A', classObj: 3, isSession: true } });
    expect(p.session_class_id).toBe(7);
    expect(p.student_ids).toBeUndefined();
    expect(voucherParams({ ...base, option: { id: 3, label: '5', classObj: null, isSession: false } }).class_id).toBe(3);
  });

  it('whole school: no scope at all', () => {
    expect(voucherParams(base)).toEqual({ month: 11, year: 2026, only_unpaid: 1, academic_year: 5 });
  });

  it('names the file by month', () => {
    expect(voucherFileName(3, 2026)).toBe('fee-vouchers-2026-03.pdf');
  });
});

describe('issueMissingVoucherNumbers', () => {
  const { issueMissingVoucherNumbers } = require('../services/feeVouchers');

  it('repeats batches until none remain and reports progress', async () => {
    const replies = [{ enabled: true, remaining: 15 }, { enabled: true, remaining: 0 }];
    const progress: number[] = [];
    const left = await issueMissingVoucherNumbers(40, async () => replies.shift(), (done: number) => progress.push(done));
    expect(left).toBe(0);
    expect(progress).toEqual([25, 40]);
  });

  it('stops instead of looping when a batch makes no progress', async () => {
    const batch = jest.fn(async () => ({ enabled: true, remaining: 3 }));
    expect(await issueMissingVoucherNumbers(3, batch)).toBe(3);
    expect(batch).toHaveBeenCalledTimes(1);
  });

  it('does nothing when nothing is missing or Kuickpay is off', async () => {
    const batch = jest.fn(async () => ({ enabled: false, remaining: 0 }));
    expect(await issueMissingVoucherNumbers(0, batch)).toBe(0);
    expect(batch).not.toHaveBeenCalled();
  });
});

describe('student copies only', () => {
  const v = jest.requireActual('../services/feeVouchers');
  it('asks the server for student copies only when chosen', () => {
    const params = { month: 12, year: 2026, only_unpaid: 1, class_id: 5 };
    expect(v.voucherDownloadParams(params, true)).toEqual({ ...params, copies: 'student' });
    expect(v.voucherDownloadParams(params, false)).toEqual(params);
    expect(params).not.toHaveProperty('copies');
  });
  it('names the student-copies file like the web', () => {
    expect(v.voucherFileName(3, 2027, true)).toBe('fee-vouchers-2027-03-student-copies.pdf');
    expect(v.voucherFileName(3, 2027)).toBe('fee-vouchers-2027-03.pdf');
  });
});

describe('voucher settings', () => {
  const v = jest.requireActual('../services/feeVouchers');
  const saved = { due_day: 10, voucher_bank_account_id: 4, voucher_note: 'Late fee Rs 200', bank_accounts: [{ id: 4, name: 'Meezan', account_number: '0123' }, { id: 5, name: 'HBL' }] };
  it('fills the form from the server and spots a change', () => {
    const f = v.settingsForm(saved);
    expect(f).toEqual({ dueDay: 10, bankId: 4, note: 'Late fee Rs 200' });
    expect(v.settingsChanged(f, saved)).toBe(false);
    expect(v.settingsChanged({ ...f, note: 'Late fee Rs 200  ' }, saved)).toBe(false);
    expect(v.settingsChanged({ ...f, dueDay: 12 }, saved)).toBe(true);
    expect(v.settingsChanged({ ...f, bankId: null }, saved)).toBe(true);
    expect(v.settingsForm({ due_day: 7 })).toEqual({ dueDay: 7, bankId: null, note: '' });
  });
  it('checks the same limits as the server', () => {
    expect(v.validateSettings({ dueDay: 28, bankId: null, note: '' })).toBeNull();
    expect(v.validateSettings({ dueDay: 29, bankId: null, note: '' })).toMatch(/between 1 and 28/);
    expect(v.validateSettings({ dueDay: 0, bankId: null, note: '' })).toMatch(/between 1 and 28/);
    expect(v.validateSettings({ dueDay: 10, bankId: null, note: 'x'.repeat(151) })).toMatch(/150/);
  });
  it('sends what the server expects, None as null', () => {
    expect(v.settingsPayload({ dueDay: 5, bankId: null, note: ' Pay on time ' })).toEqual({ due_day: 5, voucher_bank_account_id: null, voucher_note: 'Pay on time' });
    expect(v.bankLabel(saved.bank_accounts[0])).toBe('Meezan (0123)');
    expect(v.bankLabel(saved.bank_accounts[1])).toBe('HBL');
  });
  it('only-unpaid switch sets 1 or 0', () => {
    expect(v.withOnlyUnpaid({ month: 12, year: 2026, only_unpaid: 1 }, false)).toEqual({ month: 12, year: 2026, only_unpaid: 0 });
    expect(v.withOnlyUnpaid({ month: 12, year: 2026 }, true)).toEqual({ month: 12, year: 2026, only_unpaid: 1 });
  });
});
