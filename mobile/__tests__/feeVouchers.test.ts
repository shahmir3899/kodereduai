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
  const saved = {
    due_day: 10, voucher_bank_account_ids: [4], transfer_proof_number: '0300 1234567', voucher_note: 'Late fee Rs 200', kuickpay_enabled: true, contact_line: '0300 | Rawalpindi',
    bank_accounts: [
      { id: 4, name: 'Meezan', bank_name: 'Meezan Bank', account_title: 'Focus', account_number: '0123' },
      { id: 5, name: 'Office', bank_name: 'easypaisa', account_number: '0345', qr: ['11', '01'] },
    ],
  };

  it('opens settings saved before the new options existed, with nothing to save', () => {
    const f = v.settingsForm({ due_day: 7 });
    expect(f).toEqual({
      due_day: 7, voucher_bank_account_ids: [], transfer_proof_number: '', voucher_note: '', print_kuickpay: true, print_office_line: false,
      voucher_show: v.SHOW_DEFAULTS, voucher_stamp: 'line', stamp_name: '', default_copies: 'both', default_only_unpaid: true,
    });
    expect(v.changedSettings(f, { due_day: 7 })).toEqual({});
  });

  it('sends only what changed, with the texts trimmed', () => {
    const f = v.settingsForm(saved);
    expect(v.changedSettings({ ...f, voucher_note: 'Late fee Rs 200  ', transfer_proof_number: ' 0300 1234567', voucher_bank_account_ids: [4] }, saved)).toEqual({});
    expect(v.changedSettings({
      ...f, voucher_bank_account_ids: [5, 4], voucher_note: ' Pay on time ', print_kuickpay: false, voucher_show: { ...f.voucher_show, contact: true },
    }, saved)).toEqual({ voucher_bank_account_ids: [5, 4], voucher_note: 'Pay on time', print_kuickpay: false, voucher_show: { contact: true } });
  });

  it('labels an account and fills its box like the web and the PDF', () => {
    expect(v.accountLabel(saved.bank_accounts[0])).toBe('Meezan (0123)');
    expect(v.accountLabel(saved.bank_accounts[1])).toBe('Easypaisa: Office (0345)');
    expect(v.accountLabel({ id: 1, name: 'JazzCash 2223', bank_name: 'JazzCash' })).toBe('JazzCash 2223');
    expect(v.accountBox(saved.bank_accounts[0])).toEqual({ id: 4, title: 'Bank transfer', lines: ['Meezan Bank', 'Title: Focus', 'A/C: 0123'], qr: null });
    expect(v.accountBox(saved.bank_accounts[1])).toEqual({ id: 5, title: 'Easypaisa', lines: ['Number: 0345'], qr: ['11', '01'] });
  });

  it('adds a wallet as a normal bank account, once it is filled in', () => {
    const wallet = { type: 'JazzCash', bank_name: 'left over', account_title: ' Focus ', account_number: '0301-1112223', iban: 'PK1' };
    expect(v.newAccountPayload(wallet)).toEqual({
      name: 'JazzCash 2223', account_type: 'BANK', bank_name: 'JazzCash', account_title: 'Focus', account_number: '0301-1112223', iban: '',
    });
    expect(v.newAccountPayload({ ...wallet, account_number: '' })).toBeNull();
    expect(v.newAccountPayload({ ...wallet, type: 'Bank', bank_name: 'HBL', account_number: '', iban: 'PK36 HABB 4567' }).name).toBe('HBL 4567');
  });

  it('joins the dark squares of a QR row', () => {
    expect(v.qrPath(['110', '101'])).toBe('M0 0h2v1h-2zM0 1h1v1h-1zM2 1h1v1h-1z');
  });

  it('fits fewer students on a page with two accounts', () => {
    expect([v.studentsPerPage(3, false), v.studentsPerPage(2, false), v.studentsPerPage(2, true), v.studentsPerPage(undefined, true)]).toEqual([3, 2, 4, 6]);
  });

  it('sums up what prints, with the office as the last resort, and tells a teacher nothing', () => {
    expect(v.printedLines({ ...saved, voucher_bank_account_ids: [4, 5], print_office_line: true })).toEqual([
      'Kuickpay number', 'Bank transfer: Meezan (0123)', 'Easypaisa: Office (0345), with QR code', 'Transfer screenshots go to 0300 1234567',
      '"You can also pay at the office"', 'Note: Late fee Rs 200',
    ]);
    expect(v.printedLines({ ...saved, voucher_bank_account_ids: [], voucher_note: '', print_kuickpay: false, print_office_line: true }))
      .toEqual(['Pay at the school accounts office']);
    expect(v.printedLines({ due_day: 10, default_copies: 'both' })).toBeNull();
  });

  it('draws the sample from unsaved choices; the total never moves', () => {
    const f = v.settingsForm(saved);
    const a = v.sampleVoucher(f, saved, { name: 'Focus' }, '2026-12-17');
    expect(a.v).toMatchObject({ due_date: '2026-12-10', kuickpay_number: '0000000000000', discount: '500', total_payable: '7000' });
    expect(a.data.accounts.map((b: { title: string }) => b.title)).toEqual(['Bank transfer']);
    expect(a.data.transfer_line).toBe('Send the fee transfer screenshot and this voucher via WhatsApp to 0300 1234567. Without the screenshot, the fee may not be marked as paid.');
    const b = v.sampleVoucher({ ...f, print_kuickpay: false, voucher_show: { ...f.voucher_show, discount: false } }, saved, undefined, '2026-12-17');
    expect(b.v).toMatchObject({ kuickpay_number: '', kuickpay_on: false, discount: '0', current_total: '6000', total_payable: '7000' });
  });

  it('prints a signature line, a digital stamp with the short school name, or nothing', () => {
    const f = v.settingsForm(saved);
    const old = { ...saved, stamp_name_default: 'Focus School' };
    expect(v.stampChoice(f)).toBe('line');
    const digital = { ...f, ...v.stampPatch(f, 'digital') };
    expect(v.sampleVoucher(digital, old, { name: 'Focus School Rawalpindi' }, '2026-12-17').data.stamp)
      .toEqual({ name: 'FOCUS SCHOOL', date: '17 Dec 2026' });
    expect(v.changedSettings({ ...digital, stamp_name: ' FMS ' }, old)).toEqual({ voucher_stamp: 'digital', stamp_name: 'FMS' });
    const none = { ...digital, ...v.stampPatch(digital, 'none') };
    expect(v.stampChoice(none)).toBe('none');
    expect(v.sampleVoucher(none, old, undefined, '2026-12-17').data.stamp).toBeNull();
    expect(v.changedSettings({ ...f, ...v.stampPatch(f, 'none') }, old)).toEqual({ voucher_show: { signature: false } });
  });

  it('keeps a long name on the ring by shrinking the letters', () => {
    const letters = v.stampLetters('GOVERNMENT HIGH SCHOOL W', 10, 37, 205);
    expect(letters[0].size).toBeLessThan(10);
    expect(letters.at(-1).angle).toBeLessThan(103);
    expect(letters[0].angle).toBeGreaterThan(-103);
  });

  it('only-unpaid switch sets 1 or 0', () => {
    expect(v.withOnlyUnpaid({ month: 12, year: 2026, only_unpaid: 1 }, false)).toEqual({ month: 12, year: 2026, only_unpaid: 0 });
    expect(v.withOnlyUnpaid({ month: 12, year: 2026 }, true)).toEqual({ month: 12, year: 2026, only_unpaid: 1 });
  });
});
